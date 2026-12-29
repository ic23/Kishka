import hashlib
import os
from pathlib import Path
import re
from http.client import HTTPException
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent
SETTINGS = ROOT / "config.txt"
ENV = ROOT / ".env"
MODEL = ROOT / "model" / "model.safetensors"
SIZE = 1423517184
SHA = "7455eeb6b1e9ac856a68a308afbf5f6ace0ed2daa32c8418dfc037b61eae2be8"
MODEL_URL = "https://github.com/ic23/Kishka/raw/refs/heads/main/model/model.safetensors?download="

OV_MODEL = ROOT / "model-ov-fp32" / "openvino_model.bin"
OV_SIZE = 1423487304
OV_SHA = "53e53fc9d11f12ce9f7cd1cedd32f1decece4fc087abaa2e06e802c7d4b85733"
OV_URL = ("https://github.com/ic23/Kishka/raw/refs/heads/main/"
          "model-ov-fp32/openvino_model.bin?download=")
HF_MODEL_URL = ("https://huggingface.co/ic23/Kishka/resolve/main/"
                "model/model.safetensors?download=true")
HF_OV_URL = ("https://huggingface.co/ic23/Kishka/resolve/main/"
             "model-ov-fp32/openvino_model.bin?download=true")
MODEL_SOURCES = (("GitHub", MODEL_URL), ("Hugging Face", HF_MODEL_URL))
OV_SOURCES = (("GitHub", OV_URL), ("Hugging Face", HF_OV_URL))
TEMPLATE = """# Настройки Кашки. Не отправляй этот файл другим людям!
# Вставь Bot Token после знака = без кавычек, в одну строку.
DISCORD_TOKEN=

# Вставь ID текстового канала после =. Несколько ID разделяй запятыми.
KASHKA_CHANNELS=

# Сохрани файл (Ctrl+S), закрой его и вернись в окно запуска.
"""
ENV_TEMPLATE = """# Настройки Кашки. Не отправляй этот файл другим людям!
# Вставь Bot Token после знака = без кавычек, в одну строку.
DISCORD_TOKEN=

# Вставь ID текстового канала после =. Несколько ID разделяй запятыми.
KASHKA_CHANNELS=

# Прокси для Discord, если сервер в РФ (доступ ограничивает ТСПУ РКН):
# DISCORD_PROXY=socks5://127.0.0.1:1080 или DISCORD_PROXY=http://user:pass@host:port
#
# Необязательно. Бэкенд: auto (OpenVINO на CPU без GPU, PyTorch при наличии CUDA),
# openvino или pytorch. Потоки OpenVINO можно задать через KASHKA_OV_THREADS=4.
# KASHKA_BACKEND=auto
# Для GPU на машине с CUDA: KASHKA_DEVICE=cuda
# Потоки для PyTorch (по умолчанию 4, максимум 6): KASHKA_THREADS=6
# Потоки для OpenVINO (по умолчанию половина физических ядер, максимум 6): KASHKA_OV_THREADS=6
"""


def create_env_template():
    if ENV.exists():
        return False
    with ENV.open("x", encoding="utf-8") as file:
        file.write(ENV_TEMPLATE)
    try:
        os.chmod(ENV, 0o600)
    except OSError:
        pass
    return True


def ensure_env():
    create_env_template()
    return ENV


def parse_env_file(path=ENV):
    values = {}
    for number, raw in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].lstrip()
        key, sep, value = line.partition("=")
        key = key.strip()
        if not sep or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", key):
            raise SystemExit(f"Ошибка {path.name}, строка {number}: ожидается KEY=значение.")
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        values[key] = value
    return values


def load_env():
    if not ENV.exists():
        return
    for key, value in parse_env_file(ENV).items():
        if value and key not in os.environ:
            os.environ[key] = value


def env_ready():
    values = parse_env_file(ENV) if ENV.exists() else {}
    token = (os.getenv("DISCORD_TOKEN") or values.get("DISCORD_TOKEN", "")).strip()
    raw = os.getenv("KASHKA_CHANNELS") or values.get("KASHKA_CHANNELS", "")
    return bool(token and not re.search(r"""[\s'"]""", token)
                and re.fullmatch(r"\s*[1-9][0-9]{15,19}(?:\s*,\s*[1-9][0-9]{15,19})*\s*", raw))


def write_env_values():
    """Записать DISCORD_TOKEN/KASHKA_CHANNELS из окружения в .env (для установщика)."""
    if not ENV.exists():
        create_env_template()
    updates = {key: os.getenv(key, "").strip() for key in ("DISCORD_TOKEN", "KASHKA_CHANNELS")}
    updates = {key: value for key, value in updates.items() if value}
    if not updates:
        return
    lines = ENV.read_text(encoding="utf-8").splitlines()
    done = set()
    result = []
    for line in lines:
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            key = stripped.split("=", 1)[0].strip()
            if key in updates:
                indent = line[:len(line) - len(line.lstrip())]
                result.append(f"{indent}{key}={updates[key]}")
                done.add(key)
                continue
        result.append(line)
    for key in ("DISCORD_TOKEN", "KASHKA_CHANNELS"):
        if key in updates and key not in done:
            result.append(f"{key}={updates[key]}")
    ENV.write_text("\n".join(result) + "\n", encoding="utf-8")
    try:
        os.chmod(ENV, 0o600)
    except OSError:
        pass


def settings():
    load_env()
    if not ENV.exists() and not SETTINGS.exists() and not all(os.getenv(k) for k in ("DISCORD_TOKEN", "KASHKA_CHANNELS")):
        create_env_template()
        print("Создан файл .env. Впиши в него DISCORD_TOKEN и KASHKA_CHANNELS и запусти снова.")
        if os.name == "nt":
            try:
                os.startfile(str(ENV))
            except OSError:
                pass
        raise SystemExit("Заполни .env: DISCORD_TOKEN=... и KASHKA_CHANNELS=...")
    values = {}
    if SETTINGS.exists():
        for line in SETTINGS.read_text(encoding="utf-8-sig").splitlines():
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            key, sep, value = line.partition("=")
            key = key.strip()
            if not sep or key not in ("DISCORD_TOKEN", "KASHKA_CHANNELS") or key in values:
                raise SystemExit("Ошибка config.txt. Оставь по одной строке DISCORD_TOKEN= и KASHKA_CHANNELS=.")
            values[key] = value.strip()
    token = (os.getenv("DISCORD_TOKEN") or values.get("DISCORD_TOKEN", "")).strip()
    raw = os.getenv("KASHKA_CHANNELS") or values.get("KASHKA_CHANNELS", "")
    if not token or re.search(r"""[\s'"]""", token):
        raise SystemExit("В .env вставь Bot Token после DISCORD_TOKEN= без кавычек и пробелов.")
    if not re.fullmatch(r"\s*[1-9][0-9]{15,19}(?:\s*,\s*[1-9][0-9]{15,19})*\s*", raw):
        raise SystemExit("В .env укажи числовые ID текстовых каналов после KASHKA_CHANNELS= через запятую.")
    return token, {int(item) for item in raw.split(",")}


class DownloadError(Exception):
    pass


def is_lfs_pointer(path):
    try:
        with path.open("rb") as file:
            return file.read(64).startswith(b"version https://git-lfs.github.com/spec/")
    except OSError:
        return False


def valid(path, size=None, sha=None):
    if size is None:
        size = SIZE
    if sha is None:
        sha = SHA
    if not path.is_file() or path.stat().st_size != size:
        return False
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest() == sha


def download(url, part, size):
    offset = part.stat().st_size if part.exists() else 0
    headers = {"Range": f"bytes={offset}-"} if offset else {}
    try:
        response = urlopen(Request(url, headers=headers), timeout=60)
    except (OSError, HTTPException) as exc:
        raise DownloadError(f"HTTP {exc.code}" if hasattr(exc, "code") else type(exc).__name__) from exc

    with response:
        if response.status == 200:
            offset = 0  # Server ignored Range. Never append a full response.
        elif (response.status != 206 or not offset or
              response.headers.get("Content-Range") != f"bytes {offset}-{size - 1}/{size}"):
            raise DownloadError("неожиданный диапазон данных")
        if response.headers.get("Content-Length", str(size - offset)) != str(size - offset):
            raise DownloadError("неверный размер ответа")
        if offset:
            print(f"Продолжаю с {offset * 100 // size}%", flush=True)
        with part.open("ab" if offset else "wb") as out:
            done = offset
            while done < size:
                try:
                    chunk = response.read(min(2**20, size - done))
                except (OSError, HTTPException) as exc:
                    raise DownloadError(type(exc).__name__) from exc
                if not chunk:
                    raise DownloadError("загрузка прервалась")
                done += len(chunk)
                out.write(chunk)
                if done // (16 * 2**20) != (done - len(chunk)) // (16 * 2**20):
                    print(f"\rЗагрузка {done * 100 // size}%", end="", flush=True)


def ensure_download(path, size, sha, sources, title, size_text):
    if valid(path, size, sha):
        return
    if path == MODEL and not (path.parent / "config.json").is_file():
        raise SystemExit("Нет папки model с настройками. Распакуй весь архив целиком.")
    backup = None
    if path.exists() and not is_lfs_pointer(path):
        backup = path.with_name(path.name + ".bak")
        if backup.exists():
            raise SystemExit(
                f"Файл {path.name} повреждён. Перемести старый {backup.name} из {path.parent.name} и повтори запуск."
            )
    part = path.with_name(path.name + ".part")
    ready = False
    if part.exists() and part.stat().st_size >= size:
        if valid(part, size, sha):
            ready = True
        else:
            part.unlink()
    if not ready:
        for name, url in sources:
            print(f"Загружаю {title} с {name} ({size_text}). Не закрывай окно.", flush=True)
            try:
                download(url, part, size)
            except DownloadError as exc:
                print(f"\n{name}: {exc}. Пробую следующий источник.", flush=True)
                continue
            if valid(part, size, sha):
                ready = True
                break
            part.unlink()
            print(f"\n{name}: файл не совпадает по размеру или SHA-256. Пробую следующий источник.", flush=True)
    if not ready:
        links = "\n".join(url for _, url in sources)
        raise SystemExit(
            f"Не удалось скачать {title}. Повтори запуск для докачки или скачай файл вручную:\n{links}"
        )
    if backup is not None:
        path.rename(backup)
    part.replace(path)
    print(f"\rГотово: {title}. 100%")


def ensure_openvino_model():
    if not (OV_MODEL.parent / "openvino_model.xml").is_file():
        return
    ensure_download(OV_MODEL, OV_SIZE, OV_SHA, OV_SOURCES, "модель OpenVINO", "1,42 ГБ")


def ensure_model():
    print("Проверяю файл модели…", flush=True)
    ensure_download(MODEL, SIZE, SHA, MODEL_SOURCES, "модель PyTorch", "1,42 ГБ")
    ensure_openvino_model()


if __name__ == "__main__":
    import subprocess
    import sys

    marker = ROOT / ".venv" / "installed"
    requirements = ROOT / "requirements.txt"
    version = hashlib.sha256(requirements.read_bytes()).hexdigest()
    if not marker.exists() or marker.read_bytes() != version.encode():
        print("Установка библиотек. Первый запуск может занять несколько минут.", flush=True)
        result = subprocess.run([sys.executable, "-m", "pip", "install", "-r", str(requirements)])
        if result.returncode:
            raise SystemExit("Не удалось установить библиотеки. Проверь интернет и свободное место.")
        marker.write_bytes(version.encode())
