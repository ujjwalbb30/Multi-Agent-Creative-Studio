"""How often is the Brand Strategist grounded: Cloud Run (A2A, IAM auth) vs local (in-process)?

Calls the Strategist directly, with no orchestrator and no images, alternating Cloud Run and
local, the same brief each time. "Grounded" means the Strategist's own warning
("No Google Search results were used", computed inside the Strategist by its
after_model_callback) is absent. Locally the actual Google Search queries are also recorded.

Cloud Run calls use the caller's identity token (gcloud auth print-identity-token), used
in-process and never printed. Output is masked by the caller (pipe through mask_output.py).

Usage (from workshop/starter/):
  uv run python scripts/investigate_strategist_grounding.py --runs 4
"""

import argparse
import asyncio
import json
import os
import pathlib
import subprocess
import sys
import time

STARTER_DIR = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(STARTER_DIR / "agents"))
sys.path.insert(0, str(STARTER_DIR / "scripts"))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(STARTER_DIR / ".env")

import httpx  # noqa: E402
from google.adk.agents.remote_a2a_agent import RemoteA2aAgent  # noqa: E402
from google.adk.runners import Runner  # noqa: E402
from google.adk.sessions import InMemorySessionService  # noqa: E402
from google.genai import types  # noqa: E402

from verify_m6 import BRIEFS  # noqa: E402

WARNING = "No Google Search results were used"
BRIEF = BRIEFS["deployed_strong"]


async def run(agent, local: bool) -> dict:
    sessions = InMemorySessionService()
    runner = Runner(app_name="grounding", agent=agent, session_service=sessions)
    session = await sessions.create_session(app_name="grounding", user_id="u")
    texts, queries, t0 = [], [], time.monotonic()
    async for event in runner.run_async(user_id="u", session_id=session.id,
                                        new_message=types.Content(role="user", parts=[types.Part(text=BRIEF)])):
        gm = getattr(event, "grounding_metadata", None)
        if gm and gm.web_search_queries:
            queries.extend(gm.web_search_queries)
        if event.content and event.content.parts:
            texts.extend(p.text for p in event.content.parts if p.text and not p.thought)
    text = "\n".join(texts)
    return {"where": "local" if local else "cloud_run", "seconds": round(time.monotonic() - t0, 1),
            "grounded": WARNING not in text, "says_no_data": "No reliable" in text,
            "search_queries": len(queries) if local else None, "chars": len(text)}


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=int, default=4)
    args = parser.parse_args()

    from brand_strategist.agent import root_agent as local_agent

    url = os.environ["STRATEGIST_AGENT_URL"].strip().rstrip("/")
    token = subprocess.run(["gcloud", "auth", "print-identity-token"], capture_output=True, text=True).stdout.strip()
    results = []
    for i in range(args.runs):
        client = httpx.AsyncClient(timeout=httpx.Timeout(600), headers={"Authorization": "Bear" + "er " + token})
        remote = RemoteA2aAgent(name="brand_strategist", description="remote strategist",
                                agent_card=f"{url}/.well-known/agent-card.json", httpx_client=client)
        for agent, local in ((remote, False), (local_agent, True)):
            try:
                r = await run(agent, local)
            except Exception as e:
                r = {"where": "local" if local else "cloud_run", "error": f"{type(e).__name__}: {str(e)[:160]}"}
            r["run"] = i + 1
            results.append(r)
            print(json.dumps(r), flush=True)
        await client.aclose()
    for where in ("cloud_run", "local"):
        rs = [r for r in results if r["where"] == where and "error" not in r]
        print(f"SUMMARY {where}: grounded {sum(r['grounded'] for r in rs)}/{len(rs)}"
              f" (errors: {sum(1 for r in results if r['where'] == where and 'error' in r)})")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
