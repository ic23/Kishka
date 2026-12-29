#!/usr/bin/env bash
# Автонастройка Kashka на Ubuntu Server 24.04 LTS:
#   - системные пакеты, .venv, PyTorch CPU + OpenVINO (fp32, без квантования)
#   - проверка/докачка весов
#   - .env (создаётся шаблон, можно сразу ввести токен и ID каналов)
#   - systemd-сервис kashka с автозагрузкой
set -euo pipefail

if [ "${EUID:-$(id -u)}" -ne 0 ]; then
  echo "Запусти скрипт с правами root: sudo bash $0"
  exit 1
fi

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV="$PROJECT_DIR/.venv"
SERVICE="kashka"
RUN_USER="${SUDO_USER:-$(stat -c '%U' "$PROJECT_DIR")}"
if ! id "$RUN_USER" >/dev/null 2>&1; then
  RUN_USER="$(stat -c '%U' "$PROJECT_DIR")"
fi
RUN_GROUP="$(id -gn "$RUN_USER")"

echo "==> Проект: $PROJECT_DIR"
echo "==> Пользователь сервиса: $RUN_USER ($RUN_GROUP)"
if [ -r /etc/os-release ]; then
  # shellcheck disable=SC1091
  . /etc/os-release
  echo "==> ОС: ${PRETTY_NAME:-неизвестно}"
  case "${VERSION_ID:-}" in
    24.*) ;;
    *) echo "Внимание: скрипт рассчитан на Ubuntu Server 24.04 LTS, продолжаю как есть." ;;
  esac
fi

echo "==> Устанавливаю системные пакеты…"
export DEBIAN_FRONTEND=noninteractive
apt-get update -y
apt-get install -y --no-install-recommends \
  python3 python3-venv python3-pip ca-certificates curl libgomp1

if ! command -v python3 >/dev/null 2>&1; then
  echo "Ошибка: python3 не найден после установки." >&2
  exit 1
fi

if [ ! -x "$VENV/bin/python" ]; then
  echo "==> Создаю виртуальное окружение .venv…"
  python3 -m venv "$VENV"
fi

echo "==> Устанавливаю PyTorch CPU 2.8.0 и зависимости…"
"$VENV/bin/python" -m pip install --upgrade pip wheel
"$VENV/bin/python" -m pip install --index-url https://download.pytorch.org/whl/cpu "torch==2.8.0" "torchvision==0.23.0"
"$VENV/bin/python" -m pip install -r "$PROJECT_DIR/requirements.txt"
if [ -f "$PROJECT_DIR/requirements-openvino.txt" ]; then
  echo "==> Устанавливаю OpenVINO…"
  "$VENV/bin/python" -m pip install -r "$PROJECT_DIR/requirements-openvino.txt"
fi

echo "==> Проверяю веса моделей PyTorch и OpenVINO (при необходимости скачаются по 1.42 ГБ)…"
( cd "$PROJECT_DIR" && "$VENV/bin/python" -c "import setup_kashka; setup_kashka.ensure_model()" )

if [ -f "$PROJECT_DIR/model-ov-fp32/openvino_model.xml" ] || [ -f "$PROJECT_DIR/model_ov_fp32/openvino_model.xml" ]; then
  echo "==> OpenVINO IR найдена (fp32, без квантования), на CPU будет использоваться OpenVINO."
else
  echo "Внимание: папка model-ov-fp32 не найдена."
  echo "Без неё бот будет работать на PyTorch CPU (медленнее). Загрузи её из папки проекта"
  echo "или укажи путь в KASHKA_OV_DIR в .env."
fi

# ----- .env -----
if [ ! -f "$PROJECT_DIR/.env" ]; then
  echo "==> Создаю .env…"
  ( cd "$PROJECT_DIR" && "$VENV/bin/python" -c "import setup_kashka; setup_kashka.create_env_template()" )
fi
chmod 600 "$PROJECT_DIR/.env" || true

env_ready() {
  ( cd "$PROJECT_DIR" && "$VENV/bin/python" -c "import setup_kashka, sys; sys.exit(0 if setup_kashka.env_ready() else 1)" ) >/dev/null 2>&1
}

if ! env_ready; then
  if [ -t 0 ]; then
    echo
    echo "==> Заполни .env (токен не отображается при вводе, Enter — оставить пустым)"
    read -rsp "DISCORD_TOKEN: " KASHKA_TOKEN_INPUT || true
    echo
    read -rp "KASHKA_CHANNELS (ID каналов через запятую): " KASHKA_CHANNELS_INPUT || true
    if [ -n "${KASHKA_TOKEN_INPUT:-}" ] || [ -n "${KASHKA_CHANNELS_INPUT:-}" ]; then
      ( cd "$PROJECT_DIR" && DISCORD_TOKEN="${KASHKA_TOKEN_INPUT:-}" KASHKA_CHANNELS="${KASHKA_CHANNELS_INPUT:-}" \
          "$VENV/bin/python" -c "import setup_kashka; setup_kashka.write_env_values()" )
    fi
    unset KASHKA_TOKEN_INPUT KASHKA_CHANNELS_INPUT || true
  fi
fi

if [ "$RUN_USER" != "root" ]; then
  chown -R "$RUN_USER:$RUN_GROUP" "$PROJECT_DIR"
fi

# ----- systemd -----
echo "==> Создаю systemd-сервис $SERVICE…"
cat >"/etc/systemd/system/$SERVICE.service" <<EOF
[Unit]
Description=Kashka Discord bot
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=$RUN_USER
Group=$RUN_GROUP
WorkingDirectory=$PROJECT_DIR
Environment=PYTHONUNBUFFERED=1
Environment=PYTHONDONTWRITEBYTECODE=1
ExecStart="$VENV/bin/python" -u "$PROJECT_DIR/bot.py"
Restart=always
RestartSec=10
Nice=10
CPUWeight=50
NoNewPrivileges=true
PrivateTmp=true

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl enable "$SERVICE.service"

if env_ready; then
  systemctl restart "$SERVICE.service"
  sleep 2
  systemctl --no-pager --lines=10 status "$SERVICE.service" || true
  echo
  echo "Готово: сервис $SERVICE запущен и добавлен в автозагрузку."
  echo "Логи: journalctl -u $SERVICE -f"
  echo "Перезапуск после правок: sudo systemctl restart $SERVICE"
else
  echo
  echo "Сервис $SERVICE добавлен в автозагрузку, но пока не запущен:"
  echo "заполни $PROJECT_DIR/.env (DISCORD_TOKEN и KASHKA_CHANNELS), затем:"
  echo "  sudo systemctl restart $SERVICE"
  echo "Логи: journalctl -u $SERVICE -f"
fi
