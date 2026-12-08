"""Offline benchmark runner for OpenAI Whisper and optional faster-whisper.

Run ``python -m benchmarks.run --help`` for the manifest and CLI contract.
Optional transcription libraries are imported only when a backend is selected.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import multiprocessing
import os
import platform
import queue
import shutil
import statistics
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from benchmarks.corpus import validate_manifest
from benchmarks.metrics import (
    edit_distance,
    error_rate,
    normalize_text,
    timestamp_metrics,
    transcription_metrics,
)

BACKENDS = ("whisper", "faster-whisper")


def hardware_metadata() -> Dict[str, Any]:
    total_memory_bytes = None
    try:
        total_memory_bytes = int(os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE"))
    except (AttributeError, OSError, ValueError):
        pass
    return {
        "platform": platform.platform(),
        "system": platform.system(),
        "machine": platform.machine(),
        "processor": platform.processor() or None,
        "logical_cpu_count": os.cpu_count(),
        "total_memory_bytes": total_memory_bytes,
        "python_version": platform.python_version(),
    }


def system_tool_versions() -> Dict[str, Optional[str]]:
    versions: Dict[str, Optional[str]] = {}
    for tool, args in (("ffmpeg", ["-version"]),):
        executable = shutil.which(tool)
        if not executable:
            versions[tool] = None
            continue
        try:
            completed = subprocess.run(
                [executable] + args,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                timeout=5,
                check=False,
            )
            versions[tool] = completed.stdout.splitlines()[0] if completed.stdout else None
        except (OSError, subprocess.SubprocessError, IndexError):
            versions[tool] = None
    return versions


def peak_memory() -> Dict[str, Any]:
    """Return process peak RSS in bytes where the platform exposes it."""
    try:
        with open("/proc/self/status", encoding="ascii") as status:
            for line in status:
                if line.startswith("VmHWM:"):
                    kibibytes = int(line.split()[1])
                    return {
                        "peak_rss_bytes": kibibytes * 1024,
                        "peak_rss_source": "/proc/self/status VmHWM",
                        "source_unit": "KiB (normalized to bytes)",
                    }
    except (OSError, ValueError, IndexError):
        pass
    try:
        import resource

        value = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        if platform.system() == "Darwin":
            value_bytes = int(value)
            unit = "bytes"
        else:
            value_bytes = int(value * 1024)
            unit = "KiB (normalized to bytes)"
        return {
            "peak_rss_bytes": value_bytes,
            "peak_rss_source": "resource.getrusage(RUSAGE_SELF).ru_maxrss",
            "source_unit": unit,
        }
    except (ImportError, OSError, ValueError, AttributeError):
        return {
            "peak_rss_bytes": None,
            "peak_rss_source": None,
            "source_unit": None,
        }


def _set_thread_count(threads: int) -> None:
    for variable in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
        os.environ[variable] = str(threads)
    if threads < 1:
        raise ValueError("threads must be at least one")


def load_backend(
    backend: str, model_path: str, threads: int, compute_type: str = "float32"
) -> Dict[str, Any]:
    """Load CPU model; all optional imports are intentionally lazy."""
    _set_thread_count(threads)
    if backend == "whisper":
        if compute_type != "float32":
            raise ValueError("OpenAI Whisper benchmark supports CPU float32 only.")
        import whisper
        import torch

        torch.set_num_threads(threads)
        model = whisper.load_model(model_path, device="cpu")
        return {"model": model, "module": whisper, "torch": torch}
    if backend == "faster-whisper":
        from faster_whisper import WhisperModel

        model = WhisperModel(
            model_path,
            device="cpu",
            compute_type=compute_type,
            cpu_threads=threads,
            num_workers=1,
            local_files_only=True,
        )
        from faster_whisper.audio import decode_audio

        return {"model": model, "decode_audio": decode_audio}
    raise ValueError("Unsupported backend: {}".format(backend))


def library_versions(backend: str) -> Dict[str, Optional[str]]:
    versions: Dict[str, Optional[str]] = {}
    if backend == "whisper":
        import importlib.metadata

        for package in ("openai-whisper", "torch"):
            try:
                versions[package] = importlib.metadata.version(package)
            except importlib.metadata.PackageNotFoundError:
                versions[package] = None
    else:
        import importlib.metadata

        try:
            versions["faster-whisper"] = importlib.metadata.version("faster-whisper")
        except importlib.metadata.PackageNotFoundError:
            versions["faster-whisper"] = None
        try:
            versions["ctranslate2"] = importlib.metadata.version("ctranslate2")
        except importlib.metadata.PackageNotFoundError:
            versions["ctranslate2"] = None
    return versions


def decode_audio(backend: str, loaded: Dict[str, Any], audio_path: str) -> Tuple[Any, float]:
    if backend == "whisper":
        audio = loaded["module"].load_audio(audio_path, sr=16000)
    else:
        audio = loaded["decode_audio"](audio_path, sampling_rate=16000)
    return audio, len(audio) / 16000.0


def transcribe(
    backend: str,
    loaded: Dict[str, Any],
    audio: Any,
    decode_parameters: Dict[str, Any],
    language: Optional[str] = None,
) -> Tuple[str, Optional[str], List[Dict[str, Any]]]:
    if backend == "whisper":
        result = loaded["model"].transcribe(
            audio,
            task="transcribe",
            language=language,
            fp16=False,
            **decode_parameters
        )
        segments = [
            {"start": float(segment["start"]), "end": float(segment["end"]), "text": segment["text"]}
            for segment in result["segments"]
        ]
        return str(result["text"]), result.get("language"), segments

    # faster-whisper returns a lazy generator: consume it inside the timed interval.
    generated_segments, info = loaded["model"].transcribe(
        audio,
        task="transcribe",
        language=language,
        vad_filter=False,
        **decode_parameters
    )
    segments = [
        {"start": float(segment.start), "end": float(segment.end), "text": segment.text}
        for segment in generated_segments
    ]
    return "".join(segment["text"] for segment in segments), getattr(info, "language", None), segments


def _write_text(path: str, text: str) -> float:
    started = time.perf_counter()
    with open(path, "w", encoding="utf-8", newline="") as output:
        output.write(text)
    return time.perf_counter() - started


def run_clip(
    backend: str,
    loaded: Dict[str, Any],
    clip: Dict[str, Any],
    repetition: int,
    output_dir: str,
    decode_parameters: Dict[str, Any],
    compute_type: str,
    execution_mode: str,
    language_mode: str,
    queued_at: float,
) -> Dict[str, Any]:
    started = time.perf_counter()
    queue_wait = max(0.0, started - queued_at)
    decode_started = time.perf_counter()
    audio, duration = decode_audio(backend, loaded, clip["audio_path"])
    preparation_seconds = time.perf_counter() - decode_started
    if clip["segments"][-1]["end"] > duration + 0.05:
        raise ValueError(
            "Reference timestamps exceed decoded audio duration for clip {}.".format(clip["id"])
        )
    inference_started = time.perf_counter()
    forced_language = (
        clip["language"].casefold().split("-", 1)[0]
        if language_mode == "explicit"
        else None
    )
    text, detected_language, segments = transcribe(
        backend, loaded, audio, decode_parameters, forced_language
    )
    inference_seconds = time.perf_counter() - inference_started
    artifact = os.path.join(
        output_dir,
        "{}-{}-{}-{}-{}-rep-{}.txt".format(
            clip["id"], backend, compute_type, execution_mode, language_mode, repetition + 1
        ),
    )
    write_seconds = _write_text(artifact, text)
    elapsed = time.perf_counter() - started
    metrics = transcription_metrics(
        clip["transcript"],
        text,
        clip["language"],
        detected_language,
        evaluate_language_detection=language_mode == "auto",
    )
    metrics.update(timestamp_metrics(clip["segments"], segments, duration))
    return {
        "clip_id": clip["id"],
        "repetition": repetition + 1,
        "language_mode": language_mode,
        "reference_duration_seconds": duration,
        "queue_wait_seconds": queue_wait,
        "audio_preparation_decode_seconds": preparation_seconds,
        "inference_seconds": inference_seconds,
        "result_write_seconds": write_seconds,
        "end_to_end_seconds": queue_wait + elapsed,
        "clip_elapsed_seconds": elapsed,
        "real_time_factor": inference_seconds / duration if duration > 0 else None,
        "hypothesis": text,
        "artifact": artifact,
        "quality": metrics,
        "peak_memory": peak_memory(),
    }


def _cold_worker(payload: Dict[str, Any], result_queue: Any) -> None:
    try:
        load_started = time.perf_counter()
        loaded = load_backend(
            payload["backend"],
            payload["model_path"],
            payload["threads"],
            payload["compute_type"],
        )
        load_seconds = time.perf_counter() - load_started
        queued_at = time.perf_counter()
        result = run_clip(
            payload["backend"],
            loaded,
            payload["clip"],
            payload["repetition"],
            payload["output_dir"],
            payload["decode_parameters"],
            payload["compute_type"],
            payload["execution_mode"],
            payload["language_mode"],
            queued_at,
        )
        result["model_load_seconds"] = load_seconds
        result_queue.put({"result": result})
    except BaseException as exc:
        result_queue.put({"error": "{}: {}".format(type(exc).__name__, exc)})


def _run_cold(payload: Dict[str, Any]) -> Dict[str, Any]:
    context = multiprocessing.get_context("spawn")
    result_queue = context.Queue()
    process = context.Process(target=_cold_worker, args=(payload, result_queue))
    process_started = time.perf_counter()
    process.start()
    response = None
    while response is None:
        try:
            response = result_queue.get(timeout=0.1)
        except queue.Empty:
            if not process.is_alive():
                break
    process.join()
    process_seconds = time.perf_counter() - process_started
    if process.exitcode != 0:
        result_queue.close()
        raise RuntimeError("Cold benchmark worker exited with status {}.".format(process.exitcode))
    result_queue.close()
    if response is None:
        raise RuntimeError("Cold benchmark worker returned no result.")
    if "error" in response:
        raise RuntimeError("Cold benchmark worker failed: {}".format(response["error"]))
    result = response["result"]
    result["cold_process_seconds"] = process_seconds
    result["end_to_end_seconds"] = process_seconds
    result["real_time_factor_end_to_end"] = (
        process_seconds / result["reference_duration_seconds"]
        if result["reference_duration_seconds"] > 0
        else None
    )
    return result


def _summary(values: Iterable[Optional[float]]) -> Dict[str, Optional[float]]:
    present = [value for value in values if value is not None and math.isfinite(value)]
    if not present:
        return {"median": None, "mad": None, "min": None, "max": None}
    median = statistics.median(present)
    return {
        "median": median,
        "mad": statistics.median(abs(value - median) for value in present),
        "min": min(present),
        "max": max(present),
    }


def run_benchmark(
    manifest_path: Path,
    backend: str,
    model_path: Path,
    output_dir: Path,
    repetitions: int = 3,
    mode: str = "both",
    threads: int = 1,
    beam_size: int = 5,
    temperature: float = 0.0,
    compute_type: str = "float32",
    language_mode: str = "both",
    clip_ids: Optional[Sequence[str]] = None,
) -> Dict[str, Any]:
    if backend not in BACKENDS:
        raise ValueError("Unsupported backend: {}".format(backend))
    if repetitions < 3:
        raise ValueError("At least three repetitions are required.")
    if compute_type not in ("float32", "int8"):
        raise ValueError("compute_type must be float32 or int8")
    if backend == "whisper" and compute_type != "float32":
        raise ValueError("OpenAI Whisper benchmark supports CPU float32 only.")
    if threads < 1 or beam_size < 1 or not math.isfinite(temperature) or temperature < 0:
        raise ValueError("threads and beam_size must be positive; temperature cannot be negative.")
    if mode not in ("cold", "resident", "both"):
        raise ValueError("mode must be cold, resident, or both")
    if language_mode not in ("auto", "explicit", "both"):
        raise ValueError("language_mode must be auto, explicit, or both")
    if not model_path.exists():
        raise ValueError(
            "Model must be available locally; run the explicit prepare command first: {}".format(
                model_path
            )
        )
    manifest, clips = validate_manifest(manifest_path)
    manifest_clip_count = len(clips)
    if clip_ids:
        requested = set(clip_ids)
        clips = [clip for clip in clips if clip["id"] in requested]
        missing = requested.difference(clip["id"] for clip in clips)
        if missing:
            raise ValueError("Unknown clip ids: {}".format(", ".join(sorted(missing))))
    output_dir.mkdir(parents=True, exist_ok=True)
    decode_parameters = {"beam_size": beam_size, "temperature": temperature}
    selected_modes = ("cold", "resident") if mode == "both" else (mode,)
    selected_language_modes = (
        ("auto", "explicit") if language_mode == "both" else (language_mode,)
    )
    mode_results: Dict[str, Any] = {}
    combinations = (
        (selected_mode, selected_language_mode)
        for selected_mode in selected_modes
        for selected_language_mode in selected_language_modes
    )
    for selected_mode, selected_language_mode in combinations:
        result_key = (
            selected_mode
            if len(selected_language_modes) == 1
            else "{}_{}".format(selected_mode, selected_language_mode)
        )
        mode_entry: Dict[str, Any] = {
            "mode": selected_mode,
            "language_mode": selected_language_mode,
            "language_forced": selected_language_mode == "explicit",
            "model_load_seconds": None,
            "model_load_timing_policy": (
                "Includes backend imports, thread initialization, model construction and weight loading; "
                "not a pure weight-load measurement."
            ),
            "queue_wait_timing_policy": (
                "Time from immediately before run_clip to its start, after model loading; "
                "not a backlog or process-start measurement."
            ),
            "peak_memory": None,
            "process_policy": (
                "spawn a fresh process and load model for every clip repetition"
                if selected_mode == "cold"
                else "load once, then keep the model resident across all clip repetitions"
            ),
            "clips": [],
        }
        queue_started = time.perf_counter()
        loaded = None
        if selected_mode == "resident":
            load_started = time.perf_counter()
            loaded = load_backend(
                backend, str(model_path.resolve()), threads, compute_type
            )
            mode_entry["model_load_seconds"] = time.perf_counter() - load_started
            mode_entry["peak_memory"] = peak_memory()
        for clip in clips:
            repetitions_for_clip = []
            for repetition in range(repetitions):
                if selected_mode == "cold":
                    payload = {
                        "backend": backend,
                        "model_path": str(model_path.resolve()),
                        "threads": threads,
                        "compute_type": compute_type,
                        "execution_mode": selected_mode,
                        "language_mode": selected_language_mode,
                        "clip": clip,
                        "repetition": repetition,
                        "output_dir": str(output_dir.resolve()),
                        "decode_parameters": decode_parameters,
                    }
                    result = _run_cold(payload)
                else:
                    queued_at = time.perf_counter()
                    result = run_clip(
                        backend,
                        loaded,
                        clip,
                        repetition,
                        str(output_dir.resolve()),
                        decode_parameters,
                        compute_type,
                        selected_mode,
                        selected_language_mode,
                        queued_at,
                    )
                    result["model_load_seconds"] = None
                repetitions_for_clip.append(result)
            timing_fields = (
                "queue_wait_seconds",
                "audio_preparation_decode_seconds",
                "inference_seconds",
                "result_write_seconds",
                "end_to_end_seconds",
                "real_time_factor",
            )
            if selected_mode == "cold":
                timing_fields = ("model_load_seconds",) + timing_fields
            evaluated_language_results = [
                row["quality"]["language_correct"]
                for row in repetitions_for_clip
                if row["quality"]["language_correct"] is not None
            ]
            clip_summary = {
                "clip_id": clip["id"],
                "repetitions": repetitions_for_clip,
                "timings": {
                    field: _summary(row.get(field) for row in repetitions_for_clip)
                    for field in timing_fields
                },
                "quality": {
                    "wer": _summary(row["quality"]["wer"] for row in repetitions_for_clip),
                    "cer": _summary(row["quality"]["cer"] for row in repetitions_for_clip),
                    "language_correct_rate": (
                        statistics.mean(evaluated_language_results)
                        if evaluated_language_results
                        else None
                    ),
                    "timestamp_valid_rate": statistics.mean(
                        row["quality"]["timestamp_valid"] for row in repetitions_for_clip
                    ),
                    "index_paired_boundary_diagnostic_mae_seconds": _summary(
                        row["quality"]["index_paired_boundary_diagnostic_mae_seconds"]
                        for row in repetitions_for_clip
                    ),
                    "mean_unpaired_reference_segments": statistics.mean(
                        row["quality"]["unpaired_reference_segments"]
                        for row in repetitions_for_clip
                    ),
                    "mean_unpaired_hypothesis_segments": statistics.mean(
                        row["quality"]["unpaired_hypothesis_segments"]
                        for row in repetitions_for_clip
                    ),
                },
            }
            mode_entry["clips"].append(clip_summary)
        mode_entry["queue_total_seconds"] = time.perf_counter() - queue_started
        mode_entry["queue_job_count"] = len(clips) * repetitions
        repetitions_quality = []
        for repetition in range(repetitions):
            rows = [
                clip_summary["repetitions"][repetition]["quality"]
                for clip_summary in mode_entry["clips"]
            ]
            reference_words = sum(row["reference_word_count"] for row in rows)
            reference_characters = sum(row["reference_character_count"] for row in rows)
            repetitions_quality.append(
                {
                    "repetition": repetition + 1,
                    "word_errors": sum(row["word_errors"] for row in rows),
                    "reference_word_count": reference_words,
                    "wer": (
                        sum(row["word_errors"] for row in rows) / reference_words
                        if reference_words
                        else None
                    ),
                    "character_errors": sum(row["character_errors"] for row in rows),
                    "reference_character_count": reference_characters,
                    "cer": (
                        sum(row["character_errors"] for row in rows) / reference_characters
                        if reference_characters
                        else None
                    ),
                }
            )
        mode_entry["corpus_quality"] = {
            "aggregation": "sum edit counts and reference units across clips for each repetition",
            "per_repetition": repetitions_quality,
            "wer": _summary(row["wer"] for row in repetitions_quality),
            "cer": _summary(row["cer"] for row in repetitions_quality),
        }
        mode_results[result_key] = mode_entry

    return {
        "schema_version": 1,
        "benchmark": "offline-local-speech-transcription",
        "created_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "backend": backend,
        "model_path": str(model_path.resolve()),
        "model_parameters": {
            "device": "cpu",
            "compute_type": compute_type,
            "threads": threads,
            "beam_size": beam_size,
            "temperature": temperature,
            "task": "transcribe",
            "vad_filter": False,
            "batched_inference": False,
        },
        "language_modes": selected_language_modes,
        "library_versions": library_versions(backend),
        "system_tool_versions": system_tool_versions(),
        "hardware": hardware_metadata(),
        "dataset": {
            "manifest": str(manifest_path.resolve()),
            "manifest_sha256": hashlib.sha256(manifest_path.read_bytes()).hexdigest(),
            "license": manifest["license"],
            "source": manifest.get("source"),
            "clip_count": len(clips),
            "manifest_clip_count": manifest_clip_count,
            "clip_ids": [clip["id"] for clip in clips],
            "sha256_verified": True,
            "references_required": ["reviewed transcript", "language", "timestamp segments"],
            "timestamp_comparison_policy": (
                "Segment boundaries are paired by index only as a diagnostic; segment granularity can differ. "
                "This MAE is not validated alignment and never determines backend acceptance."
            ),
            "provenance": manifest.get("provenance"),
        },
        "repetitions_per_clip": repetitions,
        "modes": mode_results,
    }


def prepare_model(
    backend: str, model_name: str, download_dir: Path, compute_type: str = "float32"
) -> Dict[str, Any]:
    """Explicit network-enabled preparation; never called by the run command."""
    if backend not in BACKENDS:
        raise ValueError("Unsupported backend: {}".format(backend))
    if compute_type not in ("float32", "int8"):
        raise ValueError("compute_type must be float32 or int8")
    if backend == "whisper" and compute_type != "float32":
        raise ValueError("OpenAI Whisper benchmark supports CPU float32 only.")
    download_dir.mkdir(parents=True, exist_ok=True)
    if backend == "whisper":
        import whisper
        import torch

        torch.set_num_threads(1)
        if model_name not in whisper._MODELS:
            raise ValueError("Unknown OpenAI Whisper model ID: {}".format(model_name))
        download_started = time.perf_counter()
        local_path = Path(
            whisper._download(whisper._MODELS[model_name], str(download_dir), in_memory=False)
        )
        download_seconds = time.perf_counter() - download_started
        load_started = time.perf_counter()
        whisper.load_model(str(local_path), device="cpu")
        model_load_seconds = time.perf_counter() - load_started
    else:
        from faster_whisper import WhisperModel
        from faster_whisper.utils import download_model

        download_started = time.perf_counter()
        local_path = Path(download_model(model_name, output_dir=str(download_dir)))
        download_seconds = time.perf_counter() - download_started
        load_started = time.perf_counter()
        WhisperModel(
            str(local_path),
            device="cpu",
            compute_type=compute_type,
            cpu_threads=1,
            num_workers=1,
            local_files_only=True,
        )
        model_load_seconds = time.perf_counter() - load_started
    return {
        "backend": backend,
        "model_name": model_name,
        "compute_type": compute_type,
        "local_model_path": str(local_path.resolve()),
        "download_directory": str(download_dir.resolve()),
        "download_seconds": download_seconds,
        "model_load_seconds": model_load_seconds,
        "prepare_total_seconds": download_seconds + model_load_seconds,
        "network_used_only_by_this_explicit_prepare_command": True,
    }


def _write_report(path: Path, report: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def make_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Reproducible offline CPU transcription benchmark. Run with a local model path; "
            "the separate prepare command is the only command that may download models."
        ),
        epilog=(
            "Manifest JSON schema: {license, source?, clips:[{id,audio,sha256,language,"
            "transcript,segments:[{start,end,text}]}]}. Audio paths are relative to the manifest. "
            "Use licensed audio, reviewed human references, and checked SHA-256 hashes. "
            "Do not invent natural-speech references. Compare --language-mode auto with explicit: "
            "auto reports language-detection correctness; forced-language runs deliberately do not."
        ),
    )
    commands = parser.add_subparsers(dest="command", required=True)
    prepare = commands.add_parser("prepare", help="explicitly download/cache model weights")
    prepare.add_argument("--backend", choices=BACKENDS, required=True)
    prepare.add_argument("--model", required=True, help="upstream model ID, e.g. base or Systran/faster-whisper-base")
    prepare.add_argument("--download-dir", type=Path, required=True)
    prepare.add_argument("--compute-type", choices=("float32", "int8"), default="float32")
    prepare.add_argument("--report", type=Path, help="optional JSON file to write the local model path")

    synthetic = commands.add_parser(
        "build-synthetic",
        help="create a disclosed 20s/120s English and Spanish eSpeak smoke corpus",
    )
    synthetic.add_argument("--output", type=Path, required=True)
    synthetic.add_argument("--espeak-ng", default="espeak-ng", help="eSpeak NG executable")
    synthetic.add_argument("--seed", type=int, default=1729)

    run = commands.add_parser("run", help="run benchmarks offline using local model weights only")
    run.add_argument("--manifest", type=Path, required=True)
    run.add_argument("--backend", choices=BACKENDS, required=True)
    run.add_argument("--model", type=Path, required=True, help="existing local weights file or model directory")
    run.add_argument("--output", type=Path, required=True, help="directory for per-repetition transcript artifacts")
    run.add_argument("--report", type=Path, required=True, help="JSON results path")
    run.add_argument("--repetitions", type=int, default=3)
    run.add_argument("--clip-ids", nargs="+", help="optional subset of manifest clip ids")
    run.add_argument("--mode", choices=("cold", "resident", "both"), default="both")
    run.add_argument(
        "--language-mode",
        choices=("auto", "explicit", "both"),
        default="both",
        help="compare autodetection with the manifest language forced at decode time",
    )
    run.add_argument("--threads", type=int, default=1)
    run.add_argument("--compute-type", choices=("float32", "int8"), default="float32")
    run.add_argument("--beam-size", type=int, default=5)
    run.add_argument("--temperature", type=float, default=0.0)
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = make_parser().parse_args(argv)
    try:
        if args.command == "prepare":
            preparation = prepare_model(
                args.backend, args.model, args.download_dir, args.compute_type
            )
            if args.report:
                _write_report(args.report, preparation)
            print(json.dumps(preparation, ensure_ascii=False, indent=2))
            return 0
        if args.command == "build-synthetic":
            from benchmarks.synthetic import build_synthetic_corpus

            corpus = build_synthetic_corpus(args.output, args.espeak_ng, args.seed)
            print(json.dumps(corpus, ensure_ascii=False, indent=2))
            return 0
        report = run_benchmark(
            args.manifest,
            args.backend,
            args.model,
            args.output,
            repetitions=args.repetitions,
            mode=args.mode,
            threads=args.threads,
            beam_size=args.beam_size,
            temperature=args.temperature,
            compute_type=args.compute_type,
            language_mode=args.language_mode,
            clip_ids=args.clip_ids,
        )
        _write_report(args.report, report)
        print("Wrote benchmark report: {}".format(args.report))
        return 0
    except (OSError, ValueError, RuntimeError, ImportError) as exc:
        print("Benchmark failed: {}".format(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
