# perspective-bridge — MCP Service Doc

> 会议观点转译 MCP · 图灵星球 Agent 军团成员
> 仓库：https://github.com/yongxin12/perspective-bridge

## 1. 这是什么

`perspective-bridge` 是一个通过 MCP 暴露的**会议观点转译工具**。它接收一段带说话人标记的会议转写（transcript），识别各方的**表层立场、底层诉求、情绪与讨论层级错位**，并生成**双向转译脚本**——把 A 的意思用 B 更容易接受的语言表达给 B，反之亦然。

它**不是裁判**，不判断谁对谁错；核心价值是降低误解、防御和无效争辩，让双方先确认「我有没有听懂你真正想说什么」。

一次调用返回：每位说话人的分析、错位分类、双向转译、共识重构、澄清问题、安全/质量备注。

## 2. 接入配置

| 项 | 值 |
|---|---|
| 云端 Base URL | `https://perspective-bridge-production.up.railway.app` |
| MCP 端点 | `https://perspective-bridge-production.up.railway.app/mcp` |
| 传输协议 | Streamable HTTP（云端） / stdio（本地） |
| REST 端点 | `POST /api/analyze`、`GET /api/health` |
| 认证 | 无（见 §6 安全说明） |

### 云端接入（推荐，任何机器都能连）

Claude Code：

```bash
claude mcp add --transport http --scope user perspective-bridge \
  https://perspective-bridge-production.up.railway.app/mcp
```

Claude Desktop（`claude_desktop_config.json`）：

```json
{
  "mcpServers": {
    "perspective-bridge": {
      "url": "https://perspective-bridge-production.up.railway.app/mcp"
    }
  }
}
```

### 本地接入（stdio，需 clone 仓库）

```bash
git clone https://github.com/yongxin12/perspective-bridge && cd perspective-bridge
poetry install
claude mcp add perspective-bridge -- poetry -C "$(pwd)" run python "$(pwd)/mcp_server/server.py"
```

## 3. 工具目录

### `analyze_perspective_bridge`

对整段 transcript 做一次完整的观点理解与双向转译。**要求至少 2 个不同说话人。**

**输入：**

| 字段 | 类型 | 必填 | 说明 |
|---|---|---:|---|
| `transcript` | `{speaker, text, startMs?, endMs?}[]` | 是 | 已分好说话人的转写片段 |
| `meetingContext` | `string` | 否 | 会议背景，帮助判断讨论层级 |
| `speakerProfiles` | `{speaker, role?, knownStyle?}[]` | 否 | 已知角色/沟通风格（不用于编造事实） |
| `outputLanguage` | `string` | 否 | 默认 `zh-CN` |
| `detailLevel` | `"brief" \| "detailed"` | 否 | 默认 `detailed` |

**输出（结构化）：**

| 字段 | 说明 |
|---|---|
| `summary` | `{topic, mainConflict, resolutionReadiness}`；readiness ∈ `ready_to_reframe \| needs_clarification \| unsafe_to_continue` |
| `speakerAnalyses[]` | 每人：`surfacePosition / underlyingNeeds / emotions / communicationStyle / evidenceQuotes / inferenceConfidence` |
| `misalignments[]` | `type / description / speakers / evidenceQuotes`；type ∈ `level_mismatch \| unstated_need \| definition_mismatch \| priority_conflict \| emotional_misalignment \| evidence_gap` |
| `bridges[]` | 双向转译：`fromSpeaker / toSpeaker / intentToPreserve / translatedScript / tone / doNotSay` |
| `sharedReality` | `{commonGround[], possibleReframe}` |
| `clarifyingQuestions[]` | `{targetSpeaker, question}` |
| `safetyNotes[]` / `qualityNotes[]` | 安全与质量提示 |
| `confidence` | 0–1 整体置信度 |

> 护栏：所有 `evidenceQuotes` 都会回原文核对。比对忽略标点、空白和大小写（模型改标点是常态，`对吧？` 和 `对吧` 算同一句），
> 但**改写过的引用会被直接删掉**，并在 `qualityNotes` 说明删了几条。你看到的每一句引文都能在原文里找到。

## 4. 使用示例

输入：

```json
{
  "transcript": [
    { "speaker": "A", "text": "我不是要挡项目，我是觉得我们现在连用户为什么要买都没说清楚。" },
    { "speaker": "B", "text": "但我们已经讨论三周了，再不出 demo，老板会觉得我们没有推进。" }
  ],
  "meetingContext": "产品 demo 方案讨论",
  "detailLevel": "brief"
}
```

输出要点：A 的核心不是反对项目、而是担心价值假设未验证；B 的核心不是忽视用户、而是担心组织层面的交付信号；错位类型 `level_mismatch`；转译把问题重构为「下周 demo 要证明什么」。

REST 等价调用：

```bash
curl -X POST https://perspective-bridge-production.up.railway.app/api/analyze \
  -H "Content-Type: application/json" \
  -d '{"transcript":[{"speaker":"A","text":"..."},{"speaker":"B","text":"..."}]}'
```

## 5. LLM Provider

由环境变量选择，调用方无感知：

| Provider | 何时用 | 说明 |
|---|---|---|
| `mock` | 无 key 时默认 | 离线确定性输出，零密钥，用于联调/演示 |
| `deepseek` | 设了 `DEEPSEEK_API_KEY` | 真实语义分析（DeepSeek JSON 模式 + Pydantic 校验） |
| `openai` | 设了 `OPENAI_API_KEY` | 真实语义分析（OpenAI 结构化输出） |

## 6. 错误处理与安全

- 少于 2 个说话人 → 校验报错「Transcript must include at least two speakers.」
- transcript 过短 → 低置信度 + `qualityNotes` 提示。
- 输出被模型截断 / 返回空 → **自动重试一次**（第二次会要求更紧凑的结果）。仍失败才报错，且错误信息直接写明是撞了输出预算、以及该调哪个旋钮，不会伪装成「JSON 解析失败」。
- 会议很长时：正文长度基本恒定（实测约 1400–2700 tokens，不随 transcript 变长），所以**不会因为输入太长而失败**；但议题一多，每个议题分到的篇幅就会变薄。想要每个议题都分析透，按议题分几次调用比一次性丢进来效果好。
- 含辱骂/威胁/自伤 → 仍转译观点但不美化伤害性表达，必要时在 `safetyNotes` 建议暂停对话。
- 不输出操控/施压/心理诊断/裁判式话术。
- ⚠️ **公网端点默认无鉴权**：任何拿到 URL 的人都能调用（并消耗配置的 LLM 额度）。接入真实敏感数据前需加鉴权。

## 7. 参考

- 设计文档：`echo-main/docs/architecture-review/2026-06-27-MCP观点转译Agent设计文档.md`
- 军团模板：https://github.com/turingplanet/agent-template
- 军团总览：https://github.com/turingplanet/agent-legion
