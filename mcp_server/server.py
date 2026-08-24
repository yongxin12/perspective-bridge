"""/mcp_server — one process, two surfaces over the same business logic.

  • MCP (for Claude)      → /mcp   (stdio locally; Streamable HTTP when deployed)
  • REST API (for humans) → /api   (FastAPI; only served in HTTP/deploy mode)

All knobs live in ONE file: config.py.

Local (stdio, MCP only):   poetry run python mcp_server/server.py
Connect Claude:            claude mcp add perspective-bridge -- poetry -C "$(pwd)" run python "$(pwd)/mcp_server/server.py"
<<<<<<< before updating
Deployed (HTTP, both):     platforms inject PORT → serves /mcp AND /api.
                           claude mcp add --transport http perspective-bridge-cloud https://<your-app>/mcp
=======
Deployed (HTTP, both):     platforms inject PORT → serves /mcp AND /api. Connect Claude with
                           claude mcp add --transport http perspective-bridge https://<your-app>/mcp
>>>>>>> after updating

(The folder is named mcp_server, NOT mcp, on purpose: a local `mcp/` package
would collide with the installed `mcp` SDK and break imports.)
"""
import sys
from pathlib import Path
from typing import Optional

# Make your project modules and config.py importable no matter where the server is launched from.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mcp.server.fastmcp import FastMCP

import config
from api.schema import (
    AnalyzeInput,
    PerspectiveBridgeResult,
    SpeakerProfile,
    TranscriptSegment,
)
from api.server import analyze
from api.transcript import resolve_segments

# --- MCP surface (tools) -------------------------------------------------
mcp = FastMCP(config.AGENT_NAME, host=config.HOST, port=config.PORT)


@mcp.tool()
def analyze_perspective_bridge(
    transcript: Optional[list[TranscriptSegment]] = None,
    transcriptText: Optional[str] = None,
    transcriptPath: Optional[str] = None,
    meetingContext: Optional[str] = None,
    speakerProfiles: Optional[list[SpeakerProfile]] = None,
    outputLanguage: str = "zh-CN",
    detailLevel: str = "detailed",
) -> PerspectiveBridgeResult:
    """Analyze a speaker-labeled meeting transcript, identify perspective
    mismatches, and generate neutral scripts that help each speaker understand
    the other. Requires at least two distinct speakers.

    Provide the transcript ONE of three ways (prefer path/text for long meetings
    so you don't inline the whole thing into the tool call):
      • transcriptPath — path to a transcript file; the server reads + parses it
        (local stdio only — the server must be able to see the path). BEST for
        long meetings.
      • transcriptText — raw transcript text (speaker line + utterance, blank-line
        separated, or "Speaker: text"); parsed server-side.
      • transcript — an already-structured [{speaker, text}] array.
    """
    segments = resolve_segments(transcript, transcriptText, transcriptPath)
    return analyze(
        AnalyzeInput(
            transcript=segments,
            meetingContext=meetingContext,
            speakerProfiles=speakerProfiles,
            outputLanguage=outputLanguage,
            detailLevel="brief" if detailLevel == "brief" else "detailed",
        )
    )


# --- combined ASGI app: MCP at /mcp + REST at /api (HTTP/deploy mode) -----
def build_http_app():
    """FastAPI app serving the REST API, with the MCP server mounted at /mcp.

    The MCP session manager must run inside the app lifespan — a mounted
    sub-app's own lifespan is NOT started by the parent, so we start it here.
    """
    from contextlib import asynccontextmanager

    from fastapi import FastAPI

    mcp_app = mcp.streamable_http_app()  # Starlette app that serves /mcp

    @asynccontextmanager
    async def lifespan(_app):
        async with mcp.session_manager.run():
            yield

    app = FastAPI(title=f"{config.AGENT_NAME} API", lifespan=lifespan)

    @app.post("/api/analyze")
    def api_analyze(payload: AnalyzeInput) -> PerspectiveBridgeResult:
        return analyze(payload)

    @app.get("/api/health")
    def api_health():
        return {"ok": True, "agent": config.AGENT_NAME, "provider": config.PROVIDER}

    app.mount("/", mcp_app)  # /mcp is served by the mounted MCP app
    return app


if __name__ == "__main__":
    if config.MCP_TRANSPORT == "stdio":
        mcp.run(transport="stdio")          # local: Claude over stdin/stdout (no HTTP, no /api)
    else:
        import uvicorn

        uvicorn.run(build_http_app(), host=config.HOST, port=config.PORT)  # deployed: /mcp + /api
