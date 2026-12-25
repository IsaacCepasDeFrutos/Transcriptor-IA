"""Local, offline text correction using explicitly installed language models."""

import argparse
import ctypes
from dataclasses import dataclass
from difflib import SequenceMatcher
import errno
import json
import os
from pathlib import Path
import re
import sys
import time
import unicodedata


MODELS = {
    "small": {
        "repo": "Qwen/Qwen2.5-0.5B-Instruct",
        "revision": "7ae557604adf67be50417f59c2c2f167def9a775",
        "size_gb": 1.0,
    },
    "medium": {
        "repo": "Qwen/Qwen2.5-1.5B-Instruct",
        "revision": "989aa7980e4cf806f80c7fef2b1adb7bc71aa306",
        "size_gb": 3.1,
    },
    "large": {
        "repo": "Qwen/Qwen2.5-7B-Instruct",
        "revision": "a09a35458c702b33eeacc393d103063234e8bc28",
        "size_gb": 15.0,
    },
}


def recommended_model():
    """Choose a conservative CPU model from physical RAM, not available VRAM."""
    try:
        if sys.platform == "win32":
            class MemoryStatus(ctypes.Structure):
                _fields_ = [
                    ("length", ctypes.c_ulong), ("load", ctypes.c_ulong),
                    ("total_physical", ctypes.c_ulonglong), ("available_physical", ctypes.c_ulonglong),
                    ("total_page", ctypes.c_ulonglong), ("available_page", ctypes.c_ulonglong),
                    ("total_virtual", ctypes.c_ulonglong), ("available_virtual", ctypes.c_ulonglong),
                    ("available_extended_virtual", ctypes.c_ulonglong),
                ]

            status = MemoryStatus()
            status.length = ctypes.sizeof(status)
            if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                raise OSError("No se pudo determinar la memoria física.")
            memory = status.total_physical
        else:
            memory = os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE")
    except (AttributeError, OSError, ValueError):
        return "small"
    return "medium" if memory >= 16 * 1024**3 else "small"


def correction_error_message(error: BaseException, model: str, platform=None) -> str:
    platform = sys.platform if platform is None else platform
    current = error
    visited = set()
    windows_code = None
    while current is not None and id(current) not in visited:
        visited.add(id(current))
        message = str(current)
        native_code = getattr(current, "winerror", None)
        if native_code in {8, 14, 1455}:
            windows_code = native_code
            break
        if isinstance(current, MemoryError) or (
            isinstance(current, OSError) and current.errno == errno.ENOMEM
        ):
            break
        has_os_error_code = isinstance(current, OSError) and (
            current.errno is not None or native_code is not None
        )
        if not has_os_error_code and platform == "win32":
            match = re.search(r"\b(?:os error|winerror)\s+(8|14|1455)\b", message, re.IGNORECASE)
            if match:
                windows_code = int(match.group(1))
                break
        elif not has_os_error_code and platform in {"linux", "darwin"} and re.search(
            r"\bos error\s+12\b", message, re.IGNORECASE
        ):
            break
        if not isinstance(current, OSError) and re.search(
            r"\bstd::bad_alloc\b|"
            r"\bDefaultCPUAllocator:\s*(?:not enough memory|can(?:not|'t) allocate memory)\b|"
            r"^(?:out of memory|not enough memory|can(?:not|'t) allocate memory|MPS backend out of memory)\b",
            message, re.IGNORECASE,
        ):
            break
        current = current.__cause__ if current.__cause__ is not None else (
            None if current.__suppress_context__ else current.__context__
        )
    else:
        return str(error)

    system, advice = {
        "win32": (
            "Windows",
            "Cierra otras aplicaciones y revisa el archivo de paginación (memoria virtual) y el espacio en disco.",
        ),
        "linux": (
            "Linux",
            "Libera RAM y revisa la swap y los límites de memoria del proceso o contenedor.",
        ),
        "darwin": (
            "macOS",
            "Cierra otras aplicaciones y revisa la presión de memoria en Monitor de Actividad y el espacio libre. "
            "macOS administra la memoria virtual automáticamente.",
        ),
    }.get(platform, ("El sistema", "Cierra otras aplicaciones y revisa la memoria disponible y el espacio libre."))
    model_advice = ""
    if model == "large":
        model_advice = (
            "Grande (7B) se carga en CPU con float32 y puede superar los 30 GB de memoria. "
            "Selecciona Mediano o Pequeño y guarda la configuración. "
        )
    elif model == "medium":
        model_advice = "Selecciona Pequeño y guarda la configuración para reducir el consumo de memoria. "
    code = f" (error {windows_code})" if windows_code is not None else ""
    return (
        f"{system}: no hay suficiente memoria disponible para completar la corrección{code}. "
        f"{model_advice}{advice} Después reintenta «Dar forma al texto». "
        "La transcripción original sigue disponible; no hace falta repetirla ni volver a descargar el modelo instalado."
    )


def model_directory(data_dir, name):
    if name not in MODELS:
        raise ValueError("Modelo de corrección no válido.")
    return Path(data_dir) / "correction_models" / name


def model_installed(data_dir, name):
    directory = model_directory(data_dir, name)
    marker = directory / "installed.json"
    try:
        metadata = json.loads(marker.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    if not isinstance(metadata, dict) or metadata.get("revision") != MODELS[name]["revision"]:
        return False
    if not all((directory / file).is_file() for file in ("config.json", "tokenizer.json")):
        return False
    index = directory / "model.safetensors.index.json"
    if index.exists():
        try:
            weights = set(json.loads(index.read_text(encoding="utf-8"))["weight_map"].values())
            if not weights or any(Path(name).name != name for name in weights):
                return False
            return all((directory / name).is_file() and (directory / name).stat().st_size > 0 for name in weights)
        except (OSError, ValueError, KeyError, TypeError):
            return False
    weights = directory / "model.safetensors"
    return weights.is_file() and weights.stat().st_size > 0


def install_model(data_dir, name, progress=None):
    from huggingface_hub import snapshot_download

    def report(phase, completed=0, total=None, message=""):
        if progress is not None:
            progress(phase, completed, total, message)

    directory = model_directory(data_dir, name)
    if model_installed(data_dir, name):
        report("done", message="El modelo ya está instalado y verificado.")
        return directory
    report("preparing", message="Conectando con Hugging Face y consultando los archivos del modelo.")
    directory.mkdir(parents=True, exist_ok=True)
    options = {}
    if progress is not None:
        from tqdm.auto import tqdm

        class DownloadProgress(tqdm):
            def __init__(self, *args, **kwargs):
                kwargs["disable"] = False
                super().__init__(*args, **kwargs)

            def display(self, msg=None, pos=None):
                completed = int(self.n)
                total = int(self.total) if self.total is not None else None
                message = (
                    f"Descargando archivos: {completed} de {total} completados."
                    if total is not None else "Descargando archivos del modelo."
                )
                report("downloading", completed, total, message)

        options["tqdm_class"] = DownloadProgress
    snapshot_download(
        repo_id=MODELS[name]["repo"],
        revision=MODELS[name]["revision"],
        local_dir=str(directory),
        token=False,
        allow_patterns=[
            "*.json", "*.safetensors", "merges.txt", "vocab.json",
            "tokenizer.model", "LICENSE",
        ],
        **options,
    )
    report("verifying", message="Descarga recibida. Verificando los archivos y los pesos del modelo.")
    marker = directory / "installed.json"
    marker.write_text(json.dumps({"revision": MODELS[name]["revision"]}), encoding="utf-8")
    if not model_installed(data_dir, name):
        marker.unlink(missing_ok=True)
        raise RuntimeError("La descarga del modelo de corrección está incompleta.")
    report("done", message="Modelo instalado y verificado. Listo para usar sin conexión.")
    return directory


def read_document(path):
    path = Path(path)
    if path.suffix.lower() == ".txt":
        return path.read_text(encoding="utf-8")
    if path.suffix.lower() == ".docx":
        from docx import Document
        return "\n\n".join(paragraph.text for paragraph in Document(path).paragraphs)
    if path.suffix.lower() == ".odt":
        from odf.opendocument import load
        from odf.text import P
        from odf.teletype import extractText
        return "\n\n".join(extractText(paragraph) for paragraph in load(str(path)).getElementsByType(P))
    raise ValueError("La corrección solo está disponible para TXT, DOCX y ODT.")


def write_document(path, text):
    path = Path(path)
    if not text.strip():
        raise ValueError("El texto corregido está vacío.")
    paragraphs = text.split("\n\n")
    if path.suffix.lower() == ".txt":
        path.write_text(text, encoding="utf-8")
    elif path.suffix.lower() == ".docx":
        from docx import Document
        document = Document()
        for paragraph in paragraphs:
            document.add_paragraph(paragraph)
        document.save(path)
    elif path.suffix.lower() == ".odt":
        from odf.opendocument import OpenDocumentText
        from odf.text import P
        document = OpenDocumentText()
        for paragraph in paragraphs:
            document.text.addElement(P(text=paragraph))
        document.save(str(path), addsuffix=False)
    else:
        raise ValueError("La corrección solo está disponible para TXT, DOCX y ODT.")


@dataclass(frozen=True)
class CorrectionResult:
    text: str
    has_rejected_changes: bool = False


class UnsafeCorrectionError(RuntimeError):
    pass


def _normalized_words(value):
    normalized = unicodedata.normalize("NFKD", value.casefold())
    normalized = "".join(char for char in normalized if not unicodedata.combining(char))
    return re.findall(r"[^\W_]+", normalized)


def _letter_scripts(value):
    scripts = set()
    for char in unicodedata.normalize("NFKD", value):
        if not unicodedata.category(char).startswith("L"):
            continue
        name = unicodedata.name(char, "")
        if name.startswith(("CJK ", "IDEOGRAPHIC ")):
            scripts.add("CJK")
        elif name:
            scripts.add(name.split()[0])
    return scripts


def validate_correction(original, corrected):
    timestamp_pattern = r"\[\d+(?:\.\d+)?s\s*-\s*\d+(?:\.\d+)?s\]"
    if re.findall(timestamp_pattern, original) != re.findall(timestamp_pattern, corrected):
        raise UnsafeCorrectionError("El modelo alteró marcas de tiempo de la transcripción.")
    if re.findall(r"\d+", original) != re.findall(r"\d+", corrected):
        raise UnsafeCorrectionError("El modelo alteró cifras de la transcripción; revisa el resultado original.")

    before, after = _normalized_words(original), _normalized_words(corrected)
    matcher = SequenceMatcher(None, before, after, autojunk=False)
    for operation, start, end, new_start, new_end in matcher.get_opcodes():
        if operation in {"insert", "delete"}:
            raise UnsafeCorrectionError("El modelo añadió u omitió palabras; se conserva la transcripción original.")
        if operation == "replace":
            old = "".join(before[start:end])
            new = "".join(after[new_start:new_end])
            if _letter_scripts(new) - _letter_scripts(old):
                raise UnsafeCorrectionError("El modelo introdujo caracteres de otra escritura.")
            if SequenceMatcher(None, old, new, autojunk=False).ratio() < 0.8:
                raise UnsafeCorrectionError("El modelo cambió demasiado el texto; se conserva la transcripción original.")


def retain_safe_corrections(original, corrected) -> CorrectionResult:
    try:
        validate_correction(original, corrected)
    except UnsafeCorrectionError:
        pass
    else:
        return CorrectionResult(corrected)

    pattern = r"[^\W_]+(?:[\u0300-\u036f]+[^\W_]*)*"
    before = list(re.finditer(pattern, original))
    after = list(re.finditer(pattern, corrected))
    if not before or not after:
        return CorrectionResult(original, has_rejected_changes=True)
    matcher = SequenceMatcher(
        None,
        ["".join(_normalized_words(match.group())) for match in before],
        ["".join(_normalized_words(match.group())) for match in after],
        autojunk=False,
    )
    pieces = []
    previous_end = 0
    previous_new_end = None

    def append_piece(start, end, value, new_start=None, new_end=None):
        nonlocal previous_end, previous_new_end
        gap = original[previous_end:start]
        # Keep punctuation around rejected edits; paragraph breaks can use a surviving word as an anchor.
        if new_start is not None and new_start == previous_new_end:
            gap = corrected[after[new_start - 1].end():after[new_start].start()]
        elif new_start is not None and new_start > 0:
            candidate_gap = corrected[after[new_start - 1].end():after[new_start].start()]
            if re.search(r"\n\s*\n", candidate_gap):
                gap = gap.rstrip() + "\n\n"
        pieces.extend((gap, value))
        previous_end, previous_new_end = end, new_end

    for operation, start, end, new_start, new_end in matcher.get_opcodes():
        if operation == "insert":
            continue
        if operation == "equal":
            for old, new in zip(range(start, end), range(new_start, new_end)):
                value = after[new].group()
                if new != previous_new_end and before[old].group().casefold() == value.casefold():
                    value = before[old].group()
                append_piece(before[old].start(), before[old].end(), value, new, new + 1)
            continue
        source = original[before[start].start():before[end - 1].end()]
        if operation == "replace":
            candidate = corrected[after[new_start].start():after[new_end - 1].end()]
            try:
                validate_correction(source, candidate)
            except UnsafeCorrectionError:
                pass
            else:
                append_piece(before[start].start(), before[end - 1].end(), candidate, new_start, new_end)
                continue
        append_piece(before[start].start(), before[end - 1].end(), source)
    pieces.append(original[previous_end:])
    result = "".join(pieces)
    try:
        validate_correction(original, result)
    except UnsafeCorrectionError:
        return CorrectionResult(original, has_rejected_changes=True)
    return CorrectionResult(result, has_rejected_changes=True)


def _remove_model_line_breaks(original, corrected):
    words = _normalized_words(original)
    source_words = set(words)
    source_pairs = set(zip(words, words[1:]))

    def replace_break(match):
        left, right = match.group(1), match.group(2)
        left_word = "".join(_normalized_words(left))
        right_word = "".join(_normalized_words(right))
        joined = left_word + right_word
        separator = "" if joined in source_words and (left_word, right_word) not in source_pairs else " "
        return left + separator + right

    pattern = r"([^\W_]+)[ \t]*[\r\n]+[ \t]*([^\W_]+)"
    while re.search(pattern, corrected):
        corrected = re.sub(pattern, replace_break, corrected)
    return re.sub(r"\s*[\r\n]+\s*", " ", corrected)


def split_text(text, tokenizer, max_tokens=256):
    offsets = tokenizer(text, add_special_tokens=False, return_offsets_mapping=True)["offset_mapping"]
    chunks = []
    start_token = 0
    start_char = 0
    while start_token < len(offsets):
        end_token = min(start_token + max_tokens, len(offsets))
        if end_token < len(offsets):
            boundaries = [
                index for index in range(start_token + 1, end_token + 1)
                if offsets[index][0] > start_char and offsets[index - 1][1] <= offsets[index][0]
            ]
            if not boundaries:
                raise ValueError("No se pudo dividir la transcripción sin perder caracteres.")
            word_boundaries = [
                index for index in boundaries
                if text[offsets[index][0] - 1].isspace() or text[offsets[index][0]].isspace()
            ]
            end_token = (word_boundaries or boundaries)[-1]
        while True:
            if end_token == len(offsets):
                end_char = len(text)
            else:
                end_char = offsets[end_token][0]
            chunk = text[start_char:end_char].strip()
            if chunk and len(tokenizer.encode(chunk, add_special_tokens=False)) <= max_tokens:
                break
            boundaries = [
                index for index in range(start_token + 1, end_token + 1)
                if index < len(offsets) and offsets[index][0] > start_char
                and offsets[index - 1][1] <= offsets[index][0]
            ]
            if not boundaries:
                raise ValueError("No se pudo dividir la transcripción sin perder caracteres.")
            if end_token < len(offsets) and boundaries[-1] == end_token:
                boundaries.pop()
            if not boundaries:
                raise ValueError("No se pudo dividir la transcripción sin perder caracteres.")
            word_boundaries = [
                index for index in boundaries
                if text[offsets[index][0] - 1].isspace() or text[offsets[index][0]].isspace()
            ]
            end_token = (word_boundaries or boundaries)[-1]
        chunks.append(chunk)
        start_token, start_char = end_token, end_char
    if not chunks:
        raise ValueError("La transcripción está vacía.")
    return chunks


def correct_text(text, directory, progress, cancelled) -> CorrectionResult:
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer

    if not text.strip():
        raise ValueError("La transcripción está vacía.")
    if cancelled():
        raise InterruptedError("Corrección cancelada.")
    progress(0.0, None, "Cargando modelo de corrección")
    tokenizer = AutoTokenizer.from_pretrained(str(directory), local_files_only=True, trust_remote_code=False)
    progress(0.0, None, "Cargando los pesos del modelo en CPU; puede tardar varios minutos")
    model = AutoModelForCausalLM.from_pretrained(
        str(directory), local_files_only=True, trust_remote_code=False,
        use_safetensors=True, torch_dtype=torch.float32,
    )
    model.eval()
    chunks = [
        (chunk, 0)
        for line in re.split(r"\r\n|\r|\n", text)
        if line.strip()
        for chunk in split_text(line, tokenizer)
    ]
    output = []
    has_rejected_changes = False
    started = time.monotonic()
    source_position = 0
    index = 0
    while index < len(chunks):
        source, retries = chunks[index]
        if cancelled():
            raise InterruptedError("Corrección cancelada.")
        source_start = text.index(source, source_position)
        elapsed = time.monotonic() - started
        fraction = source_start / len(text)
        eta = elapsed * (1 - fraction) / fraction if fraction else None
        progress(fraction, eta, f"Corrigiendo fragmento {index + 1} de {len(chunks)}")
        messages = [
            {"role": "system", "content": (
                "Corrige solo la ortografía y puntuación del texto. No traduzcas, no añadas ni "
                "elimines palabras, no cambies el significado ni los saltos de línea. Devuelve "
                "únicamente el texto corregido."
            )},
            {"role": "user", "content": "Yo teno que envíar el correo."},
            {"role": "assistant", "content": "Yo tengo que enviar el correo."},
            {"role": "user", "content": source},
        ]
        inputs = tokenizer.apply_chat_template(
            messages, tokenize=True, add_generation_prompt=True, return_tensors="pt",
        )
        token_count = len(tokenizer.encode(source, add_special_tokens=False))
        limit = min(512, 2 * token_count + 32)
        failure = None
        try:
            with torch.inference_mode():
                generated = model.generate(
                    inputs, attention_mask=torch.ones_like(inputs), max_new_tokens=limit, do_sample=False,
                    pad_token_id=tokenizer.eos_token_id,
                )[0, inputs.shape[-1]:]
        except (MemoryError, OSError, RuntimeError) as exc:
            if correction_error_message(exc, "small") == str(exc):
                raise
            failure = exc
        if failure is None and len(generated) >= limit and generated[-1].item() != tokenizer.eos_token_id:
            failure = "truncated"
        if failure is not None:
            # Memoria insuficiente: fragmentos más pequeños necesitan menos memoria; reintentamos más veces.
            max_retries = 2 if failure == "truncated" else 4
            smaller_chunks = []
            if retries < max_retries and token_count >= 2:
                try:
                    smaller_chunks = split_text(source, tokenizer, max_tokens=token_count // 2)
                except ValueError:
                    smaller_chunks = []
            if len(smaller_chunks) >= 2:
                chunks[index:index + 1] = [(chunk, retries + 1) for chunk in smaller_chunks]
                reason = "Corrección truncada" if failure == "truncated" else "Memoria insuficiente"
                progress(fraction, eta, f"{reason}; reintentando con fragmentos más pequeños.")
                continue
            if failure != "truncated":
                raise failure
            # El modelo no cierra este fragmento: se conserva el original y se continúa.
            output.append(text[source_position:source_start])
            output.append(source)
            source_position = source_start + len(source)
            has_rejected_changes = True
            completed = 1.0 if index + 1 == len(chunks) else source_position / len(text)
            elapsed = time.monotonic() - started
            progress(
                completed, elapsed * (1 - completed) / completed,
                "Corrigiendo texto (se conservaron pasajes originales por cambios dudosos)",
            )
            index += 1
            continue
        corrected = tokenizer.decode(generated, skip_special_tokens=True).strip()
        if not corrected:
            raise RuntimeError("El modelo devolvió un fragmento vacío.")
        if re.search(r"[\r\n]", corrected):
            corrected = _remove_model_line_breaks(source, corrected)
            has_rejected_changes = True
        progress(fraction, eta, f"Validando fragmento {index + 1} de {len(chunks)}")
        correction = retain_safe_corrections(source, corrected)
        has_rejected_changes = has_rejected_changes or correction.has_rejected_changes
        output.append(text[source_position:source_start])
        output.append(correction.text)
        source_position = source_start + len(source)
        completed = 1.0 if index + 1 == len(chunks) else source_position / len(text)
        elapsed = time.monotonic() - started
        message = "Corrigiendo texto"
        if has_rejected_changes:
            message += " (se conservaron pasajes originales por cambios dudosos)"
        progress(completed, elapsed * (1 - completed) / completed, message)
        index += 1
    output.append(text[source_position:])
    result = "".join(output)
    if re.findall(r"\d+", text) != re.findall(r"\d+", result):
        raise RuntimeError("El modelo alteró cifras de la transcripción; revisa el resultado original.")
    timestamp_pattern = r"\[\d+(?:\.\d+)?s\s*-\s*\d+(?:\.\d+)?s\]"
    if re.findall(timestamp_pattern, text) != re.findall(timestamp_pattern, result):
        raise RuntimeError("El modelo alteró marcas de tiempo de la transcripción.")
    return CorrectionResult(result, has_rejected_changes)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--install", action="store_true", required=True)
    parser.add_argument("--data-dir", required=True)
    parser.add_argument("--model", choices=MODELS, default=None)
    args = parser.parse_args()
    name = args.model or recommended_model()
    print(f"Descargando modelo de corrección {name} ({MODELS[name]['size_gb']} GB aprox.)...")
    install_model(args.data_dir, name)
    print(f"Modelo de corrección disponible: {name}")


if __name__ == "__main__":
    main()
