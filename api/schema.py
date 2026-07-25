"""Pydantic schemas — ported from the original TS Zod schemas (src/schema.ts).

Field names stay camelCase on purpose: they match the design doc (§6.1) and the
original TS contract, so the MCP tool schema and the Service Doc line up 1:1.

No numeric (ge/le) constraints live on the OUTPUT model: OpenAI structured
outputs reject JSON-schema `minimum`/`maximum`, so confidence ranges are checked
in api/server.py instead.
"""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel


# --- input ---------------------------------------------------------------
class TranscriptSegment(BaseModel):
    speaker: str
    text: str
    startMs: Optional[int] = None
    endMs: Optional[int] = None


class SpeakerProfile(BaseModel):
    speaker: str
    role: Optional[str] = None
    knownStyle: Optional[str] = None


class AnalyzeInput(BaseModel):
    transcript: list[TranscriptSegment]
    meetingContext: Optional[str] = None
    speakerProfiles: Optional[list[SpeakerProfile]] = None
    outputLanguage: str = "zh-CN"
    detailLevel: Literal["brief", "detailed"] = "detailed"


# --- output --------------------------------------------------------------
ResolutionReadiness = Literal["ready_to_reframe", "needs_clarification", "unsafe_to_continue"]
MisalignmentType = Literal[
    "level_mismatch",
    "unstated_need",
    "definition_mismatch",
    "priority_conflict",
    "emotional_misalignment",
    "evidence_gap",
]


class Summary(BaseModel):
    topic: str
    mainConflict: str
    resolutionReadiness: ResolutionReadiness


class SpeakerAnalysis(BaseModel):
    speaker: str
    surfacePosition: str
    underlyingNeeds: list[str]
    emotions: list[str]
    communicationStyle: str
    evidenceQuotes: list[str]
    inferenceConfidence: float


class Misalignment(BaseModel):
    type: MisalignmentType
    description: str
    speakers: list[str]
    evidenceQuotes: list[str]


class Bridge(BaseModel):
    fromSpeaker: str
    toSpeaker: str
    intentToPreserve: str
    translatedScript: str
    tone: str
    doNotSay: list[str]


class SharedReality(BaseModel):
    commonGround: list[str]
    possibleReframe: str


class ClarifyingQuestion(BaseModel):
    targetSpeaker: str
    question: str


class PerspectiveBridgeResult(BaseModel):
    summary: Summary
    speakerAnalyses: list[SpeakerAnalysis]
    misalignments: list[Misalignment]
    bridges: list[Bridge]
    sharedReality: SharedReality
    clarifyingQuestions: list[ClarifyingQuestion]
    safetyNotes: list[str]
    qualityNotes: list[str]
    confidence: float
