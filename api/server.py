"""/api — the business logic. The ONLY place real code lives.

Orchestration ported from the original TS (src/analyzer.ts):
  1. validate input (>=2 distinct speakers)
  2. call the LLM provider (mock | openai)
  3. validate output against the schema
  4. evidence check: every evidenceQuote must appear verbatim in the transcript
"""
from __future__ import annotations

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

    transcript_text = "\n".join(seg.text for seg in data.transcript)
    invalid = [q for q in _collect_evidence_quotes(output) if q not in transcript_text]
    if invalid:
        preview = " | ".join(invalid[:3])
        output.qualityNotes = [
            *output.qualityNotes,
            f"Some evidence quotes were not found verbatim in the transcript: {preview}",
        ]
    return output


def analyze_dict(payload: dict) -> dict:
    """Dict-in / dict-out entry for the REST surface and other callers."""
    return analyze(AnalyzeInput.model_validate(payload)).model_dump()


def _collect_evidence_quotes(output: PerspectiveBridgeResult) -> list[str]:
    quotes: list[str] = []
    for sa in output.speakerAnalyses:
        quotes.extend(sa.evidenceQuotes)
    for m in output.misalignments:
        quotes.extend(m.evidenceQuotes)
    return [q for q in quotes if q]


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
