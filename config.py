"""THE ONE CONFIG FILE for this agent.

Every runtime knob lives here, and every value can be overridden by an
environment variable of the same name — so "configuring a deployment" always
means the same thing: look at this file, set the env vars you need on your
platform, done.

=== SECRETS / ENV-VAR CHECKLIST (what to set on your platform) ===============
| Env var                     | Needed when…                          | Default             |
|-----------------------------|---------------------------------------|---------------------|
| PORT                        | deploying remotely — Railway/Render/  | 8000                |
|                             | Fly inject it → auto-switch to HTTP   |                     |
| MCP_TRANSPORT               | you want to force a transport         | auto (see below)    |
| HOST                        | rarely — bind address for HTTP mode   | 0.0.0.0             |
| PERSPECTIVE_BRIDGE_PROVIDER | force mock | openai | deepseek        | auto (see below)    |
| DEEPSEEK_API_KEY            | using the deepseek provider           | (none)              |
| OPENAI_API_KEY              | using the openai provider             | (none)              |
| MODEL                       | override the text model               | per-provider default|
| DEEPSEEK_BASE_URL           | rarely — DeepSeek endpoint            | api.deepseek.com    |
| DEEPSEEK_MAX_TOKENS         | rarely — output budget (see below)    | 32768               |
| DEEPSEEK_REASONING          | "off" disables the model's thinking   | default             |
| LLM_MAX_ATTEMPTS            | rarely — retries on truncated/empty   | 2                   |
==============================================================================
No secrets are needed locally: with no key set the agent runs the `mock`
provider, so stdio + `poetry run pytest` are green out of the box.

Provider auto-selection (when PERSPECTIVE_BRIDGE_PROVIDER is unset):
  DEEPSEEK_API_KEY present → deepseek
  else OPENAI_API_KEY present → openai
  else → mock
"""
import os

try:  # optional: load a local .env for convenience (Railway injects env directly)
    from dotenv import load_dotenv

    # Default to the .env next to this file, so stdio launches from any cwd
    # (e.g. Claude Code) still find it. Override with PERSPECTIVE_BRIDGE_ENV_FILE.
    _env_default = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
    load_dotenv(os.environ.get("PERSPECTIVE_BRIDGE_ENV_FILE", _env_default))
except Exception:  # noqa: BLE001 - dotenv is optional; never fail startup on it
    pass

# --- identity -----------------------------------------------------------
AGENT_NAME = "perspective-bridge"

# --- MCP transport / deployment ------------------------------------------
# stdio            → local: Claude launches this process itself (the default)
# streamable-http  → remote: the server listens on HOST:PORT at /mcp
# Auto-detection: deployment platforms inject PORT, so "PORT is set" means
# "we're deployed" — override explicitly with MCP_TRANSPORT if needed.
MCP_TRANSPORT = os.environ.get(
    "MCP_TRANSPORT",
    "streamable-http" if os.environ.get("PORT") else "stdio",
)
HOST = os.environ.get("HOST", "0.0.0.0")
PORT = int(os.environ.get("PORT", "8000"))

# --- LLM provider --------------------------------------------------------
# Resolved live (functions, not frozen constants) so runtime env changes and
# tests behave predictably. To add Claude later: add an "anthropic" branch in
# api/providers.py and set PERSPECTIVE_BRIDGE_PROVIDER=anthropic — no caller change.
DEEPSEEK_BASE_URL = os.environ.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com")

_DEFAULT_MODEL = {"openai": "gpt-4.1-mini", "deepseek": "deepseek-v4-flash"}


def resolve_provider() -> str:
    forced = os.environ.get("PERSPECTIVE_BRIDGE_PROVIDER")
    if forced:
        return forced.lower()
    if os.environ.get("DEEPSEEK_API_KEY"):
        return "deepseek"
    if os.environ.get("OPENAI_API_KEY"):
        return "openai"
    return "mock"


def resolve_model(provider: str | None = None) -> str:
    provider = provider or resolve_provider()
    return os.environ.get("MODEL") or _DEFAULT_MODEL.get(provider, "")


# Snapshot for display / health endpoint (runtime code uses the functions above).
PROVIDER = resolve_provider()
MODEL = resolve_model(PROVIDER)

# Max output tokens for the LLM.
#
# IMPORTANT: on a reasoning model (deepseek-v4-flash) this budget is shared by the
# model's private thinking AND the JSON answer. Measured on one real meeting:
#   answer  ~1400-2700 tokens  (flat — it barely grows with transcript length)
#   thinking  ~23-8028 tokens  (swings wildly run to run, and grows to fill the budget)
# The old default of 8192 sat right on that ceiling, so identical input failed at
# random — which is exactly what "it fails a few times before it works" looked like.
# 32768 leaves ~3x headroom over the worst observed run. Going higher does NOT buy
# more safety (thinking saturates around 8k) — it only buys latency, so don't.
# API hard limit is 393216.
DEEPSEEK_MAX_TOKENS = int(os.environ.get("DEEPSEEK_MAX_TOKENS", "32768"))

# Reasoning control. "off" disables the model's thinking entirely (measured ~3x
# faster: 10.8s vs 14.8-65.5s), at some cost in analysis depth — one A/B found a
# disabled run surfacing 2 misalignments where the default found 3. Left ON by
# default; flip to "off" per deployment if latency matters more than depth.
DEEPSEEK_REASONING = os.environ.get("DEEPSEEK_REASONING", "default").strip().lower()

# How many times to call the LLM before giving up. Attempt 2+ tells the model to
# answer more compactly, because the usual reason attempt 1 died is a truncated
# answer. 1 disables retries.
LLM_MAX_ATTEMPTS = max(1, int(os.environ.get("LLM_MAX_ATTEMPTS", "2")))
