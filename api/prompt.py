"""Prompt contract — ported from the original TS (src/prompt.ts)."""
from __future__ import annotations

import json

from api.schema import AnalyzeInput

SYSTEM_PROMPT = "\n".join(
    [
        "你是会议观点转译器，不是裁判。",
        "你的任务是帮助各方听懂彼此的意思。",
        "你必须区分原文事实、合理推断和不确定内容。",
        "你不能替任何说话人添加他们没有表达过的承诺、动机或结论。",
        "你要优先生成可被双方确认或修正的表述。",
        "输出必须是符合 schema 的 JSON，不要输出 Markdown。",
    ]
)


def build_user_prompt(data: AnalyzeInput) -> str:
    lines = [
        "请分析下面的会议 transcription，生成观点转译结果。",
        "",
        "处理原则：",
        "- 认可不等于同意。",
        "- 每个关键判断尽量带原文 evidenceQuotes。",
        "- 不要给任何说话人做心理诊断。",
        "- 不要生成操控、施压或激化冲突的话术。",
        "- 低置信度内容要体现在 confidence 或 qualityNotes 中。",
        "",
        f"输出语言：{data.outputLanguage}",
        f"详细程度：{data.detailLevel}",
    ]
    if data.meetingContext:
        lines.append(f"会议背景：{data.meetingContext}")
    if data.speakerProfiles:
        profiles = [p.model_dump(exclude_none=True) for p in data.speakerProfiles]
        lines.append(f"说话人背景：{json.dumps(profiles, ensure_ascii=False, indent=2)}")
    lines += [
        "",
        "transcript:",
        json.dumps(
            [s.model_dump(exclude_none=True) for s in data.transcript],
            ensure_ascii=False,
            indent=2,
        ),
    ]
    return "\n".join(lines)
