"""/api — the business logic. The ONLY place real code lives.

Orchestration ported from the original TS (src/analyzer.ts):
  1. validate input (>=2 distinct speakers)
  2. call the LLM provider (mock | openai)
  3. validate output against the schema
  4. evidence check: every evidenceQuote must trace back to the transcript
"""
from __future__ import annotations

import unicodedata
from typing import Optional

from api.providers import PerspectiveBridgeProvider, create_provider_from_environment
from api.schema import (
    AnalyzeInput,
    PerspectiveBridgeResult,
    SpeakerProfile,
    TranscriptSegment,
)


def analyze(
    data: AnalyzeInput,
    provider: Optional[PerspectiveBridgeProvider] = None,
) -> PerspectiveBridgeResult:
    """Run one full perspective-bridge analysis over a speaker-labeled transcript."""
    speakers = {seg.speaker.strip() for seg in data.transcript if seg.speaker.strip()}
    if len(speakers) < 2:
        raise ValueError("Transcript must include at least two speakers.")

    provider = provider or create_provider_from_environment()
    raw_output = provider.analyze(data)
    output = PerspectiveBridgeResult.model_validate(raw_output)

    # clamp confidences into [0, 1] (constraints can't live on the model — see schema.py)
    output.confidence = _clamp01(output.confidence)
    for sa in output.speakerAnalyses:
        sa.inferenceConfidence = _clamp01(sa.inferenceConfidence)

    dropped = _drop_unsourced_quotes(output, data)
    if dropped:
        preview = " | ".join(dropped[:3])
        more = f"（另有 {len(dropped) - 3} 条）" if len(dropped) > 3 else ""
        output.qualityNotes = [
            *output.qualityNotes,
            f"已移除 {len(dropped)} 条无法在原文中定位的引用（模型改写了原话）：{preview}{more}",
        ]
    return output


def analyze_dict(payload: dict) -> dict:
    """Dict-in / dict-out entry for the REST surface and other callers."""
    return analyze(AnalyzeInput.model_validate(payload)).model_dump()


def _drop_unsourced_quotes(
    output: PerspectiveBridgeResult, data: AnalyzeInput
) -> list[str]:
    """Remove every evidenceQuote that can't be traced back to the transcript.

    Comparison is normalized (punctuation + whitespace + case folded away) because
    models reliably re-punctuate speech: "对吧？" vs "对吧". A strict `in` check
    flagged most real quotes as fake, which trained readers to ignore the warning.
    What survives normalization but still doesn't match IS a rewrite, and gets
    dropped rather than shown — an unverifiable quote is worse than no quote.
    """
    haystack = _normalize("\n".join(seg.text for seg in data.transcript))
    dropped: list[str] = []

    def keep(quotes: list[str]) -> list[str]:
        kept = []
        for q in quotes:
            if not q:
                continue
            if _normalize(q) in haystack:
                kept.append(q)
            else:
                dropped.append(q)
        return kept

    for sa in output.speakerAnalyses:
        sa.evidenceQuotes = keep(sa.evidenceQuotes)
    for m in output.misalignments:
        m.evidenceQuotes = keep(m.evidenceQuotes)
    return dropped


def _normalize(text: str) -> str:
    """Fold away everything a model can change without changing the quote."""
    return "".join(
        ch.lower()
        for ch in text
        if not ch.isspace() and not unicodedata.category(ch).startswith("P")
    )


def _clamp01(value: float) -> float:
    return max(0.0, min(1.0, value))


__all__ = [
    "analyze",
    "analyze_dict",
    "AnalyzeInput",
    "PerspectiveBridgeResult",
    "TranscriptSegment",
    "SpeakerProfile",
]
