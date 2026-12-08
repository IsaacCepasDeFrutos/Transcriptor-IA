"""Standard-library transcription and timestamp quality metrics."""

from __future__ import annotations

import math
import statistics
import unicodedata
from typing import Any, Dict, Optional, Sequence


def normalize_text(text: str) -> str:
    chars = [
        " " if unicodedata.category(char).startswith("P") else char
        for char in text.casefold()
        if char not in ("'", "’", "‘")
    ]
    return " ".join("".join(chars).split())


def edit_distance(reference: Sequence[Any], hypothesis: Sequence[Any]) -> int:
    if len(reference) < len(hypothesis):
        reference, hypothesis = hypothesis, reference
    previous = list(range(len(hypothesis) + 1))
    for row, ref_item in enumerate(reference, 1):
        current = [row]
        for column, hyp_item in enumerate(hypothesis, 1):
            current.append(
                min(
                    current[-1] + 1,
                    previous[column] + 1,
                    previous[column - 1] + (ref_item != hyp_item),
                )
            )
        previous = current
    return previous[-1]


def error_rate(reference: str, hypothesis: str, *, characters: bool = False) -> float:
    normalized_reference, normalized_hypothesis = map(
        normalize_text, (reference, hypothesis)
    )
    ref_units = list(normalized_reference) if characters else normalized_reference.split()
    hyp_units = list(normalized_hypothesis) if characters else normalized_hypothesis.split()
    if not ref_units:
        return 0.0 if not hyp_units else float("inf")
    return edit_distance(ref_units, hyp_units) / len(ref_units)


def transcription_metrics(
    reference: str,
    hypothesis: str,
    expected_language: str,
    detected_language: Optional[str],
    evaluate_language_detection: bool = True,
) -> Dict[str, Any]:
    expected = expected_language.casefold().split("-", 1)[0]
    detected = (detected_language or "").casefold().split("-", 1)[0]
    ref_text, hyp_text = map(normalize_text, (reference, hypothesis))
    ref_words, hyp_words = ref_text.split(), hyp_text.split()
    ref_chars, hyp_chars = list(ref_text), list(hyp_text)
    word_errors = edit_distance(ref_words, hyp_words)
    char_errors = edit_distance(ref_chars, hyp_chars)
    return {
        "wer": word_errors / len(ref_words) if ref_words else None,
        "cer": char_errors / len(ref_chars) if ref_chars else None,
        "word_errors": word_errors,
        "reference_word_count": len(ref_words),
        "character_errors": char_errors,
        "reference_character_count": len(ref_chars),
        "expected_language": expected_language,
        "detected_language": detected_language,
        "language_detection_evaluated": evaluate_language_detection,
        "language_correct": (
            bool(detected) and detected == expected if evaluate_language_detection else None
        ),
    }


def timestamp_metrics(
    reference_segments: Sequence[Dict[str, Any]],
    hypothesis_segments: Sequence[Dict[str, Any]],
    duration_seconds: float,
) -> Dict[str, Any]:
    violations = []
    previous_start = previous_end = -1.0
    for index, segment in enumerate(hypothesis_segments):
        try:
            start, end = float(segment["start"]), float(segment["end"])
        except (KeyError, TypeError, ValueError):
            violations.append({"index": index, "reason": "missing_or_non_numeric_boundary"})
            continue
        if not math.isfinite(start) or not math.isfinite(end):
            violations.append({"index": index, "reason": "non_finite_boundary"})
            continue
        if start < 0 or end < start or end > duration_seconds + 0.05:
            violations.append({"index": index, "reason": "boundary_out_of_range"})
        if start < previous_start or end < previous_end:
            violations.append({"index": index, "reason": "non_monotonic"})
        previous_start, previous_end = start, end

    paired_count = min(len(reference_segments), len(hypothesis_segments))
    boundary_errors = []
    for index in range(paired_count):
        try:
            hyp = [float(hypothesis_segments[index][key]) for key in ("start", "end")]
            ref = [float(reference_segments[index][key]) for key in ("start", "end")]
        except (KeyError, TypeError, ValueError):
            continue
        if all(math.isfinite(value) for value in hyp + ref):
            boundary_errors.extend(abs(hyp_value - ref_value) for hyp_value, ref_value in zip(hyp, ref))

    return {
        "timestamp_valid": not violations
        and (not reference_segments or bool(hypothesis_segments)),
        "timestamp_violations": violations,
        "reference_segment_count": len(reference_segments),
        "hypothesis_segment_count": len(hypothesis_segments),
        "unpaired_reference_segments": max(0, len(reference_segments) - paired_count),
        "unpaired_hypothesis_segments": max(0, len(hypothesis_segments) - paired_count),
        "index_paired_boundary_diagnostic_mae_seconds": (
            statistics.mean(boundary_errors) if boundary_errors else None
        ),
        "index_paired_boundary_error_count": len(boundary_errors),
        "timestamp_pairing_policy": (
            "index-paired diagnostic only; not a validated alignment; do not use as a backend acceptance decision"
        ),
    }
