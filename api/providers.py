"""LLM providers — ported/extended from the original TS (src/providers.ts).

`mock`     → deterministic, offline, no secrets. The default when no key is set,
             so `poetry run pytest` and a bare deployment are green with zero
             config (matches the agent-template "no embedded secrets" philosophy).
`deepseek` → real semantic analysis via DeepSeek (OpenAI-compatible endpoint).
             DeepSeek only supports basic JSON mode (response_format=json_object),
             NOT strict json_schema — so we embed the schema in the prompt and
             validate with Pydantic in api/server.py.
`openai`   → real semantic analysis via OpenAI structured outputs (.parse()).

Provider selection is resolved live from the environment (see config.py).
"""
from __future__ import annotations

import json
import os
from typing import Protocol

import config
from api.prompt import SYSTEM_PROMPT, build_user_prompt
from api.schema import AnalyzeInput, PerspectiveBridgeResult


class PerspectiveBridgeProvider(Protocol):
    def analyze(self, data: AnalyzeInput) -> dict: ...


# --- mock ----------------------------------------------------------------
class MockProvider:
    def analyze(self, data: AnalyzeInput) -> dict:
        return _build_mock_output(data)


# --- deepseek (OpenAI-compatible endpoint, JSON mode) --------------------
# The JSON answer and the model's private reasoning share ONE token budget, and
# the reasoning part swings run to run (measured 23-8028 tokens on identical
# input). A budget that only just fits therefore fails at random rather than
# consistently. Two defenses, both here:
#   1. a budget with real headroom            (config.DEEPSEEK_MAX_TOKENS)
#   2. retry once, asking for a tighter answer (config.LLM_MAX_ATTEMPTS)
_COMPACT_HINT = (
    "\n\n重要：上一次回答因为太长被截断了。这次请给出更紧凑的 JSON："
    "misalignments 最多 3 条，bridges 最多 2 条，每条 evidenceQuotes 最多 2 句，"
    "描述性字段各控制在 2 句以内。内容可以少，但 JSON 必须完整闭合。"
)


class DeepSeekProvider:
    def __init__(self) -> None:
        from openai import OpenAI  # SDK reused with a DeepSeek base_url

        api_key = os.environ.get("DEEPSEEK_API_KEY")
        if not api_key:
            raise RuntimeError("DEEPSEEK_API_KEY is required for the deepseek provider.")
        self._client = OpenAI(api_key=api_key, base_url=config.DEEPSEEK_BASE_URL)
        self._model = config.resolve_model("deepseek")

    def analyze(self, data: AnalyzeInput) -> dict:
        # DeepSeek JSON mode requires: the word "json" in the prompt + a schema/example
        # to guide the output. We hand it the authoritative JSON schema.
        schema = json.dumps(PerspectiveBridgeResult.model_json_schema(), ensure_ascii=False)
        system = (
            SYSTEM_PROMPT
            + "\n\n你必须只输出一个合法的 JSON 对象(json)，严格匹配下面的 JSON schema，"
            "不要输出任何多余文字、解释或 Markdown 代码块。\nJSON schema:\n"
            + schema
        )
        user = build_user_prompt(data)

        attempts = config.LLM_MAX_ATTEMPTS
        last_failure = "unknown error"
        for attempt in range(1, attempts + 1):
            prompt = user if attempt == 1 else user + _COMPACT_HINT
            try:
                content, truncated = self._call(system, prompt)
            except Exception as error:  # noqa: BLE001 - network/API errors are retryable
                last_failure = f"API call failed: {error}"
                continue

            if truncated:
                last_failure = (
                    f"the answer hit the {config.DEEPSEEK_MAX_TOKENS}-token output budget "
                    "and was cut off mid-JSON"
                )
                continue
            if not content:
                last_failure = "the model returned empty content (json_object mode)"
                continue
            try:
                return json.loads(content)
            except json.JSONDecodeError as error:
                last_failure = f"the model returned text that is not valid JSON ({error})"

        raise RuntimeError(
            f"DeepSeek analysis failed after {attempts} attempt(s): {last_failure}. "
            "If this repeats, raise DEEPSEEK_MAX_TOKENS, set DEEPSEEK_REASONING=off, "
            "or analyze the meeting one topic at a time."
        )

    def _call(self, system: str, user: str) -> tuple[str, bool]:
        """One completion. Returns (content, was_truncated)."""
        kwargs: dict = {}
        if config.DEEPSEEK_REASONING == "off":
            # Frees the whole budget for the answer and cuts latency ~3x.
            kwargs["extra_body"] = {"thinking": {"type": "disabled"}}
        completion = self._client.chat.completions.create(
            model=self._model,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            response_format={"type": "json_object"},
            max_tokens=config.DEEPSEEK_MAX_TOKENS,
            **kwargs,
        )
        choice = completion.choices[0]
        # finish_reason tells us truncation directly — without it a cut-off answer
        # surfaces as a confusing "invalid JSON" error that hides the real cause.
        return (choice.message.content or ""), choice.finish_reason == "length"


# --- openai (strict structured outputs) ----------------------------------
class OpenAIProvider:
    def __init__(self) -> None:
        from openai import OpenAI

        api_key = os.environ.get("OPENAI_API_KEY")
        if not api_key:
            raise RuntimeError("OPENAI_API_KEY is required for the openai provider.")
        self._client = OpenAI(api_key=api_key)
        self._model = config.resolve_model("openai")

    def analyze(self, data: AnalyzeInput) -> dict:
        completion = self._client.chat.completions.parse(
            model=self._model,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": build_user_prompt(data)},
            ],
            response_format=PerspectiveBridgeResult,
        )
        parsed = completion.choices[0].message.parsed
        if parsed is None:
            raise RuntimeError("OpenAI returned no parsed structured output.")
        return parsed.model_dump()


def create_provider_from_environment() -> PerspectiveBridgeProvider:
    provider = config.resolve_provider()
    if provider == "mock":
        return MockProvider()
    if provider == "deepseek":
        return DeepSeekProvider()
    if provider == "openai":
        return OpenAIProvider()
    raise RuntimeError(f"Unsupported PERSPECTIVE_BRIDGE_PROVIDER: {provider}")


# --- mock output (ported from buildMockOutput in TS) ---------------------
def _build_mock_output(data: AnalyzeInput) -> dict:
    speakers: list[str] = []
    for seg in data.transcript:
        if seg.speaker not in speakers:
            speakers.append(seg.speaker)
    first = speakers[0]
    second = speakers[1] if len(speakers) > 1 else speakers[0]
    first_text = next((s.text for s in data.transcript if s.speaker == first), "")
    second_text = next((s.text for s in data.transcript if s.speaker == second), "")

    return {
        "summary": {
            "topic": data.meetingContext or "会议观点分歧",
            "mainConflict": f"{first} 更关注方向和依据，{second} 更关注推进和交付。",
            "resolutionReadiness": "needs_clarification",
        },
        "speakerAnalyses": [
            {
                "speaker": first,
                "surfacePosition": f"{first} 对当前推进方式有保留意见。",
                "underlyingNeeds": ["避免方向错误", "确认投入有真实依据"],
                "emotions": ["担心", "谨慎"],
                "communicationStyle": "风险验证型",
                "evidenceQuotes": [q for q in [first_text] if q],
                "inferenceConfidence": 0.74,
            },
            {
                "speaker": second,
                "surfacePosition": f"{second} 希望尽快形成可展示的推进结果。",
                "underlyingNeeds": ["对外展示进度", "降低项目被认为停滞的风险"],
                "emotions": ["急迫", "压力"],
                "communicationStyle": "交付推进型",
                "evidenceQuotes": [q for q in [second_text] if q],
                "inferenceConfidence": 0.74,
            },
        ],
        "misalignments": [
            {
                "type": "level_mismatch",
                "description": f"{first} 在谈价值验证，{second} 在谈交付节奏。",
                "speakers": [first, second],
                "evidenceQuotes": [q for q in [first_text, second_text] if q],
            }
        ],
        "bridges": [
            {
                "fromSpeaker": first,
                "toSpeaker": second,
                "intentToPreserve": f"{first} 想降低无效投入风险，不是在否定推进。",
                "translatedScript": (
                    f"{second}，{first} 的重点不是要挡住项目，而是担心如果 demo 没有回答真实用户"
                    "为什么需要它，我们可能只是完成了一个看起来有进展、但不能证明方向的东西。"
                ),
                "tone": "neutral_validation",
                "doNotSay": [f"{second} 只顾交付不顾方向", f"{first} 就是不想推进"],
            },
            {
                "fromSpeaker": second,
                "toSpeaker": first,
                "intentToPreserve": f"{second} 想保护项目推进信号，不是在否定验证价值。",
                "translatedScript": (
                    f"{first}，{second} 的重点不是说用户验证不重要，而是担心团队如果一直停在讨论里，"
                    "对外会被理解成没有推进。所以他真正想要的是一个能同时显示进展、也能服务验证目标的 demo。"
                ),
                "tone": "neutral_validation",
                "doNotSay": [f"{first} 太理想化", f"{second} 完全不关心用户"],
            },
        ],
        "sharedReality": {
            "commonGround": ["双方都希望项目继续往前走", "双方都不希望团队做无效劳动"],
            "possibleReframe": "问题不是要不要做 demo，而是下周 demo 要证明什么。",
        },
        "clarifyingQuestions": [
            {
                "targetSpeaker": first,
                "question": f"{first} 最低限度需要验证哪一个假设，才会支持下周 demo？",
            },
            {
                "targetSpeaker": second,
                "question": f"{second} 下周 demo 的硬性要求是展示功能，还是证明项目有清晰进展？",
            },
        ],
        "safetyNotes": [],
        "qualityNotes": ["mock provider output; set DEEPSEEK_API_KEY for real semantic analysis"],
        "confidence": 0.72,
    }
