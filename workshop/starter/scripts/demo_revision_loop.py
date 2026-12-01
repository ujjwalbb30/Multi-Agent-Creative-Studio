"""SCRIPTED demo of the revision loop: the real gate and orchestrator tool wrappers, stub specialists.

What is real: the Creative Director's tool objects (`creative_director.agent.root_agent.tools`,
including the re-asking wrappers), the campaign gate callbacks (`gate_before_tool` /
`gate_after_tool`, the same functions ADK calls around every tool call on Agent Engine) and the
verdict contract parser.
What is scripted: the five specialists' replies (no A2A, no model, no images) and the order of
tool calls, which on Agent Engine the orchestrator model chooses. The Critic returns
VISUALS NEEDS_REVISION first and APPROVED after the Designer's revision.

No cloud calls, no network, no images, no .env. Usage (from workshop/starter/):
  uv run python scripts/demo_revision_loop.py
"""

import asyncio
import os
import pathlib
import sys

STARTER_DIR = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(STARTER_DIR / "agents"))

# Fake configuration only; set before any agent module is imported.
for _k, _v in {"GEMINI_MODEL": "demo-model", "GEMINI_IMAGE_MODEL": "demo-image-model",
               "GCS_IMAGES_BUCKET": "demo-bucket", "GOOGLE_CLOUD_PROJECT": "demo-project",
               "A2A_AUTH": "none", "MAX_REVISION_ROUNDS": "2"}.items():
    os.environ[_k] = _v
for _i, _k in enumerate(("STRATEGIST", "COPYWRITER", "DESIGNER", "CRITIC", "PM")):
    os.environ[f"{_k}_AGENT_URL"] = f"http://127.0.0.1:{9950 + _i}"
for _k in ("NOTION_TOKEN", "NOTION_PROJECT_DATABASE_ID", "NOTION_TASKS_DATABASE_ID"):
    os.environ[_k] = ""

import dotenv  # noqa: E402

dotenv.load_dotenv = lambda *a, **k: False  # never load the real .env

from google.adk.tools.agent_tool import AgentTool  # noqa: E402
from google.genai import types  # noqa: E402

from creative_director import agent as cd  # noqa: E402
from creative_director import campaign_gate as gate  # noqa: E402
from creative_director import verdict_contract as contract  # noqa: E402

LABEL = "[SCRIPTED DEMO: stub specialists, real gate and orchestrator tool code]"
BRIEF = ("Create an Instagram campaign for Kiln & Tide, a ceramics studio. Visual rules: exactly two "
         "objects on a plain off-white background; one teal mug and one non-teal natural object.")


def verdict(visuals: int, visual_issue: str) -> str:
    status = "APPROVED" if visuals >= 7 else "NEEDS_REVISION"
    ok = "YES" if visuals >= 7 else "NO"
    return f"""**POSTS REVIEW:**
- Score: 8/10
- Status: APPROVED
- What Works: Calm, tactile voice.
- Issues: None
- Suggestions: None

**VISUALS REVIEW:**
- Score: {visuals}/10
- Status: {status}
- What Works: Soft light, teal glaze.
- Issues: {visual_issue}
- Suggestions: {"None" if ok == "YES" else "Remove the saucer and the beans; keep only the mug and the stone."}

**OVERALL ASSESSMENT:**
- All Approved: {ok}
- Priority Revisions: {"None" if ok == "YES" else "Visuals: follow the two-object rule."}
- Overall Score: {min(8, visuals)}/10
"""


SCRIPT = {  # replies the stub specialists give, in order
    "brand_strategist": ["**Audience Insights:** design-minded home coffee drinkers (scripted)."],
    "copywriter": ["**Caption 1: Slow Mornings**\nThe weight of a teal mug.\n.\n#stoneware #slowcoffee "
                   "#portlandmakers #handmadeceramics #potterylove\nCTA: Visit the shop."],
    "designer": ["GENERATED IMAGES (recorded by the image tool):\n- slow_mornings: gs://demo-bucket/campaign-images/v1.png",
                 "GENERATED IMAGES (recorded by the image tool):\n- slow_mornings: gs://demo-bucket/campaign-images/v2.png"],
    "critic": [verdict(5, "Broken visual rule: nothing else in the image - a saucer and coffee beans next to the mug."),
               verdict(9, "None")],
    "project_manager": ["Timeline: week 1 shoot, week 2 publish (scripted)."],
}


class State(dict):
    def to_dict(self):
        return dict(self)


class Ctx:
    """The parts of ADK's ToolContext the gate uses."""

    def __init__(self, state: State, call_id: str):
        self.state, self.invocation_id, self.function_call_id = state, "demo-invocation", call_id
        self.user_content = types.Content(role="user", parts=[types.Part(text=BRIEF)])


async def run_demo(echo=print) -> dict:
    """Runs the scripted campaign; returns what happened (used by the offline tests)."""
    tools = {getattr(t, "name", ""): t for t in cd.root_agent.tools}
    script = {k: list(v) for k, v in SCRIPT.items()}
    requests: dict[str, list[str]] = {}

    async def stub(self, *, args, tool_context):  # replaces the A2A call to the specialist
        requests.setdefault(self.name, []).append(args["request"])
        return script[self.name].pop(0)

    state, steps, n = State(), [], 0

    async def call(name: str, request: str, note: str = "") -> dict:
        nonlocal n
        n += 1
        ctx, args = Ctx(state, f"call-{n}"), {"request": request}
        echo(f"\n[{n}] orchestrator -> {name}{'  (' + note + ')' if note else ''}")
        blocked = gate.gate_before_tool(tools[name], args, ctx)  # what ADK calls before the tool
        if blocked:
            echo(f"    GATE BLOCKED: {blocked['result']}")
            steps.append({"tool": name, "blocked": blocked["result"]})
            return steps[-1]
        result = await tools[name].run_async(args=args, tool_context=ctx)
        gate.gate_after_tool(tools[name], args, ctx, result)  # what ADK calls after the tool
        step = {"tool": name, "request": args["request"], "result": result}
        if name == gate.CRITIC:
            v = contract.parse(result)
            step["verdict"] = v
            echo(f"    parsed verdict: POSTS {v.posts_score} {v.posts_status} | VISUALS {v.visuals_score} "
                 f"{v.visuals_status} | approved={v.approved}")
        else:
            echo(f"    reply: {result.splitlines()[0][:90]}")
        steps.append(step)
        return step

    real = AgentTool.run_async
    AgentTool.run_async = stub
    try:
        echo(LABEL)
        echo(f"Brief: {BRIEF}")
        await call("brand_strategist", "Research the audience.")
        await call("copywriter", "Write the captions.")
        await call("designer", "Create one image per caption.")
        await call("critic", "Review the campaign.")
        await call("project_manager", "Plan the timeline.", "tried before approval")
        rev = await call("designer", "Revise the images per the Critic.", "revision round 1")
        appended = rev["request"].split("Revise the images per the Critic.", 1)[1]
        echo("    request as the Designer received it (text the gate appended):")
        for line in appended.strip().splitlines()[:8]:
            echo(f"      | {line[:110]}")
        await call("critic", "Review the revised images.", "second review")
        pm = await call("project_manager", "Plan the timeline.", "after approval")
    finally:
        AgentTool.run_async = real

    echo(f"\nrounds used: {gate.rounds_used(Ctx(state, 'x'))} | PM gate: {gate.pm_gate(Ctx(state, 'x'))}")
    echo(LABEL)
    return {"steps": steps, "requests": requests, "pm_final": pm, "state": state}


if __name__ == "__main__":
    asyncio.run(run_demo())
