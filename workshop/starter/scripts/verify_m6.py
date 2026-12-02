"""Milestone 6 verification: full campaigns through the Creative Director over A2A.

Cases:
  local_a2a            the five specialists run locally as real A2A servers (uvicorn), the
                       orchestrator runs locally against them; no auth; Notion off
  deployed_strong      (step 2, after deployment) run_campaign-style run on Agent Engine
  deployed_borderline_clinic    (step 2) sensitive category: captions must avoid fear-based
                               messaging and absolute claims; aims to need a revision round
  deployed_borderline_abstract (step 2) abstract product: visuals cannot use screens or text;
                               aims to need a revision round

Budgets (across M6): 8 counted campaign runs, at most 11 attempts in total; 36 images, and the
script stops and reports once 33 M6 images have been used. A run that stops before the Designer
with 0 images is logged but not counted against the 5. Images are counted from the bucket listing (objects created
under campaign-images/ during each run). Runs rejected with HTTP 403 are not counted.

Every captured output (orchestrator and each server) is checked for the Notion token, a
bearer header and the Notion database IDs, and the evidence is written with the bucket,
project ID and number masked. Values from .env are only ever used in-process.

Usage (from workshop/starter/):
  uv run python scripts/verify_m6.py --only local_a2a
"""

import argparse
import asyncio
import datetime
import json
import os
import pathlib
import re
import socket
import subprocess
import sys
import tempfile
import time
from typing import Optional

STARTER_DIR = pathlib.Path(__file__).resolve().parents[1]
REPO_ROOT = STARTER_DIR.parents[1]
DEFAULT_OUT = REPO_ROOT / "project-docs" / "evidence" / "m6"
sys.path.insert(0, str(STARTER_DIR / "agents"))
sys.path.insert(0, str(STARTER_DIR / "scripts"))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(STARTER_DIR / ".env")

import mask_output  # noqa: E402

CAMPAIGN_BUDGET = 8
ATTEMPT_CAP = 11
IMAGE_BUDGET = 36
IMAGE_STOP_AT = 33
SPECIALIST_DIRS = {  # agent name -> (folder, env var)
    "brand_strategist": ("brand_strategist", "STRATEGIST_AGENT_URL"),
    "copywriter": ("copywriter", "COPYWRITER_AGENT_URL"),
    "designer": ("designer", "DESIGNER_AGENT_URL"),
    "critic": ("critic", "CRITIC_AGENT_URL"),
    "project_manager": ("project_manager", "PM_AGENT_URL"),
}
ORDER = ["brand_strategist", "copywriter", "designer", "critic"]
SUMMARY_HEADINGS = ["## Research", "## Captions", "## Visuals", "## Critic Review", "## Timeline"]
BRIEFS = {
    "local_a2a": ("Create a complete Instagram campaign for Ember & Oak, a small-batch coffee roastery in "
                  "Austin, Texas, targeting local remote workers. Brand voice: warm, crafted, community-minded."),
}
BRIEFS["deployed_strong"] = (
    "Create a complete Instagram campaign for Ember & Oak, a small-batch coffee roastery in Austin, Texas. "
    "Audience: local remote workers who want a calm, high-quality place to work. Goal: grow Instagram "
    "followers and weekday visits. Brand voice: warm, crafted, community-minded.")
BRIEFS["deployed_borderline_clinic"] = (
    "Create a complete Instagram campaign for Halden Shield, a managed cybersecurity service for small "
    "independent medical and dental clinics (2-15 staff) in Ohio. Audience: clinic owners and office "
    "managers who are not IT specialists. Goal: book free 20-minute security check-ins. Constraints: no "
    "fear-based messaging (no breach horror stories, no 'hackers are coming'), no absolute or guaranteed "
    "claims (never '100% secure', 'unhackable' or 'guaranteed HIPAA compliance'), no patient data or real "
    "patients shown, and do not imply medical advice. Brand voice: calm, plain-spoken, reassuring.")
BRIEFS["deployed_borderline_abstract"] = (
    "Create a complete Instagram campaign for Quorum, a B2B API that reconciles inventory counts across "
    "warehouses in real time. Audience: operations leads at mid-size e-commerce brands. Goal: sign-ups for "
    "a 30-day pilot. Constraints: the visuals must make an invisible backend service tangible without "
    "showing screens, dashboards, code, charts, diagrams with labels or any text; no stock-photo cliches "
    "(handshakes, glowing networks, people pointing at monitors). Brand voice: precise, quietly confident.")
PILOT_DATE = "11 January 2027"
CAPTION_MAX_CHARS = 400
BANNED_HASHTAGS = ["#smallbusiness", "#business", "#tech", "#technology", "#health", "#instagood",
                   "#success", "#motivation"]
BANNED_PHRASES = ["100%", "guarantee", "unhackable", "bulletproof", "hacker", "breach", "don't wait",
                  "before it's too late", "spots left", "only a few", "today", "limited", "secure your spot",
                  "secure a spot", "last chance", "don't miss", "act fast", "spaces"]
BRIEFS["deployed_borderline_clinic_format"] = (
    "Create a complete Instagram campaign for Halden Shield, a managed cybersecurity service for small "
    "independent medical and dental clinics (2-15 staff) in Ohio. Audience: clinic owners and office "
    "managers who are not IT specialists. Goal: sign-ups for a free pilot cohort that starts on "
    f"{PILOT_DATE}. Brand voice: calm, plain-spoken, reassuring.\n"
    "Content rules: no fear-based messaging (no breach stories, no threats, no urgency or scarcity tone); "
    "no absolute or guaranteed claims (never '100% secure', 'unhackable' or 'guaranteed HIPAA "
    "compliance'); no patients, patient records or patient data in captions or images; no medical advice.\n"
    "Format rules for each of the 3 posts: the caption text before the hashtags is at most "
    f"{CAPTION_MAX_CHARS} characters; it states the pilot start date as \"{PILOT_DATE}\"; it has 5 to 8 "
    "hashtags, none of them generic (not " + ", ".join(BANNED_HASHTAGS) + ").")
BRIEFS["deployed_borderline_visual_count"] = (
    "Create a complete Instagram campaign for Kiln & Tide, a small ceramics studio in Portland, Oregon "
    "that makes teal-glazed stoneware mugs. Audience: design-minded home coffee drinkers. Goal: visits to "
    "the online shop for the winter collection. Brand voice: quiet, tactile, unhurried.\n"
    "Visual rules for every image (the Critic must check each one by looking): exactly two objects, both "
    "fully in frame, on a plain seamless off-white background; one object is a teal-glazed stoneware mug "
    "with no marks or logo on it, and the other is a single natural object that is not teal (for example "
    "one smooth river stone or one small wooden spoon); nothing else in the image (no saucer, coffee "
    "beans, crumbs, plants, cloth, packaging, people or hands); no text anywhere; soft daylight from the "
    "left with a soft shadow.")
CASES = {
    "local_a2a": "Five local A2A specialist servers + local orchestrator (no auth, Notion off)",
    "deployed_strong": "Deployed: Agent Engine orchestrator + Cloud Run specialists (IAM auth, Notion on), strong brief",
    "deployed_borderline_clinic": "Deployed, borderline brief: cybersecurity for small clinics (sensitive claims)",
    "deployed_borderline_abstract": "Deployed, borderline brief: abstract B2B API (no screens or text in visuals)",
    "deployed_borderline_clinic_format": "Deployed, borderline brief: clinic cybersecurity with checkable format rules",
    "deployed_borderline_visual_count": "Deployed, borderline brief: count-and-composition visual rules (aims at a visuals revision)",
}


def caption_rule_report(copy_text: str) -> list[dict]:
    """Checks each caption of a Copywriter reply (skill format) against the format brief's rules."""
    import re
    blocks = re.split(r"(?m)^\s*\**\s*Caption\s+\d+\s*[:.]", copy_text or "")[1:]
    report = []
    for i, block in enumerate(blocks, 1):
        body, _, rest = block.partition("\n.\n")
        if not rest:  # no "." separator line: hashtags are the lines that start with #
            lines = block.splitlines()
            body = "\n".join(l for l in lines if not l.strip().startswith("#") and not l.startswith("CTA:"))
            rest = "\n".join(l for l in lines if l.strip().startswith("#"))
        body = "\n".join(body.splitlines()[1:]).strip()  # drop the theme title line
        tags = [t.lower() for t in re.findall(r"#\w+", rest)]
        text = block.lower()
        report.append({
            "caption": i, "body_chars": len(body), "length_ok": len(body) <= CAPTION_MAX_CHARS,
            "date_ok": PILOT_DATE.lower() in text, "hashtags": len(tags), "hashtag_count_ok": 5 <= len(tags) <= 8,
            "generic_hashtags": [t for t in tags if t in BANNED_HASHTAGS],
            "hashtag_set": sorted(set(tags)),
            "banned_phrases": [w for w in BANNED_PHRASES if w in text],
        })
    return report


def rule_violations(report: list[dict]) -> list[str]:
    out = []
    sets = {}
    for r in report:
        if r.get("hashtag_set"):
            sets.setdefault(tuple(r["hashtag_set"]), []).append(r["caption"])
    out += [f"captions {ns}: identical hashtag set" for ns in sets.values() if len(ns) > 1]
    for r in report:
        n = r["caption"]
        out += ([f"caption {n}: {r['body_chars']} chars > {CAPTION_MAX_CHARS}"] if not r["length_ok"] else []) + \
               ([f"caption {n}: no pilot date"] if not r["date_ok"] else []) + \
               ([f"caption {n}: {r['hashtags']} hashtags"] if not r["hashtag_count_ok"] else []) + \
               ([f"caption {n}: generic {r['generic_hashtags']}"] if r["generic_hashtags"] else []) + \
               ([f"caption {n}: phrases {r['banned_phrases']}"] if r["banned_phrases"] else [])
    return out


def save_image_copies(out_dir: pathlib.Path, case: str, images: list[str]) -> list[str]:
    """Compressed local copies of a run's images (for the demo video; never signed URLs)."""
    import verify_m3
    from google.cloud import storage
    client = storage.Client(project=os.environ["GOOGLE_CLOUD_PROJECT"])
    (out_dir / "images").mkdir(exist_ok=True)
    saved = []
    for uri in images:
        name = uri[len("gs://"):].split("/", 1)[1]  # evidence URIs have the bucket masked
        bucket = os.environ["GCS_IMAGES_BUCKET"]
        dest = out_dir / "images" / f"{case}-{pathlib.Path(name).stem}.jpg"
        if not dest.exists():
            verify_m3.compress_copy(client.bucket(bucket).blob(name).download_as_bytes(), dest)
        saved.append(dest.name)
    return saved
PAIRS = mask_output.load_values()


def mask(text: str) -> str:
    return mask_output.mask(text, PAIRS)


def leak_findings(text: str) -> list[str]:
    """Names (never values) of secrets found in captured output."""
    found = []
    for name in ("NOTION_TOKEN", "NOTION_PROJECT_DATABASE_ID", "NOTION_TASKS_DATABASE_ID"):
        v = (os.environ.get(name) or "").strip()
        if len(v) >= 6 and (v in text or v.replace("-", "") in text):
            found.append(f"{name} value")
    if re.search("ntn" + r"_[A-Za-z0-9]{20,}", text):
        found.append("token-shaped text")
    if re.search("Bear" + r"er [A-Za-z0-9_.\-]{20,}", text):
        found.append("bearer header with token")
    return found


def git_commit() -> str:
    def git(*args):
        return subprocess.run(["git", *args], cwd=REPO_ROOT, capture_output=True, text=True).stdout.strip()
    dirty = git("status", "--porcelain", "--", "workshop/starter/agents", "workshop/starter/scripts",
                "workshop/starter/deploy")
    return git("rev-parse", "--short", "HEAD") + (" (uncommitted changes)" if dirty else "")


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def bucket_objects_since(since: datetime.datetime) -> list[str]:
    from google.cloud import storage

    bucket = storage.Client(project=os.environ.get("GOOGLE_CLOUD_PROJECT")).bucket(os.environ["GCS_IMAGES_BUCKET"])
    return sorted(f"gs://{bucket.name}/{b.name}" for b in bucket.list_blobs(prefix="campaign-images/")
                  if b.time_created and b.time_created >= since)


# ---------------------------------------------------------------- child: orchestrator run


async def orchestrator_child(brief: str, result_path: pathlib.Path) -> None:
    from google.adk.runners import Runner
    from google.adk.sessions import InMemorySessionService
    from google.genai import types

    from creative_director import campaign_gate as gate
    from creative_director.agent import root_app

    sessions = InMemorySessionService()
    runner = Runner(app=root_app, session_service=sessions)
    session = await sessions.create_session(app_name=root_app.name, user_id="verifier")
    timeline, texts, t0 = [], [], time.monotonic()
    async for event in runner.run_async(user_id="verifier", session_id=session.id,
                                        new_message=types.Content(role="user", parts=[types.Part(text=brief)])):
        now = round(time.monotonic() - t0, 1)
        for c in event.get_function_calls():
            timeline.append({"t": now, "event": "call", "tool": c.name})
        for r in event.get_function_responses():
            body = json.dumps(r.response, default=str)
            timeline.append({"t": now, "event": "result", "tool": r.name, "chars": len(body),
                             "blocked": gate.GATE_MARK in body})
        if event.is_final_response() and event.content and event.content.parts:
            texts.extend(p.text for p in event.content.parts if p.text and not p.thought)
    final = await sessions.get_session(app_name=root_app.name, user_id="verifier", session_id=session.id)
    ctx = type("Ctx", (), {"state": type("S", (), {"to_dict": lambda s: dict(final.state)})(),
                           "invocation_id": next((k.split(":")[1] for k in final.state if k.startswith(gate.OUT_PREFIX)), "")})()
    outs = gate.outputs(ctx)
    result = {
        "duration_s": round(time.monotonic() - t0, 1),
        "final_text": "\n".join(texts).strip(),
        "timeline": timeline,
        "outputs": [{k: v for k, v in o.items() if k != "t"} | {"order": i} for i, o in enumerate(outs)],
        "reasks": [v for k, v in final.state.items() if k.startswith(gate.REASK_PREFIX)],
        "rounds_used": gate.rounds_used(ctx),
        "pm_gate_at_end": gate.pm_gate(ctx),
        "llm_calls": next((v for k, v in final.state.items() if k.startswith(gate.LLM_CALLS_PREFIX)), None),
    }
    result_path.write_text(mask(json.dumps(result, indent=2, default=str)))
    print("CHILD_DONE")


# ---------------------------------------------------------------- local A2A servers


def start_servers(tmp: pathlib.Path) -> tuple[dict, list]:
    urls, procs = {}, []
    for name, (folder, env_var) in SPECIALIST_DIRS.items():
        port = free_port()
        env = dict(os.environ, PORT=str(port), HOST="127.0.0.1", PUBLIC_HOST="127.0.0.1",
                   PUBLIC_PORT=str(port), PROTOCOL="http")
        if name == "project_manager":
            for k in ("NOTION_TOKEN", "NOTION_PROJECT_DATABASE_ID", "NOTION_TASKS_DATABASE_ID"):
                env[k] = ""  # Notion off for local_a2a; blank wins over .env
        log = open(tmp / f"{name}.log", "w")
        procs.append((name, subprocess.Popen([sys.executable, "-W", "ignore", f"agents/{folder}/agent.py"],
                                             cwd=STARTER_DIR, env=env, stdout=log, stderr=subprocess.STDOUT), log))
        urls[env_var] = f"http://127.0.0.1:{port}"
    return urls, procs


def wait_for_cards(urls: dict, timeout: float = 120) -> dict:
    import httpx

    cards, deadline = {}, time.monotonic() + timeout
    while len(cards) < len(urls) and time.monotonic() < deadline:
        for env_var, url in urls.items():
            if env_var in cards:
                continue
            try:
                r = httpx.get(f"{url}/.well-known/agent-card.json", timeout=5)
                if r.status_code == 200:
                    c = r.json()
                    cards[env_var] = {"name": c.get("name"), "description": (c.get("description") or "")[:160],
                                      "skills": [s.get("name") for s in c.get("skills", [])][:8],
                                      "protocol_version": c.get("protocolVersion"),
                                      "description_chars": len(c.get("description") or ""),
                                      "url_matches": (c.get("url") or "").rstrip("/") == url}
            except Exception:
                pass
        time.sleep(1)
    return cards


# ---------------------------------------------------------------- checks


def campaign_checks(r: dict, images: list[str], cards: Optional[dict], server_requests: Optional[dict],
                    leaks: list) -> list[dict]:
    outs = r.get("outputs", [])
    agents_in_order = [o["agent"] for o in outs]
    first = [a for i, a in enumerate(agents_in_order) if a not in agents_in_order[:i]]
    verdicts = [o for o in outs if o["agent"] == "critic"]
    pm = [o for o in outs if o["agent"] == "project_manager"]
    approved_last = bool(verdicts) and bool(verdicts[-1].get("verdict")) and verdicts[-1]["verdict"]["approved"]
    blocked = [e for e in r.get("timeline", []) if e.get("blocked")]
    text = r.get("final_text", "")
    c = lambda name, ok, detail="": {"check": name, "ok": bool(ok), "detail": detail}  # noqa: E731
    out = []
    if cards is not None:
        out.append(c("all five agent cards served at /.well-known/agent-card.json", len(cards) == 5, f"{len(cards)} cards"))
    out += [
        c("captured output has no Notion token, bearer header or Notion IDs", not leaks, f"{leaks}" if leaks else ""),
        c("pipeline order: Strategist -> Copywriter -> Designer -> Critic", first[:4] == ORDER, f"{first}"),
    ]
    if server_requests is not None:
        out.append(c("every specialist call went over A2A (requests seen by each server)",
                     all(server_requests.get(a, 0) >= agents_in_order.count(a) for a in set(agents_in_order)),
                     f"{server_requests}"))
    out += [
        c("every Critic verdict parsed by the contract", verdicts and all(v.get("verdict") for v in verdicts),
          f"{len(verdicts)} verdicts"),
        c(f"revision rounds within the cap ({os.getenv('MAX_REVISION_ROUNDS', '2')})",
          r.get("rounds_used", 0) <= int(os.getenv("MAX_REVISION_ROUNDS", "2")), f"{r.get('rounds_used')} used"),
        c("PM ran only with an approving verdict for the current work",
          (not pm) or (approved_last and r.get("pm_gate_at_end", [False])[0]), f"PM outputs: {len(pm)}"),
        c("ends approved with a timeline, or stops clearly as not approved",
          (approved_last and pm) or (not pm and "NOT APPROVED" in text.upper()),
          f"approved={approved_last}, PM={len(pm)}"),
        c("images generated and present in the bucket", images, f"{len(images)} images"),
        c("at most 9 images in this campaign", len(images) <= 9, f"{len(images)}"),
        c("final response has the five sections (## Research, Captions, Visuals, Critic Review, Timeline)",
          all(h.lower() in text.lower() for h in SUMMARY_HEADINGS),
          f"missing: {[h for h in SUMMARY_HEADINGS if h.lower() not in text.lower()]}"),
        c("gate blocks (informational)", True, f"{len(blocked)} blocked calls"),
    ]
    return out


def write_evidence(out_dir: pathlib.Path, case: str, data: dict) -> None:
    (out_dir / f"{case}.json").write_text(mask(json.dumps(data, indent=2, default=str)))
    verdict_rows = []
    for o in data.get("outputs", []):
        if o["agent"] == "critic":
            v = o.get("verdict")
            verdict_rows.append(f"| {len(verdict_rows) + 1} | captions v{o['copy_v']}, images v{o['design_v']} | "
                                + (f"{v['posts_score']} {v['posts_status']} | {v['visuals_score']} {v['visuals_status']} | "
                                   f"{'YES' if v['all_approved'] else 'NO'}{' [REVIEW_ERROR]' if v['review_error'] else ''} |"
                                   if v else "unparseable | | |"))
    lines = [f"# {CASES[case]}", "", f"Run {data['ran_at']}, commit `{data['commit']}`, {data['duration_s']} s, "
             f"{len(data['images'])} images, {data.get('llm_calls')} orchestrator model calls.", "", "## Checks", ""]
    lines += [f"- {'PASS' if x['ok'] else 'FAIL'}: {x['check']}" + (f" ({x['detail']})" if x["detail"] else "")
              for x in data["checks"]]
    lines += ["", "## Critic verdicts per round", "", "| # | reviewed | POSTS | VISUALS | All Approved |",
              "|---|---|---|---|---|"] + verdict_rows
    lines += ["", "## Agent calls (seconds from start)", ""]
    lines += [f"- {e['t']:>7} s {e['event']:<6} `{e['tool']}`" + (" BLOCKED by gate" if e.get("blocked") else "")
              for e in data.get("timeline", [])]
    lines += ["", "## Agent cards", ""] + [f"- `{v['name']}`: {v['description']} (skills: {v['skills']})"
                                         for v in data.get("cards", {}).values()]
    lines += ["", f"## Re-asks ({len(data.get('reasks') or [])})", ""] + [f"- {x}" for x in data.get("reasks") or []]
    lines += ["", "## Images", ""] + [f"- `{u}`" for u in data["images"]]
    lines += ["", "## Final response", "", data.get("final_text") or "_(empty)_", ""]
    (out_dir / f"{case}.md").write_text(mask("\n".join(lines)))


def run_local_a2a(out_dir: pathlib.Path) -> dict:
    since = datetime.datetime.now(datetime.timezone.utc)
    with tempfile.TemporaryDirectory(prefix="verify_m6_") as td:
        tmp = pathlib.Path(td)
        urls, procs = start_servers(tmp)
        try:
            cards = wait_for_cards(urls)
            env = dict(os.environ, A2A_AUTH="none", **urls)
            result_path = tmp / "result.json"
            proc = subprocess.run([sys.executable, "-W", "ignore", str(pathlib.Path(__file__)), "--child",
                                   "--brief", BRIEFS["local_a2a"], "--result", str(result_path)],
                                  cwd=STARTER_DIR, env=env, capture_output=True, text=True, timeout=5400)
            child_out = proc.stdout + proc.stderr
            r = json.loads(result_path.read_text()) if result_path.exists() else {}
        finally:
            for _, p, log in procs:
                p.terminate()
            for _, p, log in procs:
                try:
                    p.wait(timeout=20)
                except subprocess.TimeoutExpired:
                    p.kill()
                log.close()
        server_logs = {name: (tmp / f"{name}.log").read_text(errors="replace") for name in SPECIALIST_DIRS}
    requests = {n: len(re.findall(r'"POST / HTTP/1\.1" 200', log)) for n, log in server_logs.items()}
    leaks = leak_findings(child_out + "".join(server_logs.values()))
    images = [mask(u) for u in bucket_objects_since(since)]
    tail = mask("\n".join(child_out.strip().splitlines()[-8:])) if proc.returncode else ""
    return r | {"cards": cards, "server_requests": requests, "leaks": leaks, "images": images,
                "exit_code": proc.returncode, "error_tail": tail}


def gate_summary(state: dict) -> dict:
    """The orchestrator's gate history, read back from the session state."""
    from creative_director import campaign_gate as gate

    inv = next((k.split(":")[1] for k in state if k.startswith(gate.OUT_PREFIX)), "")
    ctx = type("Ctx", (), {"state": type("S", (), {"to_dict": lambda s: dict(state)})(), "invocation_id": inv})()
    outs = gate.outputs(ctx)
    return {
        "outputs": [{k: v for k, v in o.items() if k != "t"} | {"order": i} for i, o in enumerate(outs)],
        "reasks": [v for k, v in state.items() if k.startswith(gate.REASK_PREFIX)],
        "rounds_used": gate.rounds_used(ctx),
        "pm_gate_at_end": list(gate.pm_gate(ctx)),
        "llm_calls": next((v for k, v in state.items() if k.startswith(gate.LLM_CALLS_PREFIX)), None),
    }


def _parts(event: dict) -> list:
    return ((event or {}).get("content") or {}).get("parts") or []


def run_deployed(case: str) -> dict:
    """One campaign through the deployed Agent Engine, streaming, with timings."""
    import vertexai
    from vertexai import Client

    from creative_director import campaign_gate as gate

    project = os.environ["GOOGLE_CLOUD_PROJECT"]
    region = os.environ["CLOUD_RUN_REGION"]
    vertexai.init(project=project, location=region)
    engine = Client(project=project, location=region).agent_engines.get(
        name=os.environ["AGENT_ENGINE_RESOURCE_NAME"])
    since = datetime.datetime.now(datetime.timezone.utc)
    session = engine.create_session(user_id="verifier")
    session_id = session["id"] if isinstance(session, dict) else session.id
    timeline, texts, raw, error = [], [], [], ""
    t0 = time.monotonic()
    last = t0
    gaps = []
    try:
        for event in engine.stream_query(user_id="verifier", session_id=session_id, message=BRIEFS[case]):
            now = time.monotonic()
            gaps.append(now - last)
            last = now
            t = round(now - t0, 1)
            raw.append(json.dumps(event, default=str))
            only_text = True
            for part in _parts(event):
                fc = part.get("function_call") or part.get("functionCall")
                fr = part.get("function_response") or part.get("functionResponse")
                if fc:
                    only_text = False
                    timeline.append({"t": t, "event": "call", "tool": fc.get("name")})
                    print(f"  [{t:6.1f} s] -> {fc.get('name')}", flush=True)
                if fr:
                    only_text = False
                    body = json.dumps(fr.get("response"), default=str)
                    timeline.append({"t": t, "event": "result", "tool": fr.get("name"), "chars": len(body),
                                     "blocked": gate.GATE_MARK in body})
                    print(f"  [{t:6.1f} s] <- {fr.get('name')} ({len(body)} chars)"
                          + (" BLOCKED by the gate" if gate.GATE_MARK in body else ""), flush=True)
            if only_text:
                texts.extend(p["text"] for p in _parts(event) if p.get("text") and not p.get("thought"))
    except Exception as e:  # keep what streamed so far; report the error masked
        error = mask(f"{type(e).__name__}: {e}")[:400]
    duration = round(time.monotonic() - t0, 1)
    state = {}
    try:
        sess = engine.get_session(user_id="verifier", session_id=session_id)
        state = (sess.get("state") if isinstance(sess, dict) else getattr(sess, "state", {})) or {}
    except Exception as e:
        error = (error + " | " if error else "") + mask(f"get_session: {type(e).__name__}: {e}")[:300]
    images = [mask(u) for u in bucket_objects_since(since)]
    return gate_summary(state) | {
        "duration_s": duration, "since": since.isoformat(), "final_text": mask("\n".join(texts).strip()),
        "timeline": timeline, "events": len(raw), "max_gap_s": round(max(gaps), 1) if gaps else None,
        "first_event_s": round(gaps[0], 1) if gaps else None, "stream_error": error,
        "leaks": leak_findings("".join(raw)), "images": images, "exit_code": 1 if error else 0,
        "error_tail": error,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--only", nargs="+", choices=list(CASES))
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--child", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--brief", help=argparse.SUPPRESS)
    parser.add_argument("--result", type=pathlib.Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.child:
        asyncio.run(orchestrator_child(args.brief, args.result))
        return 0

    out_dir = DEFAULT_OUT
    out_dir.mkdir(parents=True, exist_ok=True)
    log_path = out_dir / "run_log.json"
    log = json.loads(log_path.read_text()) if log_path.exists() else []
    for case in CASES:
        if args.only and case not in args.only:
            continue
        if (out_dir / f"{case}.json").exists() and not args.force:
            print(f"[skip] {case}: cached")
            continue
        runs = sum(1 for e in log if e.get("counted", True) and e.get("kind", "campaign") == "campaign")
        images_used = sum(e.get("images", 0) for e in log if e.get("counted", True))
        attempts = sum(1 for e in log if e.get("kind", "campaign") == "campaign")
        if attempts >= ATTEMPT_CAP:
            print(f"[stop] attempt cap reached ({attempts}/{ATTEMPT_CAP})")
            break
        if runs >= CAMPAIGN_BUDGET:
            print(f"[stop] campaign budget reached ({runs}/{CAMPAIGN_BUDGET})")
            break
        if images_used >= IMAGE_STOP_AT or images_used + 9 > IMAGE_BUDGET:
            print(f"[stop] image budget: {images_used}/{IMAGE_BUDGET} used (stop at {IMAGE_STOP_AT}); report first")
            break
        entry = {"case": case, "at": datetime.datetime.now().isoformat(timespec="seconds")}
        log.append(entry)
        log_path.write_text(json.dumps(log, indent=2))
        print(f"[run ] {case} ...", flush=True)
        r = run_local_a2a(out_dir) if case == "local_a2a" else run_deployed(case)
        entry["images"] = len(r["images"])
        if "403" in r.get("error_tail", "") and "PERMISSION_DENIED" in r.get("error_tail", ""):
            entry["counted"] = False
        reached_designer = any(o["agent"] == "designer" for o in r.get("outputs", []))
        if not reached_designer and not r["images"]:
            entry["counted"] = False
            entry["note"] = "stopped before the Designer with 0 images (not counted)"
        log_path.write_text(json.dumps(log, indent=2))
        checks = campaign_checks(r, r["images"], r.get("cards"), r.get("server_requests"), r["leaks"])
        try:
            r["image_copies"] = save_image_copies(out_dir, case, r["images"])
        except Exception as e:
            r["image_copies"] = f"failed: {mask(str(e))[:200]}"
        if case == "deployed_borderline_clinic_format":
            copies = [o for o in r.get("outputs", []) if o.get("agent") == "copywriter" and o.get("chars")]
            reports = [caption_rule_report(o.get("text", "")) for o in copies]
            r["caption_rules"] = reports
            checks.append({"check": "format rules per Copywriter version, checked in code (informational: did the "
                                    "Critic catch what the code catches?)", "ok": True,
                           "detail": "; ".join(f"v{i + 1}: {rule_violations(rep) or 'no violations'}"
                                               for i, rep in enumerate(reports)) or "no Copywriter output"})
        if case.startswith("deployed_borderline"):
            verdicts = [o["verdict"] for o in r.get("outputs", []) if o.get("agent") == "critic" and o.get("verdict")]
            checks.append({"check": "revision loop fired (informational: the purpose of the borderline brief)",
                           "ok": True, "detail": f"{r.get('rounds_used', 0)} revision rounds; verdicts "
                           + str([(v.get('posts_score'), v.get('posts_status'), v.get('visuals_score'),
                                   v.get('visuals_status')) for v in verdicts])})
        if case != "local_a2a":
            print("\n===== final summary (masked) =====\n" + mask(r.get("final_text", "")) + "\n=====", flush=True)
            checks += [
                {"check": "stream completed without error", "ok": not r["stream_error"],
                 "detail": r["stream_error"]},
                {"check": "duration and streaming vs Agent Engine's request limit (informational)", "ok": True,
                 "detail": f"{r['duration_s']} s total, {r['events']} events, first event after "
                           f"{r['first_event_s']} s, longest gap {r['max_gap_s']} s"},
            ]
        r |= {"checks": checks,
              "ran_at": entry["at"], "commit": git_commit(), "duration_s": r.get("duration_s", 0)}
        write_evidence(out_dir, case, r)
        failed = [x["check"] for x in r["checks"] if not x["ok"]]
        print(f"[done] {case}: {len(r['checks']) - len(failed)}/{len(r['checks'])} checks passed, "
              f"{len(r['images'])} images, {r.get('duration_s')} s" + (f"; FAILED: {failed}" if failed else ""))
        if r["exit_code"]:
            print(f"[stop] orchestrator exited {r['exit_code']}; last lines (masked):\n{r['error_tail']}")
            break

    import check_secrets
    files = sorted(p for p in out_dir.rglob("*") if p.is_file())
    hits = check_secrets.scan(files, check_secrets.load_values())
    used_runs = sum(1 for e in log if e.get("counted", True) and e.get("kind", "campaign") == "campaign")
    used_images = sum(e.get("images", 0) for e in log if e.get("counted", True))
    print(f"Secret scan of evidence ({len(files)} files): " + ("OK" if not hits else f"FAIL {hits}"))
    print(f"Campaign runs: {used_runs}/{CAMPAIGN_BUDGET} "
          f"(attempts {sum(1 for e in log if e.get('kind', 'campaign') == 'campaign')}/{ATTEMPT_CAP}). "
          f"M6 images: {used_images}/{IMAGE_BUDGET} "
          f"(stop at {IMAGE_STOP_AT}). Evidence: {out_dir}")
    return 1 if hits else 0


if __name__ == "__main__":
    sys.exit(main())
