"""Smoke + unit tests — ported from the original TS tests (test/*.test.ts).

Everything here runs on the `mock` provider, so the suite is green with no
secrets and no network.
"""
import pytest

import config
from api.providers import DeepSeekProvider, MockProvider, create_provider_from_environment
from api.schema import AnalyzeInput
from api.server import analyze
from mcp_server.server import analyze_perspective_bridge, build_http_app


def _two_speaker_input() -> AnalyzeInput:
    return AnalyzeInput.model_validate(
        {
            "transcript": [
                {"speaker": "A", "text": "我不是要挡项目，我是觉得我们现在连用户为什么要买都没说清楚。"},
                {"speaker": "B", "text": "但我们已经讨论三周了，再不出 demo，老板会觉得我们没有推进。"},
            ],
            "meetingContext": "产品 demo 方案讨论",
            "outputLanguage": "zh-CN",
            "detailLevel": "brief",
        }
    )


def test_config_defaults_are_sane():
    assert config.MCP_TRANSPORT in ("stdio", "streamable-http")
    assert isinstance(config.PORT, int)
    assert config.PROVIDER in ("mock", "openai", "deepseek")


def test_rejects_fewer_than_two_speakers():
    single = AnalyzeInput.model_validate(
        {"transcript": [{"speaker": "A", "text": "只有我一个人说话。"}]}
    )
    with pytest.raises(ValueError):
        analyze(single, provider=MockProvider())


def test_returns_structured_bridge_analysis():
    result = analyze(_two_speaker_input(), provider=MockProvider())
    assert result.summary.resolutionReadiness == "needs_clarification"
    assert {sa.speaker for sa in result.speakerAnalyses} == {"A", "B"}
    assert result.misalignments[0].type == "level_mismatch"
    assert len(result.bridges) == 2
    assert 0.0 <= result.confidence <= 1.0


def test_evidence_quotes_are_verbatim_from_transcript():
    data = _two_speaker_input()
    result = analyze(data, provider=MockProvider())
    transcript_text = "\n".join(seg.text for seg in data.transcript)
    for sa in result.speakerAnalyses:
        for quote in sa.evidenceQuotes:
            assert quote in transcript_text


def test_mock_provider_from_environment_without_key(monkeypatch):
    monkeypatch.setenv("PERSPECTIVE_BRIDGE_PROVIDER", "mock")
    assert isinstance(create_provider_from_environment(), MockProvider)


def test_deepseek_provider_selected_and_constructs(monkeypatch):
    # forcing deepseek + a dummy key builds the provider (client only, no network call)
    monkeypatch.setenv("PERSPECTIVE_BRIDGE_PROVIDER", "deepseek")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-dummy-for-wiring-test")
    provider = create_provider_from_environment()
    assert isinstance(provider, DeepSeekProvider)


def test_deepseek_provider_requires_key(monkeypatch):
    monkeypatch.setenv("PERSPECTIVE_BRIDGE_PROVIDER", "deepseek")
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    with pytest.raises(RuntimeError):
        create_provider_from_environment()


def test_mcp_tool_delegates_to_api():
    data = _two_speaker_input()
    result = analyze_perspective_bridge(
        transcript=data.transcript,
        meetingContext=data.meetingContext,
        outputLanguage="zh-CN",
        detailLevel="brief",
    )
    assert {sa.speaker for sa in result.speakerAnalyses} == {"A", "B"}


def test_http_app_builds_without_opening_transport():
    app = build_http_app()
    assert app is not None


def test_parse_transcript_text_speaker_per_line():
    from api.transcript import parse_transcript_text

    text = "Transcript:\n\n甲\n我担心方向。\n\n乙\n我担心进度。\n"
    segs = parse_transcript_text(text)
    assert [s.speaker for s in segs] == ["甲", "乙"]
    assert segs[0].text == "我担心方向。"


def test_parse_transcript_text_inline_colon():
    from api.transcript import parse_transcript_text

    segs = parse_transcript_text("甲：我担心方向。\n\n乙: 我担心进度。")
    assert [s.speaker for s in segs] == ["甲", "乙"]


def test_resolve_segments_requires_one_input():
    from api.transcript import resolve_segments

    with pytest.raises(ValueError):
        resolve_segments(None, None, None)


def test_resolve_segments_reads_path(tmp_path):
    from api.transcript import resolve_segments

    f = tmp_path / "t.txt"
    f.write_text("甲\n我担心方向。\n\n乙\n我担心进度。\n", encoding="utf-8")
    segs = resolve_segments(None, None, str(f))
    assert {s.speaker for s in segs} == {"甲", "乙"}


# --- output-budget resilience (the "it fails a few times before it works" bug) ---
# The JSON answer and the model's private reasoning share one token budget, and
# reasoning size swings run to run — so a too-tight budget failed at random.
def _fake_completion(content: str, finish_reason: str = "stop"):
    from types import SimpleNamespace

    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=content), finish_reason=finish_reason)]
    )


class _RecordingClient:
    """Stands in for the OpenAI SDK client: replays scripted responses, records calls."""

    def __init__(self, responses):
        self._responses = list(responses)
        self.calls = []
        outer = self

        class _Completions:
            def create(self, **kwargs):
                outer.calls.append(kwargs)
                return outer._responses.pop(0)

        self.chat = type("_Chat", (), {"completions": _Completions()})()


def _deepseek_with(monkeypatch, responses):
    monkeypatch.setenv("PERSPECTIVE_BRIDGE_PROVIDER", "deepseek")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-dummy-for-wiring-test")
    provider = DeepSeekProvider()
    client = _RecordingClient(responses)
    provider._client = client
    return provider, client


def test_output_budget_has_headroom_over_worst_observed_run():
    # Worst measured run spent ~8k tokens on reasoning alone before writing any JSON.
    assert config.DEEPSEEK_MAX_TOKENS >= 32768
    assert config.LLM_MAX_ATTEMPTS >= 2


def test_retries_and_asks_for_a_tighter_answer_after_truncation(monkeypatch):
    good = '{"ok": true}'
    provider, client = _deepseek_with(
        monkeypatch, [_fake_completion("{\"summary\": {", "length"), _fake_completion(good)]
    )
    assert provider.analyze(_two_speaker_input()) == {"ok": True}
    assert len(client.calls) == 2
    assert "更紧凑" not in client.calls[0]["messages"][1]["content"]
    assert "更紧凑" in client.calls[1]["messages"][1]["content"]


def test_retries_on_empty_content(monkeypatch):
    # DeepSeek occasionally returns empty content in json_object mode.
    provider, client = _deepseek_with(monkeypatch, [_fake_completion(""), _fake_completion('{"ok": 1}')])
    assert provider.analyze(_two_speaker_input()) == {"ok": 1}
    assert len(client.calls) == 2


def test_truncation_error_names_the_real_cause_and_the_fix(monkeypatch):
    provider, _ = _deepseek_with(
        monkeypatch, [_fake_completion("{", "length"), _fake_completion("{", "length")]
    )
    with pytest.raises(RuntimeError) as excinfo:
        provider.analyze(_two_speaker_input())
    message = str(excinfo.value)
    assert "output budget" in message          # not a misleading "invalid JSON"
    assert "DEEPSEEK_MAX_TOKENS" in message    # and it says what to do about it


def test_reasoning_can_be_disabled_to_free_the_budget(monkeypatch):
    monkeypatch.setattr(config, "DEEPSEEK_REASONING", "off")
    provider, client = _deepseek_with(monkeypatch, [_fake_completion('{"ok": 1}')])
    provider.analyze(_two_speaker_input())
    assert client.calls[0]["extra_body"] == {"thinking": {"type": "disabled"}}


def test_reasoning_left_alone_by_default(monkeypatch):
    monkeypatch.setattr(config, "DEEPSEEK_REASONING", "default")
    provider, client = _deepseek_with(monkeypatch, [_fake_completion('{"ok": 1}')])
    provider.analyze(_two_speaker_input())
    assert "extra_body" not in client.calls[0]


# --- evidence quotes: keep re-punctuated ones, drop rewritten ones ---------
class _StubProvider:
    def __init__(self, quote):
        self._quote = quote

    def analyze(self, data):
        out = MockProvider().analyze(data)
        out["speakerAnalyses"][0]["evidenceQuotes"] = [self._quote]
        out["misalignments"][0]["evidenceQuotes"] = [self._quote]
        return out


def test_repunctuated_quote_is_kept():
    # Models re-punctuate speech constantly; that is not a fabricated quote.
    data = _two_speaker_input()
    original = data.transcript[0].text
    result = analyze(data, provider=_StubProvider(original.replace("，", " ").rstrip("。")))
    assert result.speakerAnalyses[0].evidenceQuotes  # survived
    assert not any("已移除" in n for n in result.qualityNotes)


def test_rewritten_quote_is_dropped_and_reported():
    data = _two_speaker_input()
    result = analyze(data, provider=_StubProvider("这句话根本不在转录里，是模型自己编的。"))
    assert result.speakerAnalyses[0].evidenceQuotes == []
    assert result.misalignments[0].evidenceQuotes == []
    assert any("已移除" in n for n in result.qualityNotes)
