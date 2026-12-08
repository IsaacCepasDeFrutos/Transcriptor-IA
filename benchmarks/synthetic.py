"""Build a disclosed, deterministic eSpeak smoke corpus without network access."""

from __future__ import annotations

import hashlib
import json
import random
import shutil
import subprocess
import struct
import wave
from pathlib import Path
from typing import Any, Dict, List, Tuple


SAMPLE_RATE = 22050
TARGET_SECONDS = {"short": 20, "medium": 120}
TEXT = {
    "en": [
        "This is a locally authored sentence for a repeatable transcription smoke test.",
        "The benchmark records words, timing, language detection, and processing duration.",
        "Synthetic speech is useful for checking the pipeline but not natural speech quality.",
        "A quiet interval and a short noise sample are included between spoken phrases.",
        "The reference text is exactly the text submitted to the speech synthesizer.",
        "Please compare this controlled example with licensed human reviewed recordings.",
    ],
    "es": [
        "Esta es una frase escrita localmente para una prueba de transcripción reproducible.",
        "La prueba registra palabras, tiempos, idioma detectado y duración del proceso.",
        "El habla sintética sirve para comprobar el flujo, no la calidad del habla natural.",
        "Entre las frases se incluye un intervalo silencioso y una muestra breve de ruido.",
        "El texto de referencia coincide con el texto enviado al sintetizador de voz.",
        "Compare este ejemplo controlado con grabaciones revisadas y con licencia.",
    ],
}


def _render(executable: str, voice: str, pitch: int, text: str, path: Path) -> bytes:
    command = [
        executable,
        "-w",
        str(path),
        "-v",
        voice,
        "-p",
        str(pitch),
        "-s",
        "150",
    ]
    completed = subprocess.run(
        command,
        input=text + "\n",
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=False,
    )
    if completed.returncode:
        raise RuntimeError(
            "eSpeak NG failed for voice {}: {}".format(voice, completed.stderr.strip())
        )
    try:
        with wave.open(str(path), "rb") as rendered:
            if (
                rendered.getnchannels() != 1
                or rendered.getsampwidth() != 2
                or rendered.getframerate() != SAMPLE_RATE
                or rendered.getcomptype() != "NONE"
            ):
                raise RuntimeError("eSpeak NG returned an unexpected WAV format.")
            return rendered.readframes(rendered.getnframes())
    except (OSError, wave.Error) as exc:
        raise RuntimeError("Cannot read eSpeak NG output WAV: {}".format(exc)) from exc


def _silence(duration: float) -> bytes:
    return b"\x00\x00" * int(SAMPLE_RATE * duration)


def _noise(duration: float, seed: int) -> bytes:
    generator = random.Random(seed)
    sample_count = int(SAMPLE_RATE * duration)
    samples = bytearray(sample_count * 2)
    for index in range(sample_count):
        struct.pack_into("<h", samples, index * 2, generator.randint(-900, 900))
    return bytes(samples)


def _write_wav(path: Path, samples: bytes) -> None:
    with wave.open(str(path), "wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(SAMPLE_RATE)
        output.writeframes(samples)


def build_synthetic_corpus(output_dir: Path, executable: str = "espeak-ng", seed: int = 1729) -> Dict[str, Any]:
    """Create 20s/120s English and Spanish WAVs plus their exact text references.

    The multi-speaker samples alternate two eSpeak pitch profiles (35 and 65),
    not independent human speakers. Every generated clip includes both a
    deterministic low-level noise interval and silence.
    """
    resolved_executable = shutil.which(executable)
    if not resolved_executable:
        raise RuntimeError(
            "eSpeak NG executable {!r} was not found; install it to build the synthetic corpus.".format(
                executable
            )
        )
    output_dir = output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    work_dir = output_dir / ".synthetic-work"
    if work_dir.exists():
        raise FileExistsError("Refusing to overwrite existing work directory: {}".format(work_dir))
    work_dir.mkdir()
    try:
        try:
            version = subprocess.run(
                [resolved_executable, "--version"],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                check=False,
            ).stdout.strip().splitlines()[0]
        except (OSError, IndexError):
            version = "unknown"
        clips: List[Dict[str, Any]] = []
        for language in ("en", "es"):
            for length_name, duration in TARGET_SECONDS.items():
                clip_id = "{}_{}".format(language, length_name)
                audio_parts: List[bytes] = []
                reference_segments = []
                transcript_parts = []
                sample_offset = 0
                sentence_index = 0
                target_samples = duration * SAMPLE_RATE
                while sample_offset < target_samples - int(3 * SAMPLE_RATE):
                    sentence = TEXT[language][sentence_index % len(TEXT[language])]
                    voice = "en-us" if language == "en" else "es"
                    # Pitch profiles provide an explicit, deterministic synthetic two-voice condition.
                    pitch = 35 if sentence_index % 2 == 0 else 65
                    rendered_path = work_dir / "{}-{}.wav".format(clip_id, sentence_index)
                    speech = _render(resolved_executable, voice, pitch, sentence, rendered_path)
                    speech_samples = len(speech) // 2
                    silence_samples = int(SAMPLE_RATE * 0.35)
                    noise_samples = int(SAMPLE_RATE * 0.25)
                    if sample_offset + speech_samples + silence_samples + noise_samples > target_samples:
                        break
                    start_seconds = sample_offset / SAMPLE_RATE
                    end_seconds = (sample_offset + speech_samples) / SAMPLE_RATE
                    reference_segments.append(
                        {"start": start_seconds, "end": end_seconds, "text": sentence}
                    )
                    transcript_parts.append(sentence)
                    audio_parts.append(speech)
                    sample_offset += speech_samples
                    # Interleave two easily reproducible acoustic conditions.
                    quiet = _silence(0.35)
                    audio_parts.append(quiet)
                    sample_offset += len(quiet) // 2
                    noise = _noise(0.25, seed + sentence_index + (1000 if language == "es" else 0))
                    audio_parts.append(noise)
                    sample_offset += len(noise) // 2
                    sentence_index += 1

                if sample_offset < target_samples:
                    audio_parts.append(_silence((target_samples - sample_offset) / SAMPLE_RATE))
                audio_samples = b"".join(audio_parts)
                if len(audio_samples) // 2 != target_samples:
                    audio_samples = audio_samples[: target_samples * 2]
                audio_name = clip_id + ".wav"
                audio_path = output_dir / audio_name
                _write_wav(audio_path, audio_samples)
                digest = hashlib.sha256(audio_path.read_bytes()).hexdigest()
                clips.append(
                    {
                        "id": clip_id,
                        "audio": audio_name,
                        "sha256": digest,
                        "language": language,
                        "transcript": " ".join(transcript_parts),
                        "segments": reference_segments,
                        "duration_seconds": duration,
                        "conditions": [
                            "deterministic low-level synthetic noise",
                            "silence",
                            "alternating eSpeak pitch profiles (synthetic multi-voice proxy)",
                        ],
                    }
                )
        manifest = {
            "license": (
                "Locally generated synthetic data; no redistribution rights asserted. "
                "Review eSpeak NG and voice-data licensing before redistribution."
            ),
            "source": "Authored reference text synthesized locally with eSpeak NG; not natural speech.",
            "provenance": {
                "generator": "benchmarks.synthetic.build_synthetic_corpus",
                "espeak_ng_version": version,
                "seed": seed,
                "sample_rate_hz": SAMPLE_RATE,
                "purpose": "pipeline smoke baseline only; not human-reviewed natural-speech quality evaluation",
                "speaker_condition": (
                    "Alternating eSpeak pitch settings are a synthetic multi-voice proxy, not distinct human speakers."
                ),
                "voices": {
                    "en": "en-us",
                    "es": "es",
                    "alternating_pitch_settings": [35, 65],
                    "speech_rate_words_per_minute": 150,
                },
                "reference_timing": (
                    "Phrase boundaries are known synthesis-chunk boundaries; eSpeak internal phoneme timing is not annotated."
                ),
            },
            "clips": clips,
        }
        manifest_path = output_dir / "manifest.json"
        manifest_path.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        return {
            "manifest": str(manifest_path),
            "clip_count": len(clips),
            "clip_ids": [clip["id"] for clip in clips],
            "durations_seconds": TARGET_SECONDS,
            "espeak_ng_version": version,
            "synthetic_only": True,
            "reference_timing_is_synthesis_chunk_boundary": True,
        }
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)
