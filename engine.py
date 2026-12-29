from pathlib import Path
import os
import re

import torch

from transformers import AutoTokenizer, GPT2LMHeadModel

ROOT = Path(__file__).resolve().parent
BASE = ROOT / "model"
OV_CANDIDATES = (ROOT / "model-ov-fp32", ROOT / "model_ov_fp32")


def prompt(history, message):
    return "".join(f"Человек: {q}\nКашка: {a}\n" for q, a in history[-4:]) + f"Человек: {message}\nКашка:"


def openvino_dir():
    custom = os.getenv("KASHKA_OV_DIR")
    if custom:
        path = Path(custom).expanduser()
        return path if (path / "openvino_model.xml").is_file() else None
    for path in OV_CANDIDATES:
        if (path / "openvino_model.xml").is_file():
            return path
    return None


def _openvino_ready():
    if openvino_dir() is None:
        return False
    try:
        import openvino  # noqa: F401
        from optimum.intel import OVModelForCausalLM  # noqa: F401
    except Exception:
        return False
    return True


def backend():
    choice = os.getenv("KASHKA_BACKEND", "auto").strip().lower()
    if choice in ("openvino", "ov"):
        return "openvino"
    if choice in ("pytorch", "torch", "pt"):
        return "pytorch"
    if choice not in ("", "auto"):
        raise SystemExit("KASHKA_BACKEND должен быть auto, openvino или pytorch.")
    device = os.getenv("KASHKA_DEVICE", "").strip().lower()
    if device == "cuda":
        return "pytorch"
    if device == "cpu":
        return "openvino" if _openvino_ready() else "pytorch"
    # auto: GPU if present (as before, on CPU unless KASHKA_DEVICE=cuda),
    # otherwise OpenVINO (fp32, without quantization) on CPU when the IR and runtime are available.
    if torch.cuda.is_available():
        return "pytorch"
    return "openvino" if _openvino_ready() else "pytorch"


def _physical_cores():
    try:
        import psutil
        cores = psutil.cpu_count(logical=False)
        if cores:
            return cores
    except Exception:
        pass
    try:
        cores = set()
        for cpu in Path("/sys/devices/system/cpu").glob("cpu[0-9]*"):
            package = (cpu / "topology/physical_package_id").read_text().strip()
            core = (cpu / "topology/core_id").read_text().strip()
            cores.add((package, core))
        if cores:
            return len(cores)
    except OSError:
        pass
    return max(1, (os.cpu_count() or 2) // 2)


MAX_THREADS = 6


def default_ov_threads():
    # Be polite on a shared server: at most half of physical cores, hard cap 6.
    return max(1, min(MAX_THREADS, _physical_cores() // 2))


def _load_openvino():
    path = openvino_dir()
    if path is None:
        raise RuntimeError("Не найдена модель OpenVINO (model-ov-fp32/openvino_model.xml). "
                           "Укажи папку в KASHKA_OV_DIR или верни KASHKA_BACKEND=pytorch.")
    try:
        from optimum.intel import OVModelForCausalLM
    except ImportError as exc:
        raise RuntimeError("Для OpenVINO установи зависимости: pip install -r requirements-openvino.txt") from exc
    threads = os.getenv("KASHKA_OV_THREADS")
    try:
        threads = max(1, min(MAX_THREADS, int(threads))) if threads else default_ov_threads()
    except ValueError:
        threads = default_ov_threads()
    ov_config = {"PERFORMANCE_HINT": "LATENCY", "INFERENCE_NUM_THREADS": threads}
    model = OVModelForCausalLM.from_pretrained(path, device="CPU", ov_config=ov_config).eval()
    print(f"Кашка: OpenVINO fp32, {path.name}, CPU, потоков: {threads}", flush=True)
    return model


def load():
    tok = AutoTokenizer.from_pretrained(BASE, local_files_only=True)
    if backend() == "openvino":
        return tok, _load_openvino()
    model = GPT2LMHeadModel.from_pretrained(BASE, local_files_only=True, use_safetensors=True).eval()
    if os.getenv("KASHKA_DEVICE", "").strip().lower() == "cuda" and torch.cuda.is_available():
        model = model.to("cuda")
    return tok, model


@torch.inference_mode()
def reply(tok, model, history, message, limit=40, benchmark=False, blocked=()):
    ids = tok.encode(prompt(history, message), add_special_tokens=False)[-192:]
    x = torch.tensor([ids], device=model.device)
    kwargs = dict(max_new_tokens=limit, pad_token_id=tok.pad_token_id, use_cache=True)
    if benchmark:
        kwargs.update(min_new_tokens=limit, do_sample=False)
    else:
        if blocked:
            kwargs["bad_words_ids"] = [tok.encode(" " + word, add_special_tokens=False) for word in blocked]
        kwargs.update(do_sample=True, temperature=0.85, top_p=0.92, repetition_penalty=1.12,
                      eos_token_id=[tok.eos_token_id, tok.encode("\n", add_special_tokens=False)[0]])
    output = model.generate(x, attention_mask=torch.ones_like(x), **kwargs)
    return tok.decode(output[0, len(ids):], skip_special_tokens=True).split("\n")[0].strip()


def canonical(text):
    return " ".join(re.findall(r"\w+", text.casefold().replace("ё", "е")))
