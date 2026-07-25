"""Transcript ingestion — turn a file path or a raw text blob into segments.

Why this exists: passing a whole meeting transcript INLINE as a tool argument
forces the calling model to reproduce every character into the tool-call JSON.
Large transcripts get truncated (and Chinese doubles in size under JSON's default
\\uXXXX escaping). Instead the caller passes a tiny `transcriptPath` and the
server reads + parses the file itself (local stdio only — the server must be able
to see the path), or a `transcriptText` blob parsed the same way.

Supported layout (the common diarized export):

    Speaker A
    utterance line(s)...

    Speaker B
    utterance...

i.e. a short speaker line, the utterance on the following line(s), turns separated
by blank lines. An inline `Speaker: text` / `Speaker：text` line is also accepted.
An optional header ending in a `Transcript:` line is skipped.
"""
from __future__ import annotations

import re
from pathlib import Path

from api.schema import TranscriptSegment

# A speaker line is short and has no sentence-ending punctuation — used to tell a
# "Speaker\nutterance" turn apart from a single-line "Speaker: utterance" turn.
_INLINE_SPEAKER = re.compile(r"^\s*([^:：]{1,30})[:：]\s*(.+)$", re.DOTALL)


def resolve_segments(
    transcript: list[TranscriptSegment] | None,
    transcript_text: str | None,
    transcript_path: str | None,
) -> list[TranscriptSegment]:
    """Pick whichever transcript input was supplied and normalize to segments."""
    if transcript:
        return list(transcript)
    if transcript_text:
        return parse_transcript_text(transcript_text)
    if transcript_path:
        return load_transcript(transcript_path)
    raise ValueError("Provide one of: transcript, transcriptText, transcriptPath.")


def load_transcript(path: str) -> list[TranscriptSegment]:
    file = Path(path).expanduser()
    if not file.is_file():
        raise FileNotFoundError(f"Transcript file not found: {path}")
    return parse_transcript_text(file.read_text(encoding="utf-8"))


def parse_transcript_text(text: str) -> list[TranscriptSegment]:
    body = _strip_header(text)
    segments: list[TranscriptSegment] = []
    for block in re.split(r"\n\s*\n", body):
        lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
        if not lines:
            continue
        if len(lines) >= 2:
            speaker, content = lines[0], " ".join(lines[1:])
        else:
            match = _INLINE_SPEAKER.match(lines[0])
            if not match:
                continue  # unparseable single line — skip rather than mislabel
            speaker, content = match.group(1).strip(), match.group(2).strip()
        if speaker and content:
            segments.append(TranscriptSegment(speaker=speaker, text=content))
    return segments


def _strip_header(text: str) -> str:
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if line.strip().rstrip(":：").lower() == "transcript":
            return "\n".join(lines[i + 1 :])
    return text
