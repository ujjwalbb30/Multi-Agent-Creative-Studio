"""The orchestrator's quality gate: order, revision rounds, re-asks and the PM gate.

The Creative Director is an LLM that calls the specialists as A2A agent-tools. These
callbacks make the parts that must not depend on the model's judgement deterministic:

- Order: Copywriter needs research, Designer needs captions, Critic needs the work.
- Quality gate: the Critic's verdict is parsed with verdict_contract (fails closed).
  The Project Manager is called only if the latest verdict approves the CURRENT
  captions and images; any Copywriter or Designer run after a verdict voids it.
- Revisions: only after a NEEDS_REVISION verdict, only for the part that needs it,
  at most MAX_REVISION_ROUNDS rounds; the Critic's feedback is appended verbatim.
- Image budget: at most 1 + MAX_REVISION_ROUNDS Designer calls per campaign.
- Re-asks: the Strategist once if its research is ungrounded; the Critic once if its
  verdict is unparseable or reports [REVIEW_ERROR].
- A cap on the orchestrator's own model calls per run.

State is stored under one key per call (ADK runs parallel tool calls with separate
copies of the state) and scoped to the current invocation.
"""

import asyncio
import logging
import os
import re
import time
from typing import Any, Callable, Optional

import httpx
from google.adk.agents.callback_context import CallbackContext
from google.adk.agents.remote_a2a_agent import RemoteA2aAgent
from a2a.utils.constants import AGENT_CARD_WELL_KNOWN_PATH as AGENT_CARD_PATH
from google.adk.models import Gemini, LlmRequest, LlmResponse
from google.adk.tools import BaseTool, ToolContext
from google.adk.tools.agent_tool import AgentTool
from google.genai import types

try:
    from . import verdict_contract
except ImportError:
    import verdict_contract

logger = logging.getLogger("ai_creative_studio.creative_director.gate")

STRATEGIST, COPYWRITER, DESIGNER, CRITIC, PM = (
    "brand_strategist", "copywriter", "designer", "critic", "project_manager")
SPECIALISTS = (STRATEGIST, COPYWRITER, DESIGNER, CRITIC, PM)

OUT_PREFIX = "cd_out:"
CALL_PREFIX = "cd_call:"
REASK_PREFIX = "cd_reask:"
LLM_CALLS_PREFIX = "cd_llm_calls:"
GATE_MARK = "BLOCKED by the campaign gate"
SUMMARY_TEXT_CHARS = 8000  # kept per output so the final summary can be assembled in code
UNGROUNDED_MARKS = ("No Google Search results were used", "Research failed (")
GCS_URI_RE = re.compile(r"gs://[a-z0-9][a-z0-9._-]*/[^\s)\]\"'`,;*]+")

DESIGN_CONSTRAINTS = (
    "DESIGN CONSTRAINTS: no real logos, trademarks or brand names other than the campaign's own "
    "brand; avoid visible text and visible hands where possible; call generate_image for all "
    "captions in a single response."
)


BRIEF_KEY = "cd_campaign_brief"  # session-level: survives a later "yes, continue" turn
BRIEF_MARK = "CAMPAIGN BRIEF (verbatim from the user"
CAPTIONS_MARK = "CAPTIONS TO REVIEW (verbatim"
IMAGES_MARK = "IMAGES TO REVIEW (current version"


def _user_text(ctx) -> str:
    content = getattr(ctx, "user_content", None)
    if not content or not content.parts:
        return ""
    return "".join(p.text for p in content.parts if getattr(p, "text", None)).strip()


def campaign_brief(ctx) -> str:
    """The user's original campaign brief: stored when the campaign starts (first Strategist call)."""
    return ctx.state.get(BRIEF_KEY) or _user_text(ctx)


def brief_blocks(ctx, name: str) -> str:
    """Verbatim context the gate appends to a creative specialist's request.

    The orchestrator model writes the specialists' requests; in M6 it passed the Critic one-line
    caption summaries and only sometimes the brief's rules. Appending the brief, and for the
    Critic the exact captions and current images, makes that independent of the model.
    """
    out = ""
    brief = campaign_brief(ctx)
    if brief:
        rule = ("check every caption against each of its rules" if name == CRITIC
                else "follow every rule in it")
        out += f"\n\n{BRIEF_MARK}; {rule}):\n{brief}"
    if name == CRITIC:
        copy = [o for o in outputs(ctx, COPYWRITER) if o.get("chars")]
        if copy:
            out += f"\n\n{CAPTIONS_MARK}, latest Copywriter version):\n{copy[-1].get('text', '')}"
        design = [o for o in outputs(ctx, DESIGNER) if o.get("gcs_uris")]
        if design:
            out += (f"\n\n{IMAGES_MARK}; review exactly these):\n"
                    + "\n".join(f"- {u}" for u in design[-1]["gcs_uris"]))
    return out


def max_revision_rounds() -> int:
    return int(os.getenv("MAX_REVISION_ROUNDS", "2"))


def max_llm_calls() -> int:
    return int(os.getenv("MAX_ORCHESTRATOR_LLM_CALLS", "60"))


# ---------------------------------------------------------------- state history


def _key(prefix: str, ctx, extra: str = "") -> str:
    return f"{prefix}{ctx.invocation_id}:{time.time_ns():020d}:{getattr(ctx, 'function_call_id', '') or ''}{extra}"


def _history(ctx, prefix: str) -> list[dict]:
    run = f"{prefix}{ctx.invocation_id}:"
    items = [(k, v) for k, v in ctx.state.to_dict().items() if k.startswith(run) and v]
    return [v for _, v in sorted(items)]


def outputs(ctx, agent: Optional[str] = None) -> list[dict]:
    return [o for o in _history(ctx, OUT_PREFIX) if agent is None or o["agent"] == agent]


def attempts(ctx, agent: Optional[str] = None) -> list[dict]:
    return [a for a in _history(ctx, CALL_PREFIX) if agent is None or a["agent"] == agent]


def versions(ctx) -> tuple[int, int]:
    """(caption version, image version): how many non-empty Copywriter / Designer outputs exist.

    An empty reply is not a new version: a Designer reply with no gs:// images does not
    replace the images the Critic reviewed.
    """
    return (len([o for o in outputs(ctx, COPYWRITER) if o.get("chars")]),
            len([o for o in outputs(ctx, DESIGNER) if o.get("gcs_uris")]))


def designer_reasks(ctx) -> int:
    return len([r for r in _history(ctx, REASK_PREFIX) if r.get("agent") == DESIGNER and not r.get("final")])


def designer_runs_left(ctx) -> int:
    """Image budget: Designer calls plus Designer re-asks, at most 1 + MAX_REVISION_ROUNDS."""
    return 1 + max_revision_rounds() - len(attempts(ctx, DESIGNER)) - designer_reasks(ctx)


def verdicts(ctx) -> list[dict]:
    return outputs(ctx, CRITIC)


def latest_verdict(ctx) -> Optional[dict]:
    v = verdicts(ctx)
    return v[-1] if v else None


def rounds_used(ctx) -> int:
    """Verdicts that were followed by at least one revision (Copywriter or Designer)."""
    revs = verdicts(ctx)
    used = 0
    for i, v in enumerate(revs):
        end = revs[i + 1]["t"] if i + 1 < len(revs) else float("inf")
        if any(v["t"] < o["t"] < end for o in outputs(ctx) if o["agent"] in (COPYWRITER, DESIGNER)):
            used += 1
    return used


def pm_gate(ctx) -> tuple[bool, str]:
    """Whether the Project Manager may run, and why not."""
    v = latest_verdict(ctx)
    if v is None:
        return False, "no Critic verdict yet; the Critic must review the campaign first"
    if v["verdict"] is None:
        return False, "the latest Critic verdict could not be parsed; stop and report it"
    if (v["copy_v"], v["design_v"]) != versions(ctx):
        return False, ("the Copywriter or Designer ran after the latest verdict, so that verdict no "
                       "longer covers the current captions and images; the Critic must review again")
    if not v["verdict"]["approved"]:
        return False, "the latest Critic verdict is not APPROVED"
    return True, ""


# ---------------------------------------------------------------- callbacks


def _blocked(reason: str) -> dict:
    logger.warning("Campaign gate blocked a call: %s", reason)
    return {"gate": "blocked", "result": f"{GATE_MARK}: {reason}"}


def _revision_block(verdict: dict, agent: str, round_no: int) -> str:
    v = verdict["verdict"]
    if agent == DESIGNER:
        feedback = f"Issues: {v['visuals_issues']}\nSuggestions: {v['visuals_suggestions']}"
        score = v["visuals_score"]
    else:
        feedback = f"Issues: {v['posts_issues']}\nSuggestions: {v['posts_suggestions']}"
        score = v["posts_score"]
    block = (f"\n\nREVISION (round {round_no} of {max_revision_rounds()}). CRITIC FEEDBACK, verbatim "
             f"(score {score}/10, NEEDS_REVISION):\n{feedback}\nPriority: {v['priority']}")
    return block + (f"\n{DESIGN_CONSTRAINTS}" if agent == DESIGNER else "")


IMAGE_LINKS_TOOL = "get_image_links"


def recorded_image_uris(ctx) -> list[str]:
    """gs:// URIs from the Designer's latest reply that listed images (the current image version)."""
    design = [o for o in outputs(ctx, DESIGNER) if o.get("gcs_uris")]
    return list(design[-1]["gcs_uris"]) if design else []


def fill_image_link_paths(args: dict[str, Any], ctx) -> None:
    """get_image_links signs whatever paths it gets; use the Designer's recorded URIs instead.

    In M6 attempt 10 the orchestrator model dropped `campaign-images/` from one URI when calling
    get_image_links, so that signed link (also sent to the PM and Notion) pointed at no object.
    With no recorded Designer output the model's list is left as it is.
    """
    recorded = recorded_image_uris(ctx)
    if not recorded:
        return
    given = list(args.get("gcs_uris") or [])
    if given != recorded:
        logger.warning("get_image_links: replaced %d model-supplied path(s) with %d recorded Designer URI(s)",
                       len(given), len(recorded))
    args["gcs_uris"] = recorded


def gate_before_tool(tool: BaseTool, args: dict[str, Any], tool_context: ToolContext) -> Optional[dict]:
    name = tool.name
    if name == IMAGE_LINKS_TOOL:
        fill_image_link_paths(args, tool_context)
        return None
    if name not in SPECIALISTS:
        return None
    ctx = tool_context
    done = {a: len(outputs(ctx, a)) for a in SPECIALISTS}
    tried = {a: len(attempts(ctx, a)) for a in SPECIALISTS}
    pending = {a: max(0, tried[a] - done[a]) for a in SPECIALISTS}  # calls without an output yet
    v = latest_verdict(ctx)

    if name == STRATEGIST and tried[STRATEGIST] >= 2:
        return _blocked("the Brand Strategist has already been called twice in this campaign")
    if name == STRATEGIST and not tried[STRATEGIST] and _user_text(ctx):
        ctx.state[BRIEF_KEY] = _user_text(ctx)  # a new campaign starts here
    if name == COPYWRITER and not done[STRATEGIST]:
        return _blocked("the Copywriter needs the Brand Strategist's research first")
    if name == COPYWRITER and not [o for o in outputs(ctx, STRATEGIST) if not o.get("error")]:
        return _blocked("the Brand Strategist returned an error, so there is no research; stop and tell "
                        "the user that research failed and the campaign can be run again")
    if name == DESIGNER and not done[COPYWRITER]:
        return _blocked("the Designer needs the Copywriter's captions first")
    if name == CRITIC:
        if tried[CRITIC] >= 2 + max_revision_rounds():
            return _blocked("the Critic has been called the maximum number of times for this campaign")
        if not done[COPYWRITER]:
            return _blocked("the Critic needs the captions first")
        if pending[COPYWRITER] or pending[DESIGNER]:
            return _blocked("wait for the Copywriter / Designer to finish before the Critic reviews")
        if v is not None and (v["copy_v"], v["design_v"]) == versions(ctx) and v["verdict"] is not None:
            return _blocked("the current captions and images were already reviewed; act on that verdict")
    if name == PM:
        ok, reason = pm_gate(ctx)
        if not ok:
            return _blocked(f"the Project Manager only plans an approved campaign: {reason}. Do not "
                            "call the Project Manager; present the campaign as NOT APPROVED if no "
                            "revision is allowed")
        if tried[PM] >= 2:
            return _blocked("the Project Manager has already been called twice")

    if name in (COPYWRITER, DESIGNER):
        if name == DESIGNER and designer_runs_left(ctx) <= 0:
            return _blocked(f"image budget reached: at most {1 + max_revision_rounds()} Designer runs "
                            "per campaign")
        if v is None:
            if tried[name] >= 2:
                return _blocked(f"the {name} has already been called twice before any review")
        else:
            if v["verdict"] is None:
                return _blocked("the latest Critic verdict could not be parsed; do not revise, stop and report")
            verdict = v["verdict"]
            if verdict["review_error"]:
                return _blocked("the Critic's image review failed ([REVIEW_ERROR]); this is not a quality "
                                "problem, so do not regenerate; report it")
            if verdict["approved"] and (v["copy_v"], v["design_v"]) == versions(ctx):
                return _blocked("the Critic approved the current work; proceed to the Project Manager")
            needs = verdict["posts_status"] if name == COPYWRITER else verdict["visuals_status"]
            if needs != "NEEDS_REVISION":
                return _blocked(f"the Critic did not ask for a {name} revision")
            if any(o["t"] > v["t"] for o in outputs(ctx, name)) or pending[name]:
                return _blocked(f"the {name} has already revised after the latest verdict; call the Critic")
            started = any(o["t"] > v["t"] for o in outputs(ctx) if o["agent"] in (COPYWRITER, DESIGNER))
            used = rounds_used(ctx)
            if not started and used >= max_revision_rounds():
                return _blocked(f"revision cap reached ({max_revision_rounds()} rounds) without approval. "
                                "Stop: present the campaign as NOT APPROVED with the last verdict, and do "
                                "not call the Project Manager")
            round_no = used if started else used + 1
            args["request"] = str(args.get("request", "")) + _revision_block(v, name, round_no)
        if name == DESIGNER and DESIGN_CONSTRAINTS not in str(args.get("request", "")):
            args["request"] = str(args.get("request", "")) + f"\n\n{DESIGN_CONSTRAINTS}"
    if name in (COPYWRITER, DESIGNER, CRITIC) and BRIEF_MARK not in str(args.get("request", "")):
        args["request"] = str(args.get("request", "")) + brief_blocks(ctx, name)

    ctx.state[_key(CALL_PREFIX, ctx)] = {"agent": name, "t": time.time_ns()}
    return None


def _text_of(tool_response) -> str:
    if isinstance(tool_response, str):
        return tool_response
    if isinstance(tool_response, dict):
        return str(tool_response.get("result", ""))
    return str(tool_response or "")


def gate_after_tool(tool: BaseTool, args: dict[str, Any], tool_context: ToolContext,
                    tool_response) -> Optional[dict]:
    if tool.name not in SPECIALISTS:
        return None
    if isinstance(tool_response, dict) and tool_response.get("gate") == "blocked":
        return None
    ctx = tool_context
    text = _text_of(tool_response)
    record = {"agent": tool.name, "t": time.time_ns(), "chars": len(text.strip()),
              "text": text[:SUMMARY_TEXT_CHARS],
              "gcs_uris": list(dict.fromkeys(u.rstrip(".") for u in GCS_URI_RE.findall(text)))}
    if tool.name == STRATEGIST:
        record["error"] = STRATEGIST_FAILED_MARK in text or is_error_reply(text)
    if tool.name == CRITIC:
        copy_v, design_v = versions(ctx)
        parsed = verdict_contract.parse(text)
        record |= {"copy_v": copy_v, "design_v": design_v,
                   "verdict": parsed.as_dict() if parsed else None}
    ctx.state[_key(OUT_PREFIX, ctx)] = record
    return None


def limit_llm_calls(callback_context: CallbackContext, llm_request: LlmRequest) -> Optional[LlmResponse]:
    key = f"{LLM_CALLS_PREFIX}{callback_context.invocation_id}"
    n = int(callback_context.state.get(key) or 0) + 1
    callback_context.state[key] = n
    if n > max_llm_calls():
        logger.warning("Orchestrator model-call limit reached (%s)", max_llm_calls())
        return LlmResponse(content=types.Content(role="model", parts=[types.Part(
            text=f"Stopped: the orchestrator reached its limit of {max_llm_calls()} model calls for this "
                 "campaign. The work so far is above; the campaign is not complete.")]))
    return None


# ---------------------------------------------------------------- re-asking tools


try:  # the text ADK's A2A server sends when the remote agent's event has an error_code
    from google.adk.a2a.converters.event_converter import DEFAULT_ERROR_MESSAGE as A2A_ERROR_TEXT
except ImportError:  # pragma: no cover
    A2A_ERROR_TEXT = "An error occurred during processing"
STRATEGIST_FAILED_MARK = "BRAND STRATEGIST FAILED"
STRATEGIST_FAILED_NOTE = (
    f"{STRATEGIST_FAILED_MARK}: the Brand Strategist returned an error again after one re-ask, so there "
    "is no research. Do not call the Copywriter or any other specialist. Tell the user that research "
    "failed with a model error (likely transient) and that they can run the campaign again.")
ERROR_REASK_MESSAGE = (
    "Your previous attempt ended with an error before producing research. Research again from the "
    "start: use at most 9 focused google_search calls in total (combine related questions into one "
    "query), then write the four research sections.")


def is_error_reply(text: str) -> bool:
    """An A2A error reply (ADK's default error text), an empty reply, or the Strategist's own failure text."""
    t = (text or "").strip()
    return not t or t.startswith(A2A_ERROR_TEXT) or t.startswith("⚠ Research failed (")


def strategist_needs_reask(text: str) -> Optional[str]:
    if any(m in text for m in UNGROUNDED_MARKS):
        return ("Your previous answer was not grounded in Google Search results. Before answering, call "
                "the google_search tool for each research area (audience, competitors, trends). Your answer "
                "must be based on those Google Search results, not on memory.")
    return None


def designer_needs_reask(text: str) -> Optional[str]:
    if not GCS_URI_RE.search(text or ""):
        return ("Your previous reply did not list any generated images. Generate one image per caption "
                "with generate_image and list every concept with its gs:// URI.")
    return None


def designer_reask_allowed(tool_context: ToolContext) -> bool:
    """Re-asking the Designer generates images, so it must fit the image budget."""
    return designer_runs_left(tool_context) > 0


def critic_needs_reask(text: str) -> Optional[str]:
    if verdict_contract.REVIEW_ERROR_TAG in text:
        return "An image review failed ([REVIEW_ERROR]). Call review_image again for every image."
    if verdict_contract.parse(text) is None:
        return ("Your previous verdict did not follow the required POSTS REVIEW / VISUALS REVIEW / "
                "OVERALL ASSESSMENT format exactly. Return the verdict in exactly that format.")
    return None


RESEARCH_UNVERIFIED_NOTE = (
    "RESEARCH UNVERIFIED (not an error): the Brand Strategist's research is still not grounded in "
    "Google Search results after a re-ask. Continue the campaign with this research: keep the ⚠ "
    "warning visible when you show it, do not ask the user, and say \"research unverified\" in the "
    "final summary.")


def strategist_final_note(reason: str) -> str:
    return RESEARCH_UNVERIFIED_NOTE


def default_final_note(reason: str) -> str:
    return f"ORCHESTRATOR NOTE: this answer still fails the check after the re-ask(s): {reason[:120]}"


class ReaskingAgentTool(AgentTool):
    """An AgentTool that re-asks its agent when the answer fails a check.

    If the answer still fails after max_reasks, final_note decides what the orchestrator
    is told: the Critic's default note is treated as a failure (stop and report); the
    Strategist's note says to continue with the research marked unverified.
    """

    def __init__(self, agent, needs_reask: Callable[[str], Optional[str]], max_reasks: int = 1,
                 final_note: Callable[[str], str] = default_final_note,
                 allow_reask: Callable[[ToolContext], bool] = lambda ctx: True,
                 reask_on_error: bool = False, **kwargs):
        super().__init__(agent=agent, **kwargs)
        self._reask_on_error = reask_on_error
        self._needs_reask = needs_reask
        self._max_reasks = max_reasks
        self._final_note = final_note
        self._allow_reask = allow_reask

    async def run_async(self, *, args: dict[str, Any], tool_context: ToolContext) -> Any:
        result = await super().run_async(args=args, tool_context=tool_context)
        reasks_left = self._max_reasks
        if self._reask_on_error and is_error_reply(_text_of(result)):
            # One re-ask on an error reply (e.g. TOO_MANY_TOOL_CALLS, seen intermittently); it uses
            # one of the agent's re-asks, so the worst case number of calls does not grow.
            logger.warning("Re-asking %s once after an error reply", self.name)
            tool_context.state[_key(REASK_PREFIX, tool_context)] = {
                "agent": self.name, "reason": "error reply", "error": True}
            result = await super().run_async(args=dict(
                args, request=f"{args.get('request', '')}\n\nNOTE FROM THE CREATIVE DIRECTOR: {ERROR_REASK_MESSAGE}"),
                tool_context=tool_context)
            reasks_left -= 1
            if is_error_reply(_text_of(result)):
                tool_context.state[_key(REASK_PREFIX, tool_context, ":final")] = {
                    "agent": self.name, "final": True, "error": True, "reason": "error reply after re-ask"}
                return f"{_text_of(result)}\n\n{STRATEGIST_FAILED_NOTE}"
        for attempt in range(reasks_left):
            reason = self._needs_reask(_text_of(result))
            if not reason or not self._allow_reask(tool_context):
                break
            logger.warning("Re-asking %s (%s/%s): %s", self.name, attempt + 1, self._max_reasks, reason[:80])
            tool_context.state[_key(REASK_PREFIX, tool_context)] = {"agent": self.name, "reason": reason[:120]}
            retry_args = dict(args, request=f"{args.get('request', '')}\n\nNOTE FROM THE CREATIVE DIRECTOR: {reason}")
            result = await super().run_async(args=retry_args, tool_context=tool_context)
        reason = self._needs_reask(_text_of(result))
        if reason:
            tool_context.state[_key(REASK_PREFIX, tool_context, ":final")] = {
                "agent": self.name, "final": True, "reason": reason[:120]}
            result = f"{_text_of(result)}\n\n{self._final_note(reason)}"
        return result


# ---------------------------------------------------------------- A2A HTTP clients


class GoogleIdTokenAuth(httpx.Auth):
    """Adds a Google ID token for the service URL (Cloud Run IAM auth)."""

    def __init__(self, audience: str):
        self._audience = audience
        self._token: Optional[str] = None
        self._expires = 0.0

    def _fetch(self) -> str:
        import google.auth.transport.requests
        import google.oauth2.id_token

        return google.oauth2.id_token.fetch_id_token(google.auth.transport.requests.Request(), self._audience)

    async def async_auth_flow(self, request: httpx.Request):
        if not self._token or time.time() > self._expires:
            self._token = await asyncio.to_thread(self._fetch)
            self._expires = time.time() + 45 * 60  # ID tokens last 60 minutes
        request.headers["Authorization"] = "Bear" + "er " + self._token
        yield request


def a2a_http_client(base_url: str, timeout: float) -> Optional[httpx.AsyncClient]:
    """An httpx client for one specialist; ID-token auth when A2A_AUTH=google_id_token.

    Called at REQUEST time (see AuthenticatedRemoteA2aAgent), never at import: Agent
    Engine packages the agent object built on the deploying machine, so anything decided
    at import time would use the deployer's environment, not the engine's.
    """
    mode = os.getenv("A2A_AUTH", "none")
    if mode == "none":
        return None
    if mode != "google_id_token":
        raise RuntimeError(f"Unknown A2A_AUTH={mode!r}; use 'none' or 'google_id_token'")
    return httpx.AsyncClient(timeout=httpx.Timeout(timeout), auth=GoogleIdTokenAuth(base_url.rstrip("/")))


class AuthenticatedRemoteA2aAgent(RemoteA2aAgent):
    """RemoteA2aAgent that reads its settings from the environment at request time.

    Agent Engine runs the object built (and cloudpickled) on the deploying machine. In
    M6 the first deployed run failed with 403s because auth was decided at build time,
    where A2A_AUTH was unset. So before the first request this agent re-reads:
    - its URL (url_env, e.g. DESIGNER_AGENT_URL) -> the agent-card URL
    - A2A_TIMEOUT_<NAME> -> the HTTP timeout
    - A2A_AUTH -> ID-token auth, audience = the specialist's base URL
    """

    url_env: Optional[str] = None

    def apply_runtime_settings(self) -> None:
        """Re-read URL and timeout from this process's environment (before the card is fetched)."""
        if self._is_resolved or self._agent_card:
            return
        url = (os.getenv(self.url_env) or "").strip() if self.url_env else ""
        if url:
            self._agent_card_source = f"{url.rstrip('/')}{AGENT_CARD_PATH}"
        timeout = os.getenv(f"A2A_TIMEOUT_{self.name.upper()}")
        if timeout:
            self._timeout = float(timeout)

    async def _ensure_resolved(self) -> None:
        self.apply_runtime_settings()
        await super()._ensure_resolved()

    async def _ensure_httpx_client(self) -> httpx.AsyncClient:
        if not self._httpx_client:
            audience = self._agent_card_source.split("/.well-known/")[0]
            client = a2a_http_client(audience, self._timeout)
            if client is not None:
                self._httpx_client = client
                self._httpx_client_needs_cleanup = True
        return await super()._ensure_httpx_client()


class RuntimeModelGemini(Gemini):
    """Gemini whose model name comes from GEMINI_MODEL at request time.

    The agent object is built on the deploying machine, so a model name read at import
    would be the deployer's; this uses the engine's own GEMINI_MODEL on every call.
    """

    async def generate_content_async(self, llm_request: LlmRequest, stream: bool = False):
        llm_request.model = os.getenv("GEMINI_MODEL") or llm_request.model
        async for response in super().generate_content_async(llm_request, stream=stream):
            yield response


# ---------------------------------------------------------------- final summary

SUMMARY_SECTIONS = [  # (heading the prompt asks for, agent whose latest output fills it)
    ("## Research", STRATEGIST),
    ("## Captions", COPYWRITER),
    ("## Visuals", DESIGNER),
    ("## Critic Review", CRITIC),
    ("## Timeline", PM),
]
LAST_TEXT_KEY = "cd_last_text:"


def remember_final_text(callback_context: CallbackContext, llm_response: LlmResponse) -> Optional[LlmResponse]:
    """Keeps the orchestrator's last text answer (the final summary) for ensure_summary_sections."""
    content = llm_response.content
    if llm_response.partial or not content or not content.parts or any(p.function_call for p in content.parts):
        return None
    text = "".join(p.text for p in content.parts if p.text and not p.thought)
    if text.strip():
        callback_context.state[f"{LAST_TEXT_KEY}{callback_context.invocation_id}"] = text
    return None


def ensure_summary_sections(callback_context: CallbackContext) -> Optional[types.Content]:
    """Adds any required summary section the model left out, from the recorded outputs."""
    if not outputs(callback_context):
        return None  # not a campaign run (e.g. a simple question)
    final = callback_context.state.get(f"{LAST_TEXT_KEY}{callback_context.invocation_id}") or ""
    missing = [(h, a) for h, a in SUMMARY_SECTIONS if h.lower() not in final.lower()]
    if not missing:
        return None
    parts = ["The following sections were assembled from the specialists' outputs:"]
    for heading, agent in missing:
        latest = (outputs(callback_context, agent) or [None])[-1]
        if agent == PM and not latest:
            ok, reason = pm_gate(callback_context)
            body = "No timeline: the campaign was not approved, so the Project Manager was not called." if not ok else "Not run."
        elif agent == DESIGNER and latest:
            uris = [u for o in outputs(callback_context, DESIGNER) for u in o.get("gcs_uris", [])]
            body = "\n".join(f"- {u}" for u in uris) or "No images."
        else:
            body = (latest or {}).get("text") or "Not run."
        parts.append(f"{heading}\n{body}")
    logger.warning("Final summary missing %s; assembled in code", [h for h, _ in missing])
    return types.Content(role="model", parts=[types.Part(text="\n\n".join(parts))])
