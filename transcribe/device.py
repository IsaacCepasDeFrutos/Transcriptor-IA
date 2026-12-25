"""Selección del dispositivo de cómputo para Whisper: NVIDIA CUDA, Apple MPS o CPU.

El acelerador se comprueba con una operación real (se crean tensores, se
multiplican y se sincroniza el dispositivo). Si la prueba falla, se usa la CPU
con un motivo legible y un aviso que indica qué hacer para recuperar la GPU.

Uso desde la línea de órdenes (con el entorno virtual activado):

    python -m transcribe.device            # informe legible del dispositivo y del entorno
    python -m transcribe.device --json     # el mismo informe en JSON
    python -m transcribe.device --smoke    # prueba de humo: confirma que la GPU se usa de verdad
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import platform
import re
import shutil
import subprocess
import sys
import time
import warnings
from dataclasses import asdict, dataclass, replace

logger = logging.getLogger(__name__)

PREFERENCES = ("auto", "cpu", "gpu")
REINSTALL_HINT = "vuelve a ejecutar el instalador (INSTALAR.sh en Linux/macOS o INSTALAR.bat en Windows)"
_MIB = 1024 * 1024
_PROBE_SIZE = 32
_INCOMPATIBLE_GPU = re.compile(r"not compatible|no kernel image|cuda capability", re.IGNORECASE)
_DRIVER_VERSION = re.compile(r"(?:Driver|KMD) Version\s*:\s*([0-9]+(?:\.[0-9]+)*)")
_CUDA_VERSION = re.compile(r"CUDA (?:UMD )?Version\s*:\s*([0-9]+\.[0-9]+)")


@dataclass(frozen=True)
class DeviceInfo:
    """Dispositivo elegido y por qué. ``type`` es ``cuda``, ``mps`` o ``cpu``."""

    type: str
    name: str
    reason: str
    preference: str = "auto"
    index: int = 0
    memory_mb: int | None = None
    compute_capability: str | None = None
    warnings: tuple[str, ...] = ()

    @property
    def torch_device(self) -> str:
        """Cadena que se pasa a PyTorch y a Whisper (``cuda``, ``cuda:1``, ``mps`` o ``cpu``)."""
        return f"cuda:{self.index}" if self.type == "cuda" and self.index else self.type

    @property
    def is_accelerated(self) -> bool:
        return self.type != "cpu"

    def to_dict(self) -> dict:
        data = asdict(self)
        data["warnings"] = list(self.warnings)
        data["torch_device"] = self.torch_device
        return data


@dataclass(frozen=True)
class _Problem:
    reason: str
    advice: str | None = None


def normalize_preference(value) -> tuple[str, int]:
    """Convierte la preferencia en ``(preferencia, índice de GPU)``.

    Acepta ``auto``, ``cpu`` y ``gpu`` (las opciones de la interfaz) y, por
    compatibilidad con configuraciones anteriores, ``cuda``, ``cuda:N`` y ``mps``.
    """
    text = str(value if value is not None else "auto").strip().lower()
    if text in ("", "auto"):
        return "auto", 0
    if text in ("cpu", "gpu", "mps"):
        return text, 0
    match = re.fullmatch(r"cuda(?::(\d+))?", text)
    if match:
        return "cuda", int(match.group(1) or 0)
    raise ValueError(f"Preferencia de dispositivo no válida: {value!r}")


def select_device(preference="auto") -> DeviceInfo:
    """Elige el dispositivo comprobándolo de verdad; la CPU es siempre el último recurso.

    ``auto`` y ``gpu`` prueban CUDA y después MPS; ``cpu`` no prueba nada. Con
    ``gpu`` (o ``cuda``/``mps``) acabar en CPU siempre genera un aviso; con
    ``auto`` solo cuando hay una GPU que no se puede aprovechar.
    """
    notes = []
    try:
        pref, index = normalize_preference(preference)
    except ValueError:
        pref, index = "auto", 0
        notes.append(
            f"La preferencia de dispositivo «{preference}» no es válida; se usa la detección automática "
            "(valores admitidos: auto, cpu o gpu)."
        )
    if pref == "cpu":
        return DeviceInfo("cpu", _cpu_name(), "CPU elegida en la configuración.", "cpu", warnings=tuple(notes))

    torch = _import_torch()
    if torch is None:
        return DeviceInfo(
            "cpu", _cpu_name(), "PyTorch no está instalado o no se puede cargar.", pref,
            warnings=tuple(notes + [f"No se puede cargar PyTorch; {REINSTALL_HINT}."]),
        )

    problems = []
    probes = []
    if pref in ("auto", "gpu", "cuda"):
        probes.append(lambda: _try_cuda(torch, index))
    if pref in ("auto", "gpu", "mps"):
        probes.append(lambda: _try_mps(torch))
    for probe in probes:
        result = probe()
        if isinstance(result, DeviceInfo):
            return replace(result, preference=pref, warnings=tuple(notes))
        if result is not None:
            problems.append(result)

    advices = [problem.advice for problem in problems if problem.advice]
    if pref != "auto" and not advices:
        target = {"gpu": "la GPU", "cuda": "una GPU NVIDIA (CUDA)", "mps": "la GPU de Apple (MPS)"}[pref]
        advices.append(f"Se pidió usar {target}, pero este equipo no tiene ninguna compatible; se usa la CPU.")
    reason = next((problem.reason for problem in problems if problem.advice), None) or next(
        (problem.reason for problem in problems), "No hay ninguna GPU compatible (NVIDIA CUDA o Apple MPS)."
    )
    return DeviceInfo("cpu", _cpu_name(), reason, pref, warnings=tuple(notes + advices))


def _try_cuda(torch, index):
    version = getattr(torch, "__version__", "?")
    build = getattr(torch.version, "cuda", None) or getattr(torch.version, "hip", None)
    if not build:
        return _cpu_build_problem(version)

    try:
        available = bool(torch.cuda.is_available())
    except Exception as exc:  # noqa: BLE001 - PyTorch puede fallar al iniciar el driver
        available, detail = False, _short(exc)
    else:
        detail = None
    if not available:
        gpus = query_nvidia_gpus()
        if not gpus:
            return _Problem("No se ha detectado ninguna GPU NVIDIA.")
        return _Problem(
            f"PyTorch {version} no puede acceder a la GPU {gpus[0]['name']}.",
            f"Hay una GPU NVIDIA ({gpus[0]['name']}), pero PyTorch {version} (CUDA {build}) no puede usarla"
            + (f" ({detail})" if detail else "")
            + ". Suele deberse a un driver NVIDIA ausente, sin cargar o demasiado antiguo: actualiza el driver,"
            f" reinicia y, si sigue igual, {REINSTALL_HINT}. Mientras tanto se usa la CPU.",
        )

    count = _safe(lambda: int(torch.cuda.device_count()), 1)
    if index >= count:
        return _Problem(
            f"La GPU CUDA {index} no existe.",
            f"Se pidió la GPU CUDA número {index}, pero solo hay {count}; se usa la CPU. Usa «gpu» o «cuda:0».",
        )

    device = f"cuda:{index}"
    name = None
    try:
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            name = torch.cuda.get_device_name(index)
            properties = torch.cuda.get_device_properties(index)
            _matmul_probe(torch, device, lambda: torch.cuda.synchronize(device))
        incompatible = [str(item.message) for item in caught if _INCOMPATIBLE_GPU.search(str(item.message))]
        if incompatible:
            raise RuntimeError(incompatible[0].strip().splitlines()[0])
    except Exception as exc:  # noqa: BLE001 - cualquier fallo del acelerador debe acabar en CPU
        gpu = name or "NVIDIA"
        return _Problem(
            f"La GPU {gpu} no ha superado la prueba de funcionamiento con PyTorch {version}.",
            f"La GPU {gpu} no funciona con el PyTorch instalado ({version}, CUDA {build}): {_short(exc)}."
            f" Se usa la CPU. Para usar la GPU, {REINSTALL_HINT}: elegirá la versión de PyTorch adecuada"
            " para tu GPU y tu driver. Si el problema continúa, actualiza el driver NVIDIA.",
        )

    major, minor = getattr(properties, "major", None), getattr(properties, "minor", None)
    total_memory = getattr(properties, "total_memory", None)
    return DeviceInfo(
        "cuda",
        name,
        f"GPU NVIDIA verificada con una operación real (PyTorch {version}, CUDA {build}).",
        index=index,
        memory_mb=int(total_memory // _MIB) if total_memory else None,
        compute_capability=f"{major}.{minor}" if major is not None and minor is not None else None,
    )


def _cpu_build_problem(version):
    if sys.platform == "darwin":
        return None
    gpus = query_nvidia_gpus()
    if not gpus:
        return _Problem(f"PyTorch {version} es una compilación solo para CPU y no hay GPU NVIDIA.")
    gpu = gpus[0]
    capability = _capability_number(gpu.get("compute_capability"))
    if capability is not None and capability < 50:
        return _Problem(
            f"La GPU {gpu['name']} (capacidad {gpu['compute_capability']}) es demasiado antigua para las"
            " versiones actuales de PyTorch; se usa la CPU."
        )
    return _Problem(
        f"PyTorch {version} es una compilación solo para CPU y no puede usar la GPU {gpu['name']}.",
        f"Hay una GPU NVIDIA ({gpu['name']}), pero el PyTorch instalado ({version}) es una compilación solo"
        f" para CPU, así que la transcripción va mucho más lenta. Para usar la GPU, {REINSTALL_HINT}:"
        " instalará PyTorch con CUDA y comprobará que funciona. Si vuelve a quedarse en CPU, revisa"
        " install.log; lo habitual es que haga falta actualizar el driver NVIDIA.",
    )


def _try_mps(torch):
    version = getattr(torch, "__version__", "?")
    apple_silicon = _is_apple_silicon()
    backend = getattr(getattr(torch, "backends", None), "mps", None)
    if backend is None or not _safe(backend.is_built, False):
        if not apple_silicon:
            return None
        return _Problem(
            f"PyTorch {version} no incluye soporte para MPS.",
            f"Este Mac tiene Apple Silicon, pero PyTorch {version} no incluye MPS; {REINSTALL_HINT}."
            " Mientras tanto se usa la CPU.",
        )
    if not _safe(backend.is_available, False):
        if not apple_silicon:
            return _Problem("MPS no está disponible en este equipo.")
        macos = platform.mac_ver()[0] or "desconocida"
        return _Problem(
            "La GPU de Apple (MPS) no está disponible.",
            f"MPS no está disponible en este Mac (macOS {macos}). Las versiones actuales de PyTorch solo"
            " activan MPS en macOS 15 o posterior con Apple Silicon: actualiza macOS y, después,"
            f" {REINSTALL_HINT}. Mientras tanto se usa la CPU.",
        )
    try:
        _matmul_probe(torch, "mps", torch.mps.synchronize)
    except Exception as exc:  # noqa: BLE001
        return _Problem(
            "La GPU de Apple (MPS) no ha superado la prueba de funcionamiento.",
            f"MPS no funciona con PyTorch {version}: {_short(exc)}. Se usa la CPU; si acabas de actualizar"
            f" macOS, {REINSTALL_HINT}.",
        )
    whisper_error = _probe_whisper(torch, "mps")
    if whisper_error:
        return _Problem(
            "Whisper no funciona en la GPU de Apple (MPS) con este PyTorch.",
            f"MPS funciona, pero Whisper falla en MPS con PyTorch {version}: {whisper_error}. Se usa la CPU,"
            " que es estable para Whisper en este Mac.",
        )
    memory = _safe(lambda: int(torch.mps.recommended_max_memory()) // _MIB, None)
    return DeviceInfo(
        "mps",
        "GPU de Apple Silicon (MPS)",
        f"GPU de Apple (MPS) verificada con una operación real y con Whisper (PyTorch {version}).",
        memory_mb=memory or None,
    )


def _matmul_probe(torch, device, synchronize):
    matrix = torch.ones((_PROBE_SIZE, _PROBE_SIZE), device=device)
    total = (matrix @ matrix).sum()
    synchronize()
    value = float(total.item())
    expected = float(_PROBE_SIZE**3)
    if value != expected:
        raise RuntimeError(f"resultado incorrecto en la prueba ({value} en lugar de {expected})")


def _probe_whisper(torch, device):
    """Ejecuta un Whisper diminuto con pesos aleatorios (sin descargas) en ``device``.

    Cubre lo que hace ``whisper.load_model`` (mover el modelo, incluido su búfer
    disperso de cabezas de alineación) y un paso de codificador y decodificador
    en la precisión que usa la transcripción. Devuelve ``None`` si funciona o si
    Whisper no está instalado, o el error resumido si falla.
    """
    try:
        from whisper.model import ModelDimensions, Whisper
    except Exception:  # noqa: BLE001 - Whisper aún no instalado (p. ej., durante la instalación)
        return None
    try:
        dims = ModelDimensions(
            n_mels=80, n_audio_ctx=4, n_audio_state=64, n_audio_head=2, n_audio_layer=1,
            n_vocab=64, n_text_ctx=4, n_text_state=64, n_text_head=2, n_text_layer=1,
        )
        dtype = torch.float32 if device == "cpu" else torch.float16
        model = Whisper(dims)
        with torch.no_grad():
            # Algunos parámetros de Whisper nacen con torch.empty (memoria sin iniciar).
            for parameter in model.parameters():
                parameter.normal_(0.0, 0.02)
        model = model.to(device)
        with torch.no_grad():
            mel = torch.zeros((1, dims.n_mels, 2 * dims.n_audio_ctx), device=device, dtype=dtype)
            logits = model.logits(torch.zeros((1, 1), dtype=torch.long, device=device), model.embed_audio(mel))
            finite = bool(torch.isfinite(logits.float()).all().item())
    except Exception as exc:  # noqa: BLE001
        return _short(exc)
    return None if finite else "la salida contiene valores no válidos (NaN o infinito)"


def query_nvidia_gpus(timeout=10.0) -> list[dict]:
    """GPU NVIDIA según ``nvidia-smi``; lista vacía si no hay driver o la orden falla."""
    executable = shutil.which("nvidia-smi")
    if not executable:
        return []
    for fields in (("name", "memory.total", "compute_cap", "driver_version"), ("name", "memory.total", "driver_version")):
        output = _run([executable, f"--query-gpu={','.join(fields)}", "--format=csv,noheader,nounits"], timeout)
        gpus = []
        for line in (output or "").splitlines():
            values = [value.strip() for value in line.split(",")]
            if len(values) != len(fields) or not values[0]:
                continue
            row = dict(zip(fields, values))
            gpus.append({
                "name": row["name"],
                "memory_mb": int(row["memory.total"]) if row["memory.total"].isdigit() else None,
                "compute_capability": row.get("compute_cap") or None,
                "driver_version": row.get("driver_version") or None,
            })
        if gpus:
            return gpus
    return []


def parse_nvidia_smi(text) -> dict:
    """Extrae el driver y la versión CUDA máxima de la salida de ``nvidia-smi`` o ``nvidia-smi -q``.

    Admite la cabecera clásica (``Driver Version: … CUDA Version: 12.4``) y la de
    los drivers recientes (``KMD Version: … CUDA UMD Version: 13.5``).
    """
    driver = _DRIVER_VERSION.search(text or "")
    cuda = _CUDA_VERSION.search(text or "")
    return {"driver_version": driver.group(1) if driver else None, "cuda_version": cuda.group(1) if cuda else None}


def describe_environment() -> dict:
    """Resumen del entorno de aceleración para el diagnóstico de la aplicación."""
    info = {
        "python": platform.python_version(),
        "platform": f"{platform.system()} {platform.release()} ({platform.machine()})",
        "torch": None,
        "torch_build": "PyTorch no instalado",
        "torch_cuda": None,
        "cudnn": None,
        "cuda_arch_list": [],
        "mps_built": False,
        "mps_available": False,
        "nvidia_gpus": [],
        "nvidia_driver": None,
        "nvidia_driver_cuda": None,
    }
    torch = _import_torch()
    if torch is not None:
        cuda = getattr(torch.version, "cuda", None)
        hip = getattr(torch.version, "hip", None)
        mps = getattr(getattr(torch, "backends", None), "mps", None)
        info["torch"] = getattr(torch, "__version__", None)
        info["torch_cuda"] = cuda
        info["mps_built"] = bool(mps is not None and _safe(mps.is_built, False))
        info["mps_available"] = bool(info["mps_built"] and _safe(mps.is_available, False))
        if cuda or hip:
            info["torch_build"] = f"CUDA {cuda}" if cuda else f"ROCm {hip}"
            info["cudnn"] = _safe(lambda: torch.backends.cudnn.version(), None)
            info["cuda_arch_list"] = _safe(lambda: list(torch.cuda.get_arch_list()), [])
        else:
            info["torch_build"] = "MPS (Apple)" if info["mps_built"] else "solo CPU"
    if sys.platform != "darwin":
        info["nvidia_gpus"] = query_nvidia_gpus()
    if info["nvidia_gpus"]:
        executable = shutil.which("nvidia-smi")
        header = parse_nvidia_smi(_run([executable], 10.0) if executable else "")
        if not header["cuda_version"] and executable:
            header = parse_nvidia_smi(_run([executable, "-q"], 10.0))
        info["nvidia_driver"] = header["driver_version"] or info["nvidia_gpus"][0].get("driver_version")
        info["nvidia_driver_cuda"] = header["cuda_version"]
    return info


def run_smoke_test(info: DeviceInfo, size=2048, repeats=5) -> dict:
    """Mide una multiplicación de matrices y ejecuta Whisper diminuto en el dispositivo elegido."""
    torch = _import_torch()
    if torch is None:
        raise RuntimeError("PyTorch no está instalado.")
    device = info.torch_device
    if info.type == "cuda":
        torch.cuda.reset_peak_memory_stats(device)

    def synchronize():
        if info.type == "cuda":
            torch.cuda.synchronize(device)
        elif info.type == "mps":
            torch.mps.synchronize()

    def matmul_ms(target, sync, count):
        a = torch.randn((size, size), device=target)
        b = torch.randn((size, size), device=target)
        (a @ b).sum().item()
        sync()
        started = time.perf_counter()
        for _ in range(count):
            result = a @ b
        sync()
        result.sum().item()
        return (time.perf_counter() - started) * 1000 / count

    report = {"device": device, "name": info.name, "matmul_size": size}
    report["matmul_ms"] = round(matmul_ms(device, synchronize, repeats), 2)
    if info.is_accelerated:
        report["cpu_matmul_ms"] = round(matmul_ms("cpu", lambda: None, max(1, repeats // 2)), 2)
        report["speedup"] = round(report["cpu_matmul_ms"] / max(report["matmul_ms"], 1e-6), 1)
    whisper_error = _probe_whisper(torch, device)
    try:
        import whisper  # noqa: F401
        report["whisper"] = whisper_error or "ok"
    except Exception:  # noqa: BLE001
        report["whisper"] = "no instalado"
    if info.type == "cuda":
        report["gpu_memory_mb"] = round(torch.cuda.max_memory_allocated(device) / _MIB, 1)
    elif info.type == "mps":
        report["gpu_memory_mb"] = round(_safe(torch.mps.current_allocated_memory, 0) / _MIB, 1)
    return report


def _import_torch():
    try:
        import torch
    except Exception as exc:  # noqa: BLE001 - incluye DLL o bibliotecas nativas rotas
        logger.warning("No se pudo importar PyTorch: %s", _short(exc))
        return None
    return torch


def _is_apple_silicon():
    return sys.platform == "darwin" and platform.machine() == "arm64"


def _cpu_name():
    threads = os.cpu_count()
    return f"CPU ({threads} hilos)" if threads else "CPU"


def _capability_number(value):
    match = re.fullmatch(r"(\d+)\.(\d+)", str(value or ""))
    return int(match.group(1)) * 10 + int(match.group(2)) if match else None


def _run(command, timeout):
    kwargs = {}
    if sys.platform == "win32":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        completed = subprocess.run(
            command, capture_output=True, text=True, timeout=timeout, check=False, **kwargs
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return completed.stdout if completed.returncode == 0 else None


def _safe(function, default):
    try:
        return function()
    except Exception:  # noqa: BLE001
        return default


def _short(exc):
    text = str(exc).strip()
    return text.splitlines()[0][:300] if text else type(exc).__name__


def _print_report(info, environment):
    print(f"Dispositivo efectivo : {info.torch_device} — {info.name}")
    print(f"Preferencia          : {info.preference}")
    print(f"Motivo               : {info.reason}")
    if info.memory_mb:
        print(f"Memoria              : {info.memory_mb} MB")
    if info.compute_capability:
        print(f"Capacidad de cómputo : {info.compute_capability}")
    for warning in info.warnings:
        print(f"AVISO: {warning}")
    print(f"Python               : {environment['python']} — {environment['platform']}")
    print(f"PyTorch              : {environment['torch'] or 'no instalado'} ({environment['torch_build']})")
    if environment["cudnn"]:
        print(f"cuDNN                : {environment['cudnn']}")
    if environment["cuda_arch_list"]:
        print(f"Arquitecturas CUDA   : {' '.join(environment['cuda_arch_list'])}")
    if environment["mps_built"]:
        print(f"MPS disponible       : {'sí' if environment['mps_available'] else 'no'}")
    for gpu in environment["nvidia_gpus"]:
        capability = gpu.get("compute_capability") or "?"
        print(f"GPU NVIDIA           : {gpu['name']} ({gpu.get('memory_mb') or '?'} MB, capacidad {capability})")
    if environment["nvidia_driver"]:
        cuda = environment["nvidia_driver_cuda"] or "?"
        print(f"Driver NVIDIA        : {environment['nvidia_driver']} (CUDA máxima {cuda})")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m transcribe.device",
        description="Comprueba qué dispositivo (CUDA, MPS o CPU) usará Transcriptor IA.",
    )
    parser.add_argument("--device", default=os.getenv("WHISPER_DEVICE", "auto"),
                        help="preferencia: auto, cpu o gpu (también cuda, cuda:N o mps)")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--json", action="store_true", help="muestra el informe en JSON")
    mode.add_argument("--check", action="store_true",
                      help="salida breve para los instaladores; termina con código 3 si se acaba en CPU")
    mode.add_argument("--smoke", action="store_true",
                      help="prueba de humo: ejecuta trabajo real en el dispositivo y confirma que se usa la GPU")
    args = parser.parse_args(argv)

    info = select_device(args.device)
    gpu_requested = info.preference != "cpu"
    if args.check:
        # Correcto si hay acelerador, si se eligió CPU o si en auto no hay ninguna GPU que desaprovechar.
        if info.is_accelerated or not gpu_requested or (info.preference == "auto" and not info.warnings):
            print(f"DEVICE_OK:{info.torch_device}:{info.name}")
            return 0
        print(f"DEVICE_FAIL:{info.reason}")
        for warning in info.warnings:
            print(f"AVISO:{warning}")
        return 3
    if args.json:
        print(json.dumps({"device": info.to_dict(), "environment": describe_environment()}, ensure_ascii=False, indent=2))
        return 0
    _print_report(info, describe_environment())
    if not args.smoke:
        return 0

    print("\nPrueba de humo en curso...")
    try:
        report = run_smoke_test(info)
    except Exception as exc:  # noqa: BLE001
        print(f"La prueba de humo ha fallado: {_short(exc)}")
        return 2
    print(f"Multiplicación {report['matmul_size']}x{report['matmul_size']} en {report['device']}: {report['matmul_ms']} ms")
    if "cpu_matmul_ms" in report:
        print(f"La misma operación en CPU          : {report['cpu_matmul_ms']} ms (x{report['speedup']} más rápido)")
    if "gpu_memory_mb" in report:
        print(f"Memoria usada en la GPU            : {report['gpu_memory_mb']} MB")
    print(f"Whisper (modelo diminuto de prueba): {report['whisper']}")
    if report["whisper"] not in ("ok", "no instalado"):
        return 2
    if info.is_accelerated:
        print(f"Resultado: la GPU se usa ({report['device']}).")
        return 0
    if not gpu_requested:
        print("Resultado: CPU elegida en la configuración.")
        return 0
    print("Resultado: la aplicación usará la CPU; revisa los avisos anteriores para activar la GPU.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
