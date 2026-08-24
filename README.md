# perspective-bridge

会议观点转译 MCP：把带说话人标记的会议转写，转成帮助各方互相理解的中立双向转译。

A member agent of **图灵星球 Agent 军团**, generated from [agent-template](https://github.com/turingplanet/agent-template) with [Copier](https://copier.readthedocs.io). Run `copier update --trust` to pull future template changes (your code is preserved; conflicts come out as markers to resolve).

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

<<<<<<< before updating
## Layout
- `agent.manifest.yaml` — 指令卡：toolchain / paths / commands。
- **`config.py`** — 唯一配置文件：transport / provider / model / 密钥清单。
- `api/` — 业务逻辑：`schema.py`（Pydantic）· `prompt.py` · `providers.py`（mock/deepseek/openai）· `server.py`（编排 + 校验）。
- `mcp_server/server.py` — 一个进程两个门面：MCP `/mcp` + REST `/api`。本地 stdio，部署自动切 HTTP。
- `tests/` · `.github/workflows/review.yml`（指向中央 review flow）。
=======
### Or let the platform host it (zero-config)

Fleet members can skip all of the above: open a PR adding this repo to the registry's `deployments.yaml` and, once an admin merges, the platform deploys it and serves it at `https://perspective-bridge.agents.turingplanet.ai` — no Railway account, no DNS. Full walkthrough: [platform hosting](https://github.com/turingplanet/agent-legion/blob/main/e2e/05-platform-hosting.md). Verify it went live in one command:

```bash
bash scripts/test_platform_mcp.sh   # checks /api/health + a real MCP handshake + lists your tools
```

## Fleet auto-sync (keep this repo on the latest template)
>>>>>>> after updating

## 部署说明

<<<<<<< before updating
平台注入 `PORT` 时自动切 HTTP 模式（Railway/Render/Fly 等常驻主机；不适合 Vercel 这类 serverless）。启动命令在 `railpack.json`。
=======
1. **You're listed in the fleet's `members.yaml`.** Your manifest carries `fleet.register` (set by the scaffold question) — when it's `true`, your first push to GitHub asks the platform to open the members.yaml PR for you; an admin merges. Flip the manifest key anytime (or comment `/register` on any PR). If all else fails, ask the admin to add:
   ```yaml
   - name: perspective-bridge
     repo: <owner>/perspective-bridge
   ```
2. **The platform's GitHub App can access this repo.** ⚠️ *Registration alone is NOT enough* — a GitHub App can't grant itself access; the **owner of this repo's account** grants it once. This same one-time install also powers **platform AI reviews** (`/review` on your PRs — see below), so it's worth doing even if you don't care about template syncs:
   - GitHub → **Settings → Applications → Installed GitHub Apps → `fleet-migration-bot` → Configure**
   - Under **Repository access**: add this repo, **or** choose **All repositories** (simplest for a personal account — the bot only ever touches repos in `members.yaml`).
   - On an org you don't administer, ask the platform admin to grant it.
>>>>>>> after updating

> ⚠️ 公网端点默认无鉴权：任何拿到 URL 的人都能调用（并消耗配置的 LLM 额度）。接入真实敏感数据前需加鉴权。

## Free AI review on your PRs (platform-paid)

Comment **`/review`** on any pull request in this repo and the platform's Claude posts a security review — paid for by the platform, **advisory only** (it never blocks; your gate decides).

| command | what it does |
| --- | --- |
| `/review` | security review (the default) |
| `/review perf` · `/review general` | other review lenses |
| `/review help` | full list + your remaining weekly quota |

Requirements: your repo is in `members.yaml` with a review allowance, and the platform App is installed (step 2 above). GitHub doesn't autocomplete third-party commands — just type it as a normal comment.

## Leaving (or deleting) — one script

The mirror of joining. Interactive two questions, or flags for automation:

```bash
bash scripts/teardown.sh                # asks: delete repo entirely? / just leave the fleet?
bash scripts/teardown.sh --unregister   # leave the fleet, keep the repo
bash scripts/teardown.sh --delete-repo --yes   # full teardown, no prompts
```

Leaving flips `fleet.register: false` in your manifest (your consent — the
platform verifies it) and asks the platform to open a registry PR removing your
membership **and** any platform hosting; an admin merges, and hosting tears
down automatically on that merge. Your code is never touched. Deleting the
repo additionally needs `gh auth refresh -h github.com -s delete_repo` once.

## How review works
Open a pull request → the review flow from [`policies`](https://github.com/turingplanet/policies) reads the manifest, installs, runs the tests, lints, scans for security issues, lets the AI reviewer advise — and the **gate** decides pass/fail. See the [platform overview](https://github.com/turingplanet/agent-legion).
