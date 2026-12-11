#!/usr/bin/env python3
"""Build the native one-folder application with its static web UI and FFmpeg."""

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"
WEB_ROOT = ROOT / "ui" / "web_dist" / "browser"
STAGING = ROOT / "packaging" / "staging"


def build():
    if not (WEB_ROOT / "index.html").is_file():
        raise SystemExit(
            "Angular no está compilado. Ejecuta `npm ci && npm run build` en frontend."
        )

    ffmpeg_name = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"
    ffprobe_name = "ffprobe.exe" if os.name == "nt" else "ffprobe"
    ffmpeg_candidate = STAGING / "ffmpeg" / ffmpeg_name
    ffprobe_candidate = STAGING / "ffmpeg" / ffprobe_name
    ffmpeg_source = STAGING / "ffmpeg-7.0.2.tar.xz"
    ffmpeg_license = STAGING / "FFmpeg-LICENSE.txt"
    if not all(path.is_file() for path in (ffmpeg_candidate, ffprobe_candidate, ffmpeg_source, ffmpeg_license)):
        raise SystemExit("Faltan las fuentes o la licencia de FFmpeg. Ejecuta packaging/build_ffmpeg.sh.")
    ffmpeg = ffmpeg_candidate.resolve(strict=True)
    ffprobe = ffprobe_candidate.resolve(strict=True)
    ffmpeg_build = subprocess.run(
        [str(ffmpeg), "-version"], capture_output=True, text=True, check=True
    ).stdout
    if (
        "ffmpeg version 7.0.2" not in ffmpeg_build
        or "--enable-gpl" in ffmpeg_build
        or "--enable-version3" in ffmpeg_build
        or "--enable-nonfree" in ffmpeg_build
    ):
        raise SystemExit("FFmpeg incluido no coincide con la versión o licencia esperadas.")

    separator = ";" if os.name == "nt" else ":"
    args = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onedir",
        "--name",
        "TranscriptorIA",
        "--distpath",
        str(DIST),
        "--workpath",
        str(ROOT / "build" / "pyinstaller"),
        "--specpath",
        str(ROOT / "build" / "pyinstaller"),
        "--add-data",
        f"{WEB_ROOT}{separator}web",
        "--add-data",
        f"{ROOT / 'packaging' / 'THIRD_PARTY_NOTICES.md'}{separator}.",
        "--add-binary",
        f"{ffmpeg}{separator}ffmpeg",
        "--add-binary",
        f"{ffprobe}{separator}ffmpeg",
        "--collect-all",
        "whisper",
        "--collect-all",
        "tiktoken",
        "--collect-all",
        "transformers",
        "--collect-all",
        "tokenizers",
        "--collect-all",
        "safetensors",
        "--hidden-import",
        "numba.core.typing.typeof",
    ]
    if sys.platform in {"win32", "darwin"}:
        args.append("--windowed")
    args.append(str(ROOT / "main.py"))
    subprocess.run(args, cwd=ROOT, check=True)
    if sys.platform == "darwin":
        app_resources = DIST / "TranscriptorIA.app" / "Contents" / "Resources"
        app_executable = DIST / "TranscriptorIA.app" / "Contents" / "MacOS" / "TranscriptorIA"
        if not app_executable.is_file():
            raise SystemExit(f"PyInstaller no generó la aplicación macOS: {app_executable}")
        app_resources.mkdir(parents=True, exist_ok=True)
        for resource in (
            ROOT / "packaging" / "THIRD_PARTY_NOTICES.md",
            ffmpeg_source,
            ffmpeg_license,
        ):
            shutil.copy2(resource, app_resources / resource.name)
    else:
        app_dir = DIST / "TranscriptorIA"
        if not app_dir.is_dir():
            raise SystemExit(f"PyInstaller no generó el directorio esperado: {app_dir}")
        for resource in (
            ROOT / "packaging" / "THIRD_PARTY_NOTICES.md",
            ffmpeg_source,
            ffmpeg_license,
        ):
            shutil.copy2(resource, app_dir / resource.name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    build()


if __name__ == "__main__":
    main()
