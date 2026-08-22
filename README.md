# perspective-bridge

会议观点转译 MCP：把带说话人标记的会议转写，转成帮助各方互相理解的中立双向转译。

A member agent of **图灵星球 Agent 军团**, generated from [agent-template](https://github.com/turingplanet/agent-template) with [Copier](https://copier.readthedocs.io). Run `copier update` to pull future template changes (your code is preserved; conflicts come out as markers to resolve).

> 📘 **接入这个 MCP？** 看 [`MCP_SERVICE.md`](./MCP_SERVICE.md)（工具目录、配置片段、示例）。
> 🌐 **已部署**：`https://perspective-bridge-production.up.railway.app/mcp`

## 它做什么

接收一段带说话人标记的会议 transcript，识别各方的**表层立场、底层诉求、情绪、讨论层级错位**，生成**双向转译脚本**——把 A 的意思用 B 能接受的语言说给 B，反之亦然。它不是裁判，核心价值是降低误解、防御和无效争辩。

暴露一个工具：`analyze_perspective_bridge`（要求至少 2 个说话人）。完整 I/O 契约见 [`MCP_SERVICE.md`](./MCP_SERVICE.md)。

## 本地运行 & 连 Claude（stdio）

```bash
poetry install
claude mcp add perspective-bridge -- poetry -C "$(pwd)" run python "$(pwd)/mcp_server/server.py"
```

无密钥即可跑（默认 `mock` provider）。设 `DEEPSEEK_API_KEY`（或 `OPENAI_API_KEY`）切到真实语义分析——见 `config.py`。

在 Claude 里让它调用 `analyze_perspective_bridge`，传入 transcript 即可。

## 云端接入（HTTP，任何机器）

```bash
claude mcp add --transport http --scope user perspective-bridge-cloud \
  https://perspective-bridge-production.up.railway.app/mcp
```

REST 等价端点：`POST /api/analyze`、`GET /api/health`。

## 开发

```bash
poetry run pytest      # 测试
poetry run ruff check .# lint（军团门禁）
poetry run bandit -r api  # security（军团门禁）
```

## Layout
- `agent.manifest.yaml` — 指令卡：toolchain / paths / commands。
- **`config.py`** — 唯一配置文件：transport / provider / model / 密钥清单。
- `api/` — 业务逻辑：`schema.py`（Pydantic）· `prompt.py` · `providers.py`（mock/deepseek/openai）· `server.py`（编排 + 校验）。
- `mcp_server/server.py` — 一个进程两个门面：MCP `/mcp` + REST `/api`。本地 stdio，部署自动切 HTTP。
- `tests/` · `.github/workflows/review.yml`（指向中央 review flow）。

## 部署说明

平台注入 `PORT` 时自动切 HTTP 模式（Railway/Render/Fly 等常驻主机；不适合 Vercel 这类 serverless）。启动命令在 `railpack.json`。

> ⚠️ 公网端点默认无鉴权：任何拿到 URL 的人都能调用（并消耗配置的 LLM 额度）。接入真实敏感数据前需加鉴权。

## How review works
Open a pull request → the review flow from [`policies`](https://github.com/turingplanet/policies) reads the manifest, installs, runs the tests, lints, scans for security issues, lets the AI reviewer advise — and the **gate** decides pass/fail. See the [platform overview](https://github.com/turingplanet/agent-legion).
