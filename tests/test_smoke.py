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
