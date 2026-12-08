"""Validation for user-supplied licensed benchmark manifests."""

from __future__ import annotations

import hashlib
import json
import math
import re
from pathlib import Path
from typing import Any, Dict, List, Tuple


CLIP_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")


def validate_manifest(path: Path) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    """Load a user corpus and verify local files, hashes, and references."""
    manifest_path = path.resolve()
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError("Cannot read valid JSON manifest: {}".format(exc)) from exc
    if (
        not isinstance(manifest, dict)
        or not isinstance(manifest.get("license"), str)
        or not manifest["license"].strip()
    ):
        raise ValueError("Manifest must be an object with a non-empty 'license'.")
    clips = manifest.get("clips")
    if not isinstance(clips, list) or not clips:
        raise ValueError("Manifest must contain a non-empty 'clips' array.")

    seen_ids, validated = set(), []
    for index, clip in enumerate(clips):
        if not isinstance(clip, dict):
            raise ValueError("Clip {} must be an object.".format(index))
        clip_id = clip.get("id")
        if not isinstance(clip_id, str) or not CLIP_ID_RE.fullmatch(clip_id):
            raise ValueError("Clip {} has an unsafe or missing id.".format(index))
        if clip_id.casefold() in seen_ids:
            raise ValueError("Duplicate clip id: {}".format(clip_id))
        seen_ids.add(clip_id.casefold())
        audio, checksum = clip.get("audio"), clip.get("sha256")
        if not isinstance(audio, str) or not audio:
            raise ValueError("Clip {} must specify an audio path.".format(clip_id))
        if not isinstance(checksum, str) or not re.fullmatch(r"[a-fA-F0-9]{64}", checksum):
            raise ValueError("Clip {} must specify a SHA-256 checksum.".format(clip_id))
        audio_path = (manifest_path.parent / audio).resolve()
        try:
            audio_path.relative_to(manifest_path.parent)
        except ValueError as exc:
            raise ValueError("Clip {} audio path must remain relative to the manifest.".format(clip_id)) from exc
        if Path(audio).is_absolute():
            raise ValueError("Clip {} audio path must remain relative to the manifest.".format(clip_id))
        if not audio_path.is_file():
            raise ValueError("Audio file is missing for clip {}: {}".format(clip_id, audio_path))
        digest = hashlib.sha256()
        with audio_path.open("rb") as audio_file:
            for block in iter(lambda: audio_file.read(1024 * 1024), b""):
                digest.update(block)
        if digest.hexdigest().casefold() != checksum.casefold():
            raise ValueError("SHA-256 mismatch for clip {}.".format(clip_id))

        language, transcript, segments = (
            clip.get("language"),
            clip.get("transcript"),
            clip.get("segments"),
        )
        if not isinstance(language, str) or not language.strip():
            raise ValueError("Clip {} requires a reference language.".format(clip_id))
        if not isinstance(transcript, str) or not transcript.strip():
            raise ValueError("Clip {} requires a reviewed reference transcript.".format(clip_id))
        if not isinstance(segments, list) or not segments:
            raise ValueError("Clip {} requires timestamp reference segments.".format(clip_id))
        previous_start = previous_end = -1.0
        for segment_index, segment in enumerate(segments):
            if not isinstance(segment, dict) or not isinstance(segment.get("text"), str):
                raise ValueError("Clip {} has an invalid reference segment.".format(clip_id))
            try:
                start, end = float(segment["start"]), float(segment["end"])
            except (KeyError, TypeError, ValueError) as exc:
                raise ValueError("Clip {} has invalid reference timestamps.".format(clip_id)) from exc
            if not math.isfinite(start) or not math.isfinite(end) or start < 0 or end < start:
                raise ValueError("Clip {} has invalid reference timestamps.".format(clip_id))
            if start < previous_start or end < previous_end:
                raise ValueError(
                    "Clip {} reference timestamps are not monotonic at segment {}.".format(
                        clip_id, segment_index
                    )
                )
            previous_start, previous_end = start, end
        normalized_clip = dict(clip)
        normalized_clip["audio_path"] = str(audio_path)
        validated.append(normalized_clip)
    return manifest, validated
