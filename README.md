# Кашка уэээ

> **Дисклеймер:** Это форк с личными доработками. В него добавлены OpenVINO, улучшенный установщик, реализация прокси и Zapret в Docker. Модель в обозримом будущем либо будет дообучена, либо переобучена с нуля на собственном датасете.

Текстовая кошка на ruGPT3 Medium. Генерирует короткие ответы локально на процессоре. При первом запуске Кашка проверит веса в `model/` и `model-ov-fp32/` и при необходимости скачает их с GitHub, а если GitHub недоступен — с Hugging Face (PyTorch-модель — 1,42 ГБ, OpenVINO-модель — 1,42 ГБ). Видеокарта и ключи платных ИИ-сервисов не нужны. Для установки зависимостей и связи с Discord нужен интернет

Кашка может ругаться, выдумывать факты и отвечать невпопад

## 1. Создай своего бота

1. В [Discord Developer Portal](https://discord.com/developers/applications) создай приложение через **New Application** и открой раздел **Bot**.
2. Включи **Message Content Intent** и сохрани настройки. Получи **Bot Token** через **Reset Token**
3. В **OAuth2 → URL Generator** выбери scope `bot` и права **View Channels**, **Send Messages**, **Read Message History**. Открой полученную ссылку и пригласи бота на свой сервер. Проверь права в выбранном канале. Права администратора не нужны
4. В Discord включи режим разработчика в настройках пользователя, в разделе «Расширенные». Правой кнопкой мыши нажми на текстовый канал и скопируй **ID канала**

## 2. Запусти на Windows

1. Установи [Python 3.11 x64](https://www.python.org/downloads/windows/) с Python Launcher. Распакуй весь архив в отдельную папку, например `C:\Kashka`. Оставь рядом `bot.py` и каталог `model`.
2. Дважды нажми **start.cmd**. Первый запуск создаёт окружение `.venv` и скачивает библиотеки. Это может занять несколько минут. Для файлов проекта и установки лучше иметь 6 ГБ свободного места и от 8 ГБ ОЗУ.
3. При первом запуске будет создан **.env** рядом со start.cmd (откроется в Блокноте). Вставь значения после знаков равенства без кавычек, сохрани через **Ctrl+S**, закрой и запусти start.cmd снова. Для одного канала достаточно одного ID. Пример с вымышленными значениями

   ```text
   DISCORD_TOKEN=СЮДА_ВСТАВЬ_ТОКЕН_БОТА
   KASHKA_CHANNELS=123456789012345678,987654321098765432
   ```

   **Не пересылай .env и папку с настроенным ботом.** Токен хранится в открытом виде. Для смены настроек отредактируй этот файл и перезапусти Кашку. Если файл не открылся, открой его вручную в Блокноте. Чтобы восстановить пустой шаблон, перемести .env из папки и запусти start.cmd снова. Старый config.txt тоже поддерживается, но .env имеет приоритет.

4. Дождись строки «Кашка в Discord». Оставь окно открытым. Для остановки нажми Ctrl+C. Повторный запуск — через тот же файл

Если команда `py` недоступна, используй Python 3.11 и команды ниже из терминала в папке бота, подставив `python` и `.venv\Scripts\python.exe` вместо путей Linux.

## 3. Запуск на Linux

Нужны Python 3.11+ и модуль venv. Из каталога проекта выполни команды по очереди.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install torch==2.8.0 torchvision==0.23.0 --index-url https://download.pytorch.org/whl/cpu
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pip install -r requirements-openvino.txt
.venv/bin/python bot.py
```

При первом запуске создаётся **.env**. Заполни в нём `DISCORD_TOKEN` и `KASHKA_CHANNELS` и запусти снова. Для запуска без файла настроек можно передать эти переменные через окружение — переменные окружения имеют приоритет над .env, а .env — над старым config.txt. На один токен запускай один экземпляр.

### OpenVINO на CPU

В папке `model-ov-fp32/` лежит готовая fp32-модель OpenVINO (экспорт из `model/` без квантования, исходные веса; жадная генерация совпадает с PyTorch). OpenVINO всегда работает на CPU. Если весов `openvino_model.bin` нет или вместо них LFS-указатель, при запуске они скачиваются с GitHub (запасной источник — Hugging Face, 1,42 ГБ) и проверяются по SHA-256. При наличии `openvino` и `optimum-intel` (файл `requirements-openvino.txt`) бот сам выбирает OpenVINO на CPU, если нет CUDA. Настройки в `.env`:

```text
# auto (по умолчанию), openvino или pytorch
KASHKA_BACKEND=auto
# необязательно: число потоков OpenVINO (по умолчанию половина физических ядер, максимум 6)
# KASHKA_OV_THREADS=6
# необязательно: число потоков PyTorch (по умолчанию 4, максимум 6)
# KASHKA_THREADS=6
# необязательно: своя папка с IR
# KASHKA_OV_DIR=/path/to/model-ov-fp32
```

На машине с CUDA по умолчанию выбирается PyTorch (тоже на CPU, пока не указан `KASHKA_DEVICE=cuda`); чтобы считать на GPU, добавь `KASHKA_DEVICE=cuda`. Если на машине с CUDA нужно принудительно использовать OpenVINO на CPU — `KASHKA_BACKEND=openvino`.

### Ubuntu Server 24.04 LTS: автонастройка и автозагрузка

Скопируй папку проекта на сервер и запусти:

```bash
cd ~/Kashka-main
chmod +x setup_ubuntu_server.sh
sudo bash setup_ubuntu_server.sh
```

Скрипт установит системные пакеты, создаст `.venv`, поставит PyTorch CPU + OpenVINO, проверит/скачает веса, создаст `.env` (если запущен в терминале — спросит токен и ID каналов), создаст и включит systemd-сервис `kashka` с автозапуском.

Управление сервисом:

```bash
sudo systemctl status kashka
sudo systemctl restart kashka
journalctl -u kashka -f
```

### Если Discord недоступен (сервер в РФ)

Доступ к Discord из РФ ограничивает ТСПУ Роскомнадзора, поэтому бот может зависнуть на `logging in using static token`. Варианты:

1. **VPN** — подними AmneziaWG (AWG), Hysteria или Xray/V2Ray в режиме TUN до зарубежного сервера с маршрутом по умолчанию. Настройки Кашки менять не нужно: проверь внешний IP (`curl -s https://api.ipify.org`) и перезапусти сервис (`sudo systemctl restart kashka`).
2. **Внешний прокси** — укажи его в `.env` и перезапусти Кашку (`sudo systemctl restart kashka`):
   ```text
   DISCORD_PROXY=socks5://user:pass@host:port
   # или
   DISCORD_PROXY=http://user:pass@host:port
   ```
   Поддерживаются `http://`, `https://`, `socks5://` (для SOCKS нужен `aiohttp-socks`, он уже в `requirements.txt`). Проверка: `curl -x socks5h://user:pass@host:port --max-time 15 https://discord.com/api/v10/gateway`. Без отдельного прокси можно поднять SSH-туннель: `ssh -fN -D 127.0.0.1:1080 USER@FOREIGN_SERVER` и прописать `DISCORD_PROXY=socks5://127.0.0.1:1080`.

   **2.1. Zapret2 в Docker** — контейнер применяет nftables/NFQUEUE только внутри своего netns, на хосте остаётся SOCKS5 `127.0.0.1:1080` (подробности — `docker-zapret-socks/README.md`). Запуск: `cd ~/Kashka-main/docker-zapret-socks && sudo docker compose up -d --build`, проверка `curl -x socks5h://127.0.0.1:1080 --max-time 15 https://discord.com/api/v10/gateway`, затем `DISCORD_PROXY=socks5://127.0.0.1:1080` в `.env` и `sudo systemctl restart kashka`. По умолчанию используется стратегия `general (ALT11).nfqws2` от Flowseal; если не подходит — выбери другую через `ZAPRET_STRATEGY` в `docker-compose.yml`.

## 4. Общение

- Напиши `Кашка, ты где?`, упомяни бота через @ или ответь на его сообщение. Работает также обращение `Kashka`.
- `Кашка /reset` очищает твою историю в текущем канале.
- Кашка молчит в личке и вне указанных каналов. Сама в беседы не вступает. Картинки, голос, реакции, мониторинг сервера и обучение отключены
- История разделена по участнику и каналу. В памяти процесса остаются до восьми пар реплик на диалог. Через 15 минут бездействия контекст перестаёт использоваться. После перезапуска история пуста. Бот не сохраняет переписки на диск. Сообщения в самом Discord при сбросе не удаляются.

## Проверка и неполадки

- При ошибке `header too large` в старой версии скачай свежую сборку. В архиве GitHub иногда оказывается маленький указатель Git LFS. Обновлённый запуск проверяет размер и SHA-256 и скачивает веса автоматически с GitHub, а при ошибке — с Hugging Face. Если загрузка недоступна, скачай веса вручную: [model.safetensors](https://github.com/ic23/Kishka/raw/refs/heads/main/model/model.safetensors?download=) положи в `model/model.safetensors` (1 423 517 184 байта, SHA-256 `7455eeb6b1e9ac856a68a308afbf5f6ace0ed2daa32c8418dfc037b61eae2be8`), [openvino_model.bin](https://github.com/ic23/Kishka/raw/refs/heads/main/model-ov-fp32/openvino_model.bin?download=) — в `model-ov-fp32/openvino_model.bin` (1 423 487 304 байта, SHA-256 `53e53fc9d11f12ce9f7cd1cedd32f1decece4fc087abaa2e06e802c7d4b85733`). При замене повреждённого файла его копия сохраняется с расширением .bak.

- Для проверки модели без Discord запусти из папки проекта `start.cmd --test` на Windows или `.venv/bin/python bot.py --test` на Linux. Должна появиться реплика Кашки
- Если бот онлайн и молчит, проверь Message Content Intent, ID канала, способ обращения и разрешения канала. ID сервера и ID канала разные
- При ошибке входа проверь, что используешь Bot Token, а не Client Secret. Если токен утёк, сбрось его в Developer Portal.
- Если не найдена модель, проверь, что архив полностью распакован и в `model/` есть файл `model.safetensors` размером около 1,42 ГБ.

## Состав

Основа — [ai-forever/ruGPT3 Medium](https://huggingface.co/ai-forever/rugpt3medium_based_on_gpt2), дообученная ветка canon → bridge. В сборке только модель, токенизатор и текстовый клиент. Обучающие данные не прилагаются
