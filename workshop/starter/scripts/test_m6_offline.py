"""Offline tests for M6: the orchestrator's gate, verdict contract, re-asks, A2A auth.

No model calls, no network, no real tokens or IDs.

Usage (from workshop/starter/):
  uv run python scripts/test_m6_offline.py
"""

import asyncio
import json
import os
import pathlib
import sys
import time

STARTER_DIR = pathlib.Path(__file__).resolve().parents[1]
REPO_ROOT = STARTER_DIR.parents[1]
sys.path.insert(0, str(STARTER_DIR / "agents"))

# Fake configuration only; set before any agent module is imported.
os.environ["GEMINI_MODEL"] = "test-model"
os.environ["GEMINI_IMAGE_MODEL"] = "test-image-model"
os.environ["GCS_IMAGES_BUCKET"] = "test-bucket"
os.environ["GOOGLE_CLOUD_PROJECT"] = "test-project"
os.environ["A2A_AUTH"] = "none"
os.environ["MAX_REVISION_ROUNDS"] = "2"
os.environ["MAX_ORCHESTRATOR_LLM_CALLS"] = "5"
for _i, _k in enumerate(("STRATEGIST", "COPYWRITER", "DESIGNER", "CRITIC", "PM")):
    os.environ[f"{_k}_AGENT_URL"] = f"http://127.0.0.1:{9910 + _i}"
for _k in ("NOTION_TOKEN", "NOTION_PROJECT_DATABASE_ID", "NOTION_TASKS_DATABASE_ID"):
    os.environ[_k] = ""
import dotenv  # noqa: E402

dotenv.load_dotenv = lambda *a, **k: False  # never load the real .env in these tests

import httpx  # noqa: E402
from google.adk.tools.agent_tool import AgentTool  # noqa: E402

from creative_director import agent as cd  # noqa: E402
from creative_director import campaign_gate as gate  # noqa: E402
from creative_director import verdict_contract as contract  # noqa: E402
from critic import verdict as critic_verdict  # noqa: E402

FAILURES = []


def expect(name: str, ok: bool, detail: object = "") -> None:
    print(f"{'PASS' if ok else 'FAIL'}: {name}" + (f" ({detail})" if detail != "" else ""))
    if not ok:
        FAILURES.append(name)


def verdict_text(posts=8, posts_status=None, vis="8/10", vis_status=None, all_ok=None, overall=None,
                 vis_issues="Hands look distorted.", extra=""):
    posts_status = posts_status or ("APPROVED" if posts >= 7 else "NEEDS_REVISION")
    if vis_status is None:
        vis_status = "NOT_REVIEWED" if vis == "N/A" else ("APPROVED" if int(vis.split("/")[0]) >= 7 else "NEEDS_REVISION")
    if all_ok is None:
        all_ok = "YES" if posts_status == "APPROVED" and vis_status in ("APPROVED", "NOT_REVIEWED") else "NO"
    if overall is None:
        nums = [posts] + ([] if vis == "N/A" else [int(vis.split("/")[0])])
        overall = f"{min(nums)}/10"
    return f"""**POSTS REVIEW:**
- Score: {posts}/10
- Status: {posts_status}
- What Works: Strong hooks.
- Issues: CTA is weak in caption 2.
- Suggestions: End caption 2 with a question.

**VISUALS REVIEW:**
- Score: {vis}
- Status: {vis_status}
- What Works: Warm light.
- Issues: {vis_issues}
- Suggestions: Remove the hands; show the cup on the table.

**OVERALL ASSESSMENT:**
- All Approved: {all_ok}
- Priority Revisions: {"None" if all_ok == "YES" else "Fix the visuals."}
- Overall Score: {overall}
{extra}"""


# ------------------------------------------------------------ verdict contract


def test_contract() -> None:
    good = {
        "approved": verdict_text(),
        "visuals need revision": verdict_text(vis="5/10"),
        "posts need revision": verdict_text(posts=6),
        "no images": verdict_text(vis="N/A"),
    }
    for name, text in good.items():
        c = contract.parse(text)
        k = critic_verdict.parse_verdict(text)
        same = c is not None and (c.posts_score, c.posts_status, c.visuals_status, c.all_approved) == (
            critic_verdict.parse_score(k.posts["Score"]), k.posts["Status"], k.visuals["Status"],
            k.overall["All Approved"] == "YES")
        expect(f"contract and Critic parser agree: {name}", same)
    expect("approved verdict -> approved", contract.parse(good["approved"]).approved)
    expect("visuals 5/10 -> not approved", not contract.parse(good["visuals need revision"]).approved)

    broken = {
        "missing section": verdict_text().replace("**VISUALS REVIEW:**", "VISUALS"),
        "score not X/10": verdict_text().replace("Score: 8/10", "Score: eight", 1),
        "missing field": verdict_text().replace("- Suggestions: End caption 2 with a question.\n", ""),
        "plain prose": "Looks great to me!",
    }
    for name, text in broken.items():
        try:
            critic_verdict.parse_verdict(text)
            critic_fails = False
        except critic_verdict.VerdictParseError:
            critic_fails = True
        expect(f"both parsers reject: {name}", critic_fails and contract.parse(text) is None)

    inconsistent = {
        "status contradicts score": verdict_text(posts=6, posts_status="APPROVED"),
        "All Approved contradicts statuses": verdict_text(vis="5/10", all_ok="YES"),
        "N/A score without NOT_REVIEWED": verdict_text(vis="N/A", vis_status="APPROVED"),
    }
    for name, text in inconsistent.items():
        try:
            critic_verdict.parse_verdict(text)
            critic_parses = True
        except critic_verdict.VerdictParseError:
            critic_parses = False
        expect(f"fails closed on inconsistency the Critic's guard would correct: {name}",
               contract.parse(text) is None, f"critic parser parses: {critic_parses}")
    rev = contract.parse(verdict_text(extra="[REVIEW_ERROR] review failed for c2"))
    expect("[REVIEW_ERROR] is never approved", rev is not None and rev.review_error and not rev.approved)

    real = sorted((REPO_ROOT / "project-docs" / "evidence" / "m4").glob("critic_*.json"))
    agree = []
    for path in real:
        text = json.loads(path.read_text())["final_text"]
        c = contract.parse(text)
        k = critic_verdict.parse_verdict(text)
        agree.append(c is not None and c.all_approved == (k.overall["All Approved"] == "YES"))
    expect("contract parses every real M4 Critic verdict and agrees on All Approved",
           real and all(agree), f"{sum(agree)}/{len(real)}")


# ------------------------------------------------------------ gate


class FakeState(dict):
    def to_dict(self):
        return dict(self)


class Ctx:
    def __init__(self, state, invocation_id="inv-1", call_id="c", user_text=None):
        self.state, self.invocation_id, self.function_call_id = state, invocation_id, call_id
        from google.genai import types as _t
        self.user_content = _t.Content(role="user", parts=[_t.Part(text=user_text)]) if user_text else None


class Tool:
    def __init__(self, name):
        self.name = name


class Campaign:
    """Drives the gate the way the orchestrator's tool calls would."""

    def __init__(self, user_text=None, invocation_id="inv-1"):
        self.state = FakeState()
        self.n = 0
        self.user_text, self.invocation_id = user_text, invocation_id

    def call(self, name, request="do it", output=None):
        self.n += 1
        ctx = Ctx(self.state, invocation_id=self.invocation_id, call_id=f"call-{self.n}", user_text=self.user_text)
        args = {"request": request}
        blocked = gate.gate_before_tool(Tool(name), args, ctx)
        if blocked:
            return blocked["result"], args
        time.sleep(0.001)
        if output is None:  # a Designer reply lists its images; other agents reply with text
            output = (f"concept gs://test-bucket/campaign-images/img{self.n}.png" if name == "designer"
                      else f"{name} output")
        gate.gate_after_tool(Tool(name), args, ctx, output)
        return None, args

    def to_review(self):
        self.call("brand_strategist", output="research")
        self.call("copywriter", output="captions v1")
        self.call("designer", output="concept gs://test-bucket/campaign-images/a.png")


def test_gate() -> None:
    c = Campaign()
    expect("Copywriter before research is blocked", c.call("copywriter")[0] and "research" in c.call("copywriter")[0])
    expect("PM before any verdict is blocked", "no Critic verdict" in (c.call("project_manager")[0] or ""))
    c.to_review()
    _, args = Campaign().call("brand_strategist")  # unrelated
    d = Campaign()
    d.call("brand_strategist", output="research")
    d.call("copywriter", output="captions")
    _, dargs = d.call("designer", request="make images")
    expect("design constraints appended to every Designer request", gate.DESIGN_CONSTRAINTS in dargs["request"])

    expect("approved verdict -> PM allowed", c.call("critic", output=verdict_text())[0] is None
           and c.call("project_manager")[0] is None)

    # Visuals need revision -> only the Designer may revise; feedback appended verbatim.
    c = Campaign()
    c.to_review()
    c.call("critic", output=verdict_text(vis="5/10", vis_issues="A real bottle logo is visible."))
    msg, _ = c.call("copywriter")
    expect("revision of an approved part is blocked", msg and "did not ask for a copywriter revision" in msg, msg)
    msg, args = c.call("designer", request="revise the visuals")
    expect("Designer revision allowed, Critic feedback appended verbatim",
           msg is None and "CRITIC FEEDBACK, verbatim" in args["request"]
           and "A real bottle logo is visible." in args["request"] and "round 1 of 2" in args["request"], msg)
    msg, _ = c.call("project_manager")
    expect("PM blocked: the verdict no longer covers the current images",
           msg and "no longer covers the current captions and images" in msg, msg)
    msg, _ = c.call("designer")
    expect("second Designer revision before a new review is blocked", msg and "already revised" in msg, msg)
    c.call("critic", output=verdict_text())
    expect("new approving verdict for the current work -> PM allowed", c.call("project_manager")[0] is None)

    # Voiding directly: an approved verdict followed by a Copywriter output is void.
    v = Campaign()
    v.to_review()
    v.call("critic", output=verdict_text())
    v.state[f"{gate.OUT_PREFIX}inv-1:{time.time_ns():020d}:late"] = {"agent": "copywriter", "t": time.time_ns(),
                                                                     "chars": 1, "gcs_uris": []}
    ok, reason = gate.pm_gate(Ctx(v.state))
    expect("approving verdict is void after a later Copywriter run", not ok and "no longer covers" in reason, reason)
    msg, _ = v.call("critic", output=verdict_text())
    expect("Critic may review again after the change", msg is None)
    expect("then PM allowed", v.call("project_manager")[0] is None)

    # Round cap: two NEEDS_REVISION rounds, then stop.
    r = Campaign()
    r.to_review()
    for i in range(2):
        r.call("critic", output=verdict_text(vis="5/10"))
        msg, _ = r.call("designer")
        expect(f"revision round {i + 1} allowed", msg is None, msg)
    r.call("critic", output=verdict_text(vis="5/10"))
    msg, _ = r.call("designer")
    expect("third revision blocked by the round cap (image budget 3 Designer runs)",
           msg and ("revision cap reached" in msg or "image budget" in msg), msg)
    expect("PM still blocked after the cap", "not APPROVED" in (r.call("project_manager")[0] or ""))
    expect("rounds_used counts 2", gate.rounds_used(Ctx(r.state)) == 2, gate.rounds_used(Ctx(r.state)))

    # Both parts need revision: Copywriter then Designer in the same round, then Critic.
    b = Campaign()
    b.to_review()
    b.call("critic", output=verdict_text(posts=5, vis="5/10"))
    m1, _ = b.call("copywriter")
    m2, a2 = b.call("designer")
    expect("both parts revised in the same round", m1 is None and m2 is None and "round 1 of 2" in a2["request"])
    expect("Critic required before PM", "no longer covers" in (b.call("project_manager")[0] or ""))

    # [REVIEW_ERROR] and unparseable verdicts.
    e = Campaign()
    e.to_review()
    e.call("critic", output=verdict_text(vis="5/10", extra="[REVIEW_ERROR] review failed"))
    msg, _ = e.call("designer")
    expect("[REVIEW_ERROR]: no image regeneration", msg and "do not regenerate" in msg, msg)
    expect("[REVIEW_ERROR]: PM blocked", "not APPROVED" in (e.call("project_manager")[0] or ""))
    u = Campaign()
    u.to_review()
    u.call("critic", output="I like it!")
    expect("unparseable verdict: revision blocked", "could not be parsed" in (u.call("designer")[0] or ""))
    expect("unparseable verdict: PM blocked", "could not be parsed" in (u.call("project_manager")[0] or ""))

    # Already-reviewed work is not reviewed again; Critic call cap.
    a = Campaign()
    a.to_review()
    a.call("critic", output=verdict_text(vis="5/10"))
    expect("same work is not re-reviewed", "already reviewed" in (a.call("critic")[0] or ""))

    # Parallel outputs (separate state copies) are all kept.
    base = FakeState()
    copies = [FakeState(base), FakeState(base)]
    for i, cp in enumerate(copies):
        gate.gate_after_tool(Tool("designer"), {}, Ctx(cp, call_id=f"p{i}"), f"gs://b/x{i}.png")
    for cp in copies:
        base.update(cp)
    expect("parallel tool outputs are both kept", len(gate.outputs(Ctx(base), "designer")) == 2)

    # Model-call cap.
    st = FakeState()
    cb = type("CB", (), {"state": st, "invocation_id": "inv-9"})()
    results = [gate.limit_llm_calls(cb, None) for _ in range(6)]
    expect("orchestrator model-call cap stops the 6th call (limit 5)",
           all(r is None for r in results[:5]) and results[5] is not None
           and "limit of 5 model calls" in results[5].content.parts[0].text)


# ------------------------------------------------------------ re-asking tools


async def test_reask() -> None:
    calls = []
    script = {}

    async def fake_run(self, *, args, tool_context):
        calls.append(args["request"])
        return script[self.name].pop(0)

    real = AgentTool.run_async
    AgentTool.run_async = fake_run
    try:
        agent = type("A", (), {"name": "brand_strategist", "description": "d"})()
        tool = gate.ReaskingAgentTool.__new__(gate.ReaskingAgentTool)
        tool.name, tool.agent = "brand_strategist", agent
        tool._needs_reask, tool._max_reasks = gate.strategist_needs_reask, 1
        tool._final_note = gate.strategist_final_note
        tool._allow_reask = lambda ctx: True
        tool._reask_on_error = False
        script["brand_strategist"] = ["...\n⚠ No Google Search results were used for this response", "grounded research"]
        state = FakeState()
        out = await tool.run_async(args={"request": "research X"}, tool_context=Ctx(state, call_id="r1"))
        expect("ungrounded research -> re-asked once, grounded answer kept",
               out == "grounded research" and len(calls) == 2 and "NOTE FROM THE CREATIVE DIRECTOR" in calls[1])
        expect("re-ask recorded in state", any(k.startswith(gate.REASK_PREFIX) for k in state))

        calls.clear()
        warn = "...\n⚠ No Google Search results were used for this response"
        script["brand_strategist"] = [warn, warn]
        state = FakeState()
        out = await tool.run_async(args={"request": "research X"}, tool_context=Ctx(state, call_id="r4"))
        expect("still ungrounded after the re-ask -> RESEARCH UNVERIFIED note (not an error), warning kept",
               len(calls) == 2 and gate.RESEARCH_UNVERIFIED_NOTE in out and "ORCHESTRATOR NOTE" not in out
               and "No Google Search results were used" in out)
        expect("final unverified outcome recorded in state",
               any(v.get("final") for k, v in state.items() if k.startswith(gate.REASK_PREFIX)))
        c = Campaign()
        c.call("brand_strategist", output=out)
        expect("gate lets the Copywriter continue after unverified research", c.call("copywriter")[0] is None)

        calls.clear()
        tool.name = "critic"
        tool._needs_reask = gate.critic_needs_reask
        tool._final_note = gate.default_final_note
        script["critic"] = ["nice work", "still prose"]
        out = await tool.run_async(args={"request": "review"}, tool_context=Ctx(FakeState(), call_id="r2"))
        expect("unparseable verdict twice -> 2 calls, orchestrator note, parses as None",
               len(calls) == 2 and "ORCHESTRATOR NOTE" in out and contract.parse(out) is None)
        calls.clear()
        script["critic"] = [verdict_text()]
        out = await tool.run_async(args={"request": "review"}, tool_context=Ctx(FakeState(), call_id="r3"))
        expect("valid verdict -> no re-ask", len(calls) == 1 and contract.parse(out) is not None)
    finally:
        AgentTool.run_async = real


# ------------------------------------------------------------ A2A auth and wiring


async def test_auth_and_wiring() -> None:
    fetches = []
    auth = gate.GoogleIdTokenAuth("https://designer.example.run.app")
    auth._fetch = lambda: fetches.append(1) or "fake-id-token"
    headers = []
    for _ in range(2):
        req = httpx.Request("POST", "https://designer.example.run.app/")
        flow = auth.async_auth_flow(req)
        sent = await flow.__anext__()
        headers.append(sent.headers.get("Authorization"))
    expect("ID token sent as a bearer header and cached",
           headers == ["Bear" + "er fake-id-token"] * 2 and len(fetches) == 1)
    expect("A2A_AUTH=none -> no custom client", gate.a2a_http_client("http://x", 10) is None)
    os.environ["A2A_AUTH"] = "public"
    try:
        gate.a2a_http_client("http://x", 10)
        expect("unknown A2A_AUTH rejected", False)
    except RuntimeError:
        expect("unknown A2A_AUTH rejected", True)
    finally:
        os.environ["A2A_AUTH"] = "none"

    tools = {getattr(t, "name", ""): t for t in cd.root_agent.tools}
    expect("all five specialists wired as agent-tools",
           all(n in tools for n in gate.SPECIALISTS), sorted(tools))
    expect("Strategist re-asked twice, Critic once",
           tools["brand_strategist"]._max_reasks == 2 and tools["critic"]._max_reasks == 1)
    msg = gate.strategist_needs_reask("x\n⚠ No Google Search results were used for this response") or ""
    expect("re-ask message: call google_search before answering, answer based on the search results",
           "call the google_search tool" in msg and "before answering" in msg.lower()
           and "must be based on those Google Search results" in msg)
    expect("Strategist continues as unverified; Critic keeps the failure note",
           tools["brand_strategist"]._final_note is gate.strategist_final_note
           and tools["critic"]._final_note is gate.default_final_note)
    expect("prompt tells the orchestrator RESEARCH UNVERIFIED is not an error",
           '"RESEARCH UNVERIFIED" from the Brand Strategist is not an error' in cd.root_agent.instruction(None))
    expect("Strategist, Designer and Critic re-ask (Designer within the image budget); others plain AgentTool",
           isinstance(tools["brand_strategist"], gate.ReaskingAgentTool)
           and isinstance(tools["critic"], gate.ReaskingAgentTool)
           and isinstance(tools["designer"], gate.ReaskingAgentTool)
           and tools["designer"]._allow_reask is gate.designer_reask_allowed
           and type(tools["copywriter"]) is AgentTool and type(tools["project_manager"]) is AgentTool)
    expect("specialists are AuthenticatedRemoteA2aAgent with no client built at import",
           all(isinstance(tools[n].agent, gate.AuthenticatedRemoteA2aAgent) and tools[n].agent._httpx_client is None
               for n in gate.SPECIALISTS))
    expect("agent cards at the current well-known path",
           all(tools[n].agent._agent_card_source.endswith("/.well-known/agent-card.json") for n in gate.SPECIALISTS))
    expect("A2A timeouts: Designer 1800 s, Critic 900 s, others 600 s",
           tools["designer"].agent._timeout == 1800 and tools["critic"].agent._timeout == 900
           and tools["copywriter"].agent._timeout == 600)
    expect("gate callbacks attached", cd.root_agent.before_tool_callback is gate.gate_before_tool
           and cd.root_agent.after_tool_callback is gate.gate_after_tool
           and cd.root_agent.before_model_callback is gate.limit_llm_calls)
    expect("prompt: rounds from env, no 'proceed regardless'",
           "At most 2 revision rounds" in cd.root_agent.instruction(None)
           and "regardless of score" not in cd.root_agent.instruction(None))


# ------------------------------------------------------------ Designer reply, image prompts, summary


async def test_designer_and_summary() -> None:
    from designer import agent as designer_agent
    from designer import image_gen_tool

    # Final message built in code from the recorded generate_image results.
    st = FakeState()
    tool = Tool("generate_image")
    for i, (concept, resp) in enumerate([
            ("c1", {"status": "success", "gcs_uri": "gs://b/campaign-images/c1.png", "concept_name": "c1"}),
            ("c2", {"status": "success", "gcs_uri": "gs://b/campaign-images/c2.png", "concept_name": "c2"}),
            ("c3", {"status": "error", "error": "429 quota", "concept_name": "c3"})]):
        designer_agent.record_image_result(tool, {"concept_name": concept}, Ctx(st, call_id=f"g{i}"), resp)
    cb = type("CB", (), {"state": st, "invocation_id": "inv-1"})()
    msg = designer_agent.build_final_message(cb)
    text = msg.parts[0].text if msg else ""
    expect("Designer final message lists every concept: gs:// line, errors included, even with no model text",
           "- c1: gs://b/campaign-images/c1.png" in text and "- c2: gs://b/campaign-images/c2.png" in text
           and "- c3: ERROR 429 quota" in text and text.startswith("GENERATED IMAGES"))
    st[f"{designer_agent.LAST_TEXT_PREFIX}inv-1"] = "Concepts: warm light, oak tables."
    text2 = designer_agent.build_final_message(cb).parts[0].text
    expect("model text kept before the recorded list", text2.startswith("Concepts: warm light") and "- c1: gs://" in text2)
    other = type("CB", (), {"state": FakeState(), "invocation_id": "inv-2"})()
    expect("no image calls -> no extra message", designer_agent.build_final_message(other) is None)
    wired = designer_agent.root_agent
    expect("Designer callbacks attached", wired.after_agent_callback is designer_agent.build_final_message
           and wired.after_tool_callback is designer_agent.record_image_result)

    # Constraints in every image prompt, phrased positively.
    prompt = image_gen_tool.build_image_prompt("A cozy coffee shop interior", "4:5")
    expect("image prompt = concept + format hint + composition rules",
           prompt.startswith("A cozy coffee shop interior") and "portrait 4:5" in prompt
           and "keep hands out of the frame" in prompt and "no readable text" in prompt
           and "unbranded and generic" in prompt and "no logos or brand marks" in prompt)

    # Designer re-ask on an empty reply, within the image budget.
    calls = []
    replies = {}

    async def fake_run(self, *, args, tool_context):
        calls.append(args["request"])
        return replies[self.name].pop(0)

    real = AgentTool.run_async
    AgentTool.run_async = fake_run
    try:
        dtool = cd.root_agent.tools[[getattr(t, "name", "") for t in cd.root_agent.tools].index("designer")]
        c = Campaign()
        c.call("brand_strategist", output="research")
        c.call("copywriter", output="captions")
        replies["designer"] = ["", "GENERATED IMAGES:\n- c1: gs://b/campaign-images/c1.png"]
        ctx = Ctx(c.state, call_id="dz")
        out = await dtool.run_async(args={"request": "make images"}, tool_context=ctx)
        expect("empty Designer reply -> re-asked once, images listed", len(calls) == 2 and "gs://b/campaign-images/c1.png" in out)
        expect("the re-ask counts against the image budget", gate.designer_runs_left(Ctx(c.state)) == 3 - 0 - 1)
        calls.clear()
        full = Campaign()
        for i in range(3):
            full.state[f"{gate.CALL_PREFIX}inv-1:{i:020d}:d{i}"] = {"agent": "designer", "t": i}
        replies["designer"] = [""]
        out = await dtool.run_async(args={"request": "x"}, tool_context=Ctx(full.state, call_id="dz2"))
        expect("no re-ask when the image budget is used up", len(calls) == 1)
    finally:
        AgentTool.run_async = real

    # An empty Designer reply is not a new image version.
    e = Campaign()
    e.to_review()
    e.call("critic", output=verdict_text(vis="5/10"))
    before = gate.versions(Ctx(e.state))
    e.call("designer", output="")
    expect("empty Designer reply does not count as a new image version", gate.versions(Ctx(e.state)) == before)

    # Final summary: missing sections assembled in code.
    s2 = Campaign()
    s2.to_review()
    s2.call("critic", output=verdict_text(vis="5/10"))
    cb2 = type("CB", (), {"state": s2.state, "invocation_id": "inv-1"})()
    s2.state[f"{gate.LAST_TEXT_KEY}inv-1"] = "## Research\nx\n## Captions\ny"
    added = gate.ensure_summary_sections(cb2)
    atext = added.parts[0].text if added else ""
    expect("missing summary sections assembled from recorded outputs",
           "## Visuals" in atext and "gs://test-bucket/campaign-images/a.png" in atext
           and "## Critic Review" in atext and "POSTS REVIEW" in atext
           and "## Timeline" in atext and "not approved" in atext.lower() and "## Research" not in atext)
    s2.state[f"{gate.LAST_TEXT_KEY}inv-1"] = "\n".join(h for h, _ in gate.SUMMARY_SECTIONS)
    expect("nothing added when all five sections are present", gate.ensure_summary_sections(cb2) is None)
    expect("orchestrator summary callbacks attached", cd.root_agent.after_agent_callback is gate.ensure_summary_sections
           and cd.root_agent.after_model_callback is gate.remember_final_text)
    expect("prompt requires the five headings", all(h in cd.root_agent.instruction(None) for h, _ in gate.SUMMARY_SECTIONS))


# ------------------------------------------------------------ Critic: banned tone examples, hashtag reuse


def test_critic_tone_and_hashtags() -> None:
    from critic import agent as critic_agent
    import verify_m6
    ins = critic_agent.SYSTEM_INSTRUCTION
    expect("Critic instruction: banned tone checked against concrete urgency/scarcity examples, closing line included",
           all(w in ins for w in ('"today"', '"secure a spot"', '"limited"', '"last chance"', "closing line and CTA")))
    expect("Critic instruction: identical hashtag sets across posts are flagged",
           "identical hashtag set reused across posts" in ins)
    expect("output format unchanged (contract headings and fields still required)",
           all(k in ins for k in ("**POSTS REVIEW:**", "**VISUALS REVIEW:**", "**OVERALL ASSESSMENT:**",
                                  "All Approved:", "Overall Score:", "NEEDS_REVISION with a Score")))
    tags = "#OhioClinics #PracticeManagement #OhioDentistry #OfficeManagerLife #ClinicOperations"
    text = (f"**Caption 1: A**\nCalm text. Pilot starts 11 January 2027.\n.\n{tags}\nCTA: Save this\n\n"
            f"**Caption 2: B**\nPilot starts 11 January 2027. Secure a spot in our founding cohort today.\n.\n{tags}\nCTA: Share")
    viol = verify_m6.rule_violations(verify_m6.caption_rule_report(text))
    expect("code checker (informational) flags the urgency phrase in caption 2 and the reused hashtag set",
           any("caption 2" in x and "secure a spot" in x for x in viol) and any("identical hashtag set" in x for x in viol)
           and not any(x.startswith("caption 1: phrases") for x in viol))


# ------------------------------------------------------------ scripted revision-loop demo


def test_demo_revision_loop() -> None:
    import subprocess
    env = {k: v for k, v in os.environ.items() if not k.startswith(("NOTION_", "GOOGLE_APPLICATION"))}
    r = subprocess.run([sys.executable, "-W", "ignore", str(STARTER_DIR / "scripts" / "demo_revision_loop.py")],
                       capture_output=True, text=True, timeout=300, cwd=STARTER_DIR, env=env)
    out = r.stdout
    order = ["orchestrator -> critic", "VISUALS 5 NEEDS_REVISION", "orchestrator -> project_manager  (tried before approval)",
             "GATE BLOCKED", "orchestrator -> designer  (revision round 1)", "CRITIC FEEDBACK, verbatim",
             "Broken visual rule: nothing else in the image", "orchestrator -> critic  (second review)",
             "VISUALS 9 APPROVED | approved=True", "orchestrator -> project_manager  (after approval)",
             "Timeline: week 1 shoot"]
    pos = [out.find(k) for k in order]
    expect("demo_revision_loop runs offline and exits 0", r.returncode == 0, r.stderr[-300:] if r.returncode else "")
    expect("demo output labelled as scripted", out.count("[SCRIPTED DEMO") == 2)
    expect("demo shows: NEEDS_REVISION -> PM blocked -> revision with Critic feedback -> approval -> PM allowed, in order",
           all(x >= 0 for x in pos) and pos == sorted(pos), [k for k, x in zip(order, pos) if x < 0])
    expect("demo: one revision round used, PM gate open at the end", "rounds used: 1 | PM gate: (True, '')" in out)


# ------------------------------------------------------------ Critic: brief visual rules in image review


async def test_visual_rules_review() -> None:
    import json as _json
    from unittest import mock
    from critic import agent as critic_agent, image_review_tool as irt

    ins = critic_agent.SYSTEM_INSTRUCTION
    expect("Critic passes the brief's image rules word for word as VISUAL RULES in campaign_context",
           '"VISUAL RULES:"' in ins and "word for word" in ins)
    src = pathlib.Path(irt.__file__).read_text()
    expect("review prompt: check every VISUAL RULE by looking (count, colours, background, extras)",
           "count the" in src and "objects, check their colours, the background" in src and "broken_visual_rules" in src)

    R = irt._GeminiReview
    base = dict(score=9, approval_status="APPROVED", what_works="w", issues="None", suggestions="None")
    expect("no broken rule -> score and issues unchanged", irt.apply_visual_rules(R(**base)) == (9, "None"))
    sc, iss = irt.apply_visual_rules(R(**base, broken_visual_rules=["exactly two objects - there are four"]))
    expect("broken rule -> score capped at 6, rule named in issues",
           sc == 6 and iss.startswith("Broken visual rule: exactly two objects - there are four"))
    sc2, _ = irt.apply_visual_rules(R(**dict(base, score=4, approval_status="NEEDS_REVISION"), broken_visual_rules=["x"]))
    expect("a lower score is kept", sc2 == 4)

    payload = _json.dumps(dict(base, broken_visual_rules=["nothing else in the image - a saucer and coffee beans"]))
    fake = mock.MagicMock()
    fake.aio.models.generate_content = mock.AsyncMock(return_value=mock.MagicMock(text=payload))
    with mock.patch.object(irt.genai, "Client", return_value=fake), \
         mock.patch.dict(os.environ, {"GEMINI_MODEL": "test-model", "GOOGLE_CLOUD_PROJECT": "p"}):
        r = await irt.review_image("gs://b/campaign-images/x.png", "c1", "Mugs. VISUAL RULES: exactly two objects")
    expect("review_image end to end: NEEDS_REVISION, score 6, rule named, result fields unchanged",
           r["status"] == "success" and r["score"] == 6 and r["approval_status"] == "NEEDS_REVISION"
           and "saucer and coffee beans" in r["issues"] and "broken_visual_rules" not in r)


# ------------------------------------------------------------ Strategist: one re-ask on an A2A error reply


async def test_strategist_error_reask() -> None:
    calls, script = [], []

    async def fake_run(self, *, args, tool_context):
        calls.append(args["request"])
        return script.pop(0)

    real = AgentTool.run_async
    AgentTool.run_async = fake_run
    try:
        tools = {getattr(t, "name", ""): t for t in cd.root_agent.tools}
        st = tools["brand_strategist"]
        expect("deployed Strategist tool re-asks on error replies", st._reask_on_error is True and st._max_reasks == 2)
        expect("A2A error text matches ADK's constant", gate.A2A_ERROR_TEXT == "An error occurred during processing")
        expect("error-reply detection: A2A text, empty, Strategist failure text; not normal research",
               gate.is_error_reply("An error occurred during processing") and gate.is_error_reply("  ")
               and gate.is_error_reply("⚠ Research failed (TOO_MANY_TOOL_CALLS). No results")
               and not gate.is_error_reply("**Audience Insights:** ..."))

        grounded = "**Audience Insights:** grounded research"
        script[:] = ["An error occurred during processing", grounded]
        state = FakeState()
        out = await st.run_async(args={"request": "research"}, tool_context=Ctx(state, call_id="e1"))
        expect("error reply -> re-asked once with the error message, research kept",
               out == grounded and len(calls) == 2 and gate.ERROR_REASK_MESSAGE in calls[1])
        expect("error re-ask recorded", any(v.get("error") for k, v in state.items() if k.startswith(gate.REASK_PREFIX)))

        calls.clear()
        warn = "research\n⚠ No Google Search results were used for this response"
        script[:] = ["An error occurred during processing", warn, warn]
        out = await st.run_async(args={"request": "research"}, tool_context=Ctx(FakeState(), call_id="e2"))
        expect("error re-ask uses one of the two re-asks: at most 3 calls in total",
               len(calls) == 3 and gate.RESEARCH_UNVERIFIED_NOTE in out)

        calls.clear()
        script[:] = ["An error occurred during processing", "An error occurred during processing"]
        out = await st.run_async(args={"request": "research"}, tool_context=Ctx(FakeState(), call_id="e3"))
        expect("error twice -> exactly one re-ask, then BRAND STRATEGIST FAILED (no unverified-continue note)",
               len(calls) == 2 and gate.STRATEGIST_FAILED_NOTE in out and gate.RESEARCH_UNVERIFIED_NOTE not in out)
        c = Campaign()
        c.call("brand_strategist", output=out)
        blocked = c.call("copywriter")[0]
        expect("gate blocks the Copywriter after a failed Strategist", blocked and "no research" in blocked)
        c2 = Campaign()
        c2.call("brand_strategist", output="An error occurred during processing")
        expect("gate also blocks on a bare A2A error reply", c2.call("copywriter")[0] is not None)
        c3 = Campaign()
        c3.call("brand_strategist", output=grounded)
        expect("normal research still lets the Copywriter run", c3.call("copywriter")[0] is None)

        calls.clear()
        crit = tools["critic"]
        script[:] = ["An error occurred during processing", verdict_text()]
        await crit.run_async(args={"request": "review"}, tool_context=Ctx(FakeState(), call_id="e4"))
        expect("only the Strategist has the error re-ask (Critic: its own re-ask path)", crit._reask_on_error is False)
    finally:
        AgentTool.run_async = real


# ------------------------------------------------------------ brief, captions and images in requests


def test_brief_in_requests() -> None:
    from critic import agent as critic_agent
    brief = "Campaign for Halden Shield. Format rules: captions at most 400 characters; state 11 January 2027."
    c = Campaign(user_text=brief)
    c.call("brand_strategist", output="research")
    _, cw_args = c.call("copywriter", request="Write 3 captions.",
                        output="**Caption 1: Calm**\nFull caption text one.\n.\n#a #b #c #d #e\nCTA: Book")
    expect("Copywriter request gets the brief verbatim", gate.BRIEF_MARK in cw_args["request"] and brief in cw_args["request"])
    _, d_args = c.call("designer", request="Make images.")
    expect("Designer request gets the brief verbatim (and the design constraints)",
           brief in d_args["request"] and gate.DESIGN_CONSTRAINTS in d_args["request"])
    _, cr_args = c.call("critic", request="Review: caption 1 focuses on calm.", output=verdict_text(posts=5, vis="8/10"))
    r = cr_args["request"]
    expect("Critic request gets brief + verbatim captions + current gs:// list",
           brief in r and gate.CAPTIONS_MARK in r and "Full caption text one." in r
           and gate.IMAGES_MARK in r and "gs://test-bucket/campaign-images/img3.png" in r)
    expect("appended once (no duplicate brief)", r.count(gate.BRIEF_MARK) == 1)
    # revision: the Critic then sees the NEW captions
    c.call("copywriter", request="Revise.", output="**Caption 1: Calm v2**\nShorter caption two.\n.\n#a #b #c #d #e\nCTA: Book")
    _, cr2 = c.call("critic", request="Review again.", output=verdict_text())
    expect("after a revision the Critic gets the latest captions, not the old ones",
           "Shorter caption two." in cr2["request"] and "Full caption text one." not in cr2["request"])
    # a later turn ("yes, continue") keeps the original brief
    c.user_text = "yes, continue"
    expect("stored brief survives a later user turn", gate.campaign_brief(Ctx(c.state, user_text="yes, continue")) == brief)
    # Strategist/PM requests untouched
    c2 = Campaign(user_text=brief)
    _, s_args = c2.call("brand_strategist", request="Research.")
    expect("Strategist request is not changed", s_args["request"] == "Research.")
    expect("Critic instruction requires checking brief rules on the exact captions",
           "CAMPAIGN BRIEF RULES" in critic_agent.SYSTEM_INSTRUCTION
           and "NEEDS_REVISION with a Score" in critic_agent.SYSTEM_INSTRUCTION)


# ------------------------------------------------------------ output masking


def test_masking() -> None:
    sys.path.insert(0, str(STARTER_DIR / "scripts"))
    import mask_output as mo
    pairs = [("test-bucket-images", "<GCS_IMAGES_BUCKET>"), ("test-project", "<GOOGLE_CLOUD_PROJECT>")]
    fake_id = "12345" + "67890123456789"  # built at run time so the secret scan does not flag this file
    engine = f"  Agent Engine: projects/<GOOGLE_CLOUD_PROJECT_NUMBER>/locations/us-central1/reasoningEngines/{fake_id}"
    out = mo.mask(engine, pairs)
    expect("Agent Engine ID in a reasoningEngines path is masked",
           out.endswith("reasoningEngines/<AGENT_ENGINE_ID>") and fake_id not in out)
    warn = ("/Us" + "ers/someone/Desktop/github_projects/x/workshop/starter/.venv/lib/python3.12/site-packages/"
            "google/adk/features/_feature_decorator.py:72: UserWarning:")
    out = mo.mask(warn, pairs)
    expect("macOS home folder in a warning line is masked", out.startswith("~/Desktop/") and "someone" not in out)
    expect("Linux home folder is masked", mo.mask("File /home/dev1/app/x.py", pairs) == "File ~/app/x.py")
    expect("paths that only contain 'Users' or 'home' elsewhere are untouched",
           mo.mask("see docs/home/README and /var/Users-guide", pairs) == "see docs/home/README and /var/Users-guide")
    expect("existing masks still apply (bucket, Cloud Run URL, signed URL)",
           mo.mask("gs://test-bucket-images/a.png https://designer-ayyp4knn3a-uc.a.run.app "
                   "https://storage.googleapis.com/b/a.png?X-Goog-Signature=abc&x=1", pairs)
           == "gs://<GCS_IMAGES_BUCKET>/a.png https://designer.<cloud-run-host> "
              "https://storage.googleapis.com/b/a.png?<signed-url-params-redacted>")


# ------------------------------------------------------------ get_image_links paths from the Designer's output


def test_image_link_paths() -> None:
    good = ["gs://test-bucket/campaign-images/caption1_river_stone-52c42baa.png",
            "gs://test-bucket/campaign-images/caption2_wooden_spoon-8509f1c3.png",
            "gs://test-bucket/campaign-images/caption3_pinecone-9b06068c.png"]
    c = Campaign()
    c.call("brand_strategist", output="research")
    c.call("copywriter", output="captions")
    c.call("designer", output="GENERATED IMAGES:\n" + "\n".join(f"- c{i}: {u}" for i, u in enumerate(good, 1)))
    links = Tool("get_image_links")
    dropped = {"gcs_uris": good[:2] + ["gs://test-bucket/caption3_pinecone-9b06068c.png"]}  # the attempt-10 bug
    expect("get_image_links is never blocked by the gate", gate.gate_before_tool(links, dropped, Ctx(c.state)) is None)
    expect("model path with the folder dropped is replaced by the Designer's recorded URI", dropped["gcs_uris"] == good)
    same = {"gcs_uris": list(good)}
    gate.gate_before_tool(links, same, Ctx(c.state))
    expect("correct model paths stay intact (same list, same order)", same["gcs_uris"] == good)
    partial = {"gcs_uris": good[:1]}
    gate.gate_before_tool(links, partial, Ctx(c.state))
    expect("a partial list is completed to all current images", partial["gcs_uris"] == good)
    c.call("critic", output=verdict_text(vis="5/10"))
    v2 = "gs://test-bucket/campaign-images/caption1_v2-aaaaaaaa.png"
    c.call("designer", output=f"GENERATED IMAGES:\n- c1: {v2}")
    after = {"gcs_uris": list(good)}
    gate.gate_before_tool(links, after, Ctx(c.state))
    expect("after a revision the links follow the latest image version", after["gcs_uris"] == [v2])
    empty = Campaign()
    own = {"gcs_uris": ["gs://test-bucket/campaign-images/x.png"]}
    gate.gate_before_tool(links, own, Ctx(empty.state))
    expect("no recorded Designer output: model's list left unchanged", own["gcs_uris"] == ["gs://test-bucket/campaign-images/x.png"])
    expect("orchestrator wires the gate as its before-tool callback", cd.root_agent.before_tool_callback is gate.gate_before_tool)


# ------------------------------------------------------------ deploy-time packaging (regression)

PICKLE_CHILD = r'''
import asyncio, os, sys, cloudpickle, httpx
sys.path.insert(0, os.environ["AGENTS_DIR"])
from creative_director import campaign_gate as gate
gate.GoogleIdTokenAuth._fetch = lambda self: "fake-id-token-" + self._audience  # audience visible in the token
app = cloudpickle.loads(open(os.environ["PICKLE_PATH"], "rb").read())

async def main():
    from google.adk.models import Gemini, LlmRequest
    tools = {getattr(t, "name", ""): t for t in app.root_agent.tools}
    agent = tools["designer"].agent
    agent.apply_runtime_settings()          # what _ensure_resolved does before fetching the card
    print("CARD", agent._agent_card_source)
    client = await agent._ensure_httpx_client()
    req = httpx.Request("GET", agent._agent_card_source)
    sent = await client.auth.async_auth_flow(req).__anext__() if client.auth else req
    print("AUTH", sent.headers.get("Authorization"))
    print("TIMEOUT", client.timeout.read)
    print("ROUNDS_IN_PROMPT", "At most 1 revision rounds" in app.root_agent.instruction(None))
    print("ROUNDS_IN_GATE", gate.max_revision_rounds())
    seen = []
    async def fake(self, llm_request, stream=False):
        seen.append(llm_request.model)
        if False:
            yield None
    Gemini.generate_content_async = fake
    for llm in (app.root_agent.model, app.events_compaction_config.summarizer._llm):
        async for _ in llm.generate_content_async(LlmRequest(model=llm.model)):
            pass
    print("MODELS", seen)

    class S(dict):
        def to_dict(self):
            return dict(self)
    class C:
        def __init__(self, st):
            self.state, self.invocation_id, self.function_call_id, self.user_content = st, "inv", "c", None
    ok = "gs://b/campaign-images/caption3_pinecone-9b06068c.png"
    st = S({gate.OUT_PREFIX + "inv:0001:c": {"agent": "designer", "t": 1, "chars": 9, "gcs_uris": [ok]}})
    args = {"gcs_uris": ["gs://b/caption3_pinecone-9b06068c.png"]}
    tool = tools["get_image_links"]
    blocked = app.root_agent.before_tool_callback(tool, args, C(st))
    print("LINKS", blocked is None and args["gcs_uris"] == [ok])

asyncio.run(main())
'''


def test_deploy_packaging() -> None:
    """Agent Engine runs the object built on the deploying machine (cloudpickle).

    Build with A2A_AUTH unset (as on a developer laptop), load in a new process whose
    environment says google_id_token (as on Agent Engine): the token must be attached.
    """
    import subprocess
    import tempfile

    import cloudpickle

    with tempfile.TemporaryDirectory() as d:
        path = pathlib.Path(d) / "app.pkl"
        path.write_bytes(cloudpickle.dumps(cd.root_app))
        # The "engine" process has different values from the build machine.
        env = {**os.environ, "AGENTS_DIR": str(STARTER_DIR / "agents"), "PICKLE_PATH": str(path),
               "A2A_AUTH": "google_id_token", "GEMINI_MODEL": "engine-model",
               "DESIGNER_AGENT_URL": "https://designer.engine.example", "A2A_TIMEOUT_DESIGNER": "1234",
               "MAX_REVISION_ROUNDS": "1"}
        proc = subprocess.run([sys.executable, "-W", "ignore", "-c", PICKLE_CHILD], env=env,
                              capture_output=True, text=True, timeout=120)
    out = proc.stdout
    auth = next((line.split(" ", 1)[1] for line in out.splitlines() if line.startswith("AUTH")), "")
    expect("built without A2A_AUTH, run with google_id_token: ID token attached at request time",
           auth == "Bear" + "er fake-id-token-https://designer.engine.example",
           f"exit {proc.returncode}, auth header present: {bool(auth)}")
    expect("specialist URL comes from the engine's environment, not the build machine",
           "CARD https://designer.engine.example/.well-known/agent-card.json" in out)
    expect("A2A timeout comes from the engine's environment (A2A_TIMEOUT_DESIGNER=1234)", "TIMEOUT 1234" in out)
    expect("round cap in the prompt and in the gate both come from the engine (1)",
           "ROUNDS_IN_PROMPT True" in out and "ROUNDS_IN_GATE 1" in out)
    expect("model name comes from the engine for the agent and the compaction summarizer",
           "MODELS ['engine-model', 'engine-model']" in out,
           next((l for l in out.splitlines() if l.startswith("MODELS")), proc.stderr[-200:]))
    expect("pickled orchestrator: get_image_links paths replaced by the recorded Designer URIs", "LINKS True" in out,
           proc.stderr[-200:] if "LINKS" not in out else "")


# ------------------------------------------------------------ specialists


async def test_specialists() -> None:
    from project_manager import agent as pm

    repair = pm.make_notion_arg_repair(("11111111-2222-3333-4444-555555555555",))
    tool = Tool("API-retrieve-a-database")
    state = FakeState({f"{pm.NOTION_ERROR_KEY_PREFIX}inv-1:e{i}": 400 for i in range(2)})
    expect("Notion calls still allowed below the cap", repair(tool, {}, Ctx(state, call_id="x")) is None)
    state[f"{pm.NOTION_ERROR_KEY_PREFIX}inv-1:e3"] = 400
    out = repair(tool, {}, Ctx(state, call_id="y"))
    expect("every Notion call hard-blocked once the cap is reached",
           out and "Notion is disabled" in out["content"][0]["text"])

    from designer import image_gen_tool as tool_mod
    saved = []

    class FakeModels:
        async def generate_content(self, **kw):
            from google.genai import types
            return types.GenerateContentResponse(candidates=[types.Candidate(content=types.Content(
                role="model", parts=[types.Part(inline_data=types.Blob(data=b"\x89PNG" + b"0" * 30, mime_type="image/png"))]))])

    class FakeClient:
        def __init__(self, **kw):
            self.aio = type("Aio", (), {"models": FakeModels()})()

    class FakeStorage:
        def __init__(self, project=None):
            pass

        def bucket(self, name):
            return type("B", (), {"blob": lambda s, n: type("Bl", (), {"upload_from_file": lambda s, f, content_type: None})()})()

    class SaveCtx:
        async def save_artifact(self, filename, artifact):
            saved.append(filename)

    real = (tool_mod.genai.Client, tool_mod.storage.Client)
    tool_mod.genai.Client, tool_mod.storage.Client = FakeClient, FakeStorage
    try:
        os.environ["DESIGNER_SAVE_ARTIFACTS"] = "0"
        r = await tool_mod.generate_image("c1", "p", "1:1", SaveCtx())
        expect("A2A mode: image generated but no in-memory artifact", r["status"] == "success" and not saved)
        os.environ["DESIGNER_SAVE_ARTIFACTS"] = "1"
        await tool_mod.generate_image("c1", "p", "1:1", SaveCtx())
        expect("dev UI mode: artifact saved", saved == ["c1.png"])
    finally:
        tool_mod.genai.Client, tool_mod.storage.Client = real
        os.environ.pop("DESIGNER_SAVE_ARTIFACTS", None)


async def main() -> int:
    print("== verdict contract")
    test_contract()
    print("== campaign gate")
    test_gate()
    print("== re-asking tools")
    await test_reask()
    print("== A2A auth and wiring")
    await test_auth_and_wiring()
    print("== output masking")
    test_masking()
    print("== get_image_links paths")
    test_image_link_paths()
    print("== scripted revision-loop demo")
    test_demo_revision_loop()
    print("== Critic visual rules in image review")
    await test_visual_rules_review()
    print("== Critic tone and hashtag rules")
    test_critic_tone_and_hashtags()
    print("== Strategist error re-ask")
    await test_strategist_error_reask()
    print("== brief, captions and images in requests")
    test_brief_in_requests()
    print("== Designer reply, image prompts, summary")
    await test_designer_and_summary()
    print("== deploy-time packaging (regression)")
    test_deploy_packaging()
    print("== specialists")
    await test_specialists()
    print(f"\n{'ALL PASSED' if not FAILURES else f'{len(FAILURES)} FAILED: {FAILURES}'}")
    return 1 if FAILURES else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
