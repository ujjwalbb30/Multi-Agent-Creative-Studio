"""Read-only check of Cloud Logging (and Vertex AI model metrics) for a time window.

1. Logs: for each Cloud Run specialist and the Agent Engine, reads log entries in the window
   with `gcloud logging read` and checks them IN-PROCESS for the Notion token, the Notion
   database IDs (with and without dashes), token-shaped text and bearer headers. It prints
   only counts per service and per kind, never a log line. It also counts retry messages
   and 429 mentions, and the Designer's request latencies.
2. Model metrics: Vertex AI's built-in Cloud Monitoring metric
   publisher/online_serving/model_invocation_count, summed by model and response code, to
   show whether 429s happened (the SDK logs its retries at INFO, which the services do not
   emit).

The project ID always appears in log metadata (resource labels), so it is reported as
informational only. Values from .env are used in-process and never printed.

Usage (from workshop/starter/):
  uv run python scripts/check_cloud_logs.py --since 2026-11-29T05:40:00Z [--until ...]
"""

import argparse
import datetime
import json
import os
import pathlib
import re
import subprocess
import sys
from collections import Counter

STARTER_DIR = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(STARTER_DIR / "scripts"))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(STARTER_DIR / ".env")

import mask_output  # noqa: E402

SERVICES = ["brand-strategist", "copywriter", "designer", "critic", "project-manager"]
TOKEN_RE = re.compile("ntn" + r"_[A-Za-z0-9]{20,}")
BEARER_RE = re.compile("Bear" + r"er [A-Za-z0-9_.\-]{20,}")


def gcloud_json(args: list[str]) -> list:
    r = subprocess.run(["gcloud", *args, "--format=json"], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(mask_output.mask(r.stderr.strip()[-300:], mask_output.load_values()))
    return json.loads(r.stdout or "[]")


def secret_counts(text: str) -> Counter:
    c = Counter()
    for name in ("NOTION_TOKEN", "NOTION_PROJECT_DATABASE_ID", "NOTION_TASKS_DATABASE_ID"):
        v = (os.environ.get(name) or "").strip()
        if len(v) >= 6:
            c[f"{name} value"] = text.count(v) + (text.count(v.replace("-", "")) if "-" in v else 0)
    c["token-shaped text"] = len(TOKEN_RE.findall(text))
    c["bearer header with token"] = len(BEARER_RE.findall(text))
    return c


def check_logs(project: str, since: str, until: str) -> dict:
    window = f'timestamp>="{since}" AND timestamp<="{until}"'
    targets = {s: f'resource.type="cloud_run_revision" AND resource.labels.service_name="{s}"' for s in SERVICES}
    engine = (os.environ.get("AGENT_ENGINE_ID") or "").strip()
    if engine:
        targets["agent-engine"] = ('resource.type="aiplatform.googleapis.com/ReasoningEngine" AND '
                                   f'resource.labels.reasoning_engine_id="{engine}"')
    report = {}
    for name, flt in targets.items():
        entries = gcloud_json(["logging", "read", f"{flt} AND {window}", f"--project={project}", "--limit=5000"])
        text = json.dumps(entries)
        latencies = [float(e["httpRequest"]["latency"].rstrip("s")) for e in entries
                     if e.get("httpRequest", {}).get("requestMethod") == "POST" and e["httpRequest"].get("latency")]
        report[name] = {
            "entries": len(entries),
            "secrets": {k: v for k, v in secret_counts(text).items()},
            "project_id_mentions (informational)": text.count(os.environ.get("GOOGLE_CLOUD_PROJECT", "\0")),
            "retry_messages": len(re.findall(r"Retrying [^\"]{0,200}? in [0-9.]+ seconds", text)),
            "429_mentions": len(re.findall(r"\b429\b|RESOURCE_EXHAUSTED", text)),
            "post_latencies_s": sorted(round(x, 1) for x in latencies),
        }
    return report


def model_invocations(project: str, since: str, until: str) -> dict:
    """Sum of Vertex AI model invocations by (model, response code) in the window."""
    import google.auth
    import google.auth.transport.requests
    import httpx

    creds, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/monitoring.read"])
    creds.refresh(google.auth.transport.requests.Request())
    params = {
        "filter": 'metric.type="aiplatform.googleapis.com/publisher/online_serving/model_invocation_count"',
        "interval.startTime": since, "interval.endTime": until,
    }
    headers = {"Authorization": "Bear" + "er " + creds.token}
    totals, page = Counter(), None
    while True:
        if page:
            params["pageToken"] = page
        r = httpx.get(f"https://monitoring.googleapis.com/v3/projects/{project}/timeSeries",
                      params=params, headers=headers, timeout=60)
        if r.status_code != 200:
            raise RuntimeError(f"Monitoring API HTTP {r.status_code}: "
                               f"{mask_output.mask(r.text[:300], mask_output.load_values())}")
        body = r.json()
        for ts in body.get("timeSeries", []):
            labels = {**ts.get("metric", {}).get("labels", {}), **ts.get("resource", {}).get("labels", {})}
            model = labels.get("model_user_id") or labels.get("model_id") or "?"
            code = labels.get("response_code", "?")
            for p in ts.get("points", []):
                totals[(model, code)] += int(p["value"].get("int64Value", 0))
        page = body.get("nextPageToken")
        if not page:
            break
    return {f"{m} -> {c}": n for (m, c), n in sorted(totals.items())}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--since", required=True, help="RFC 3339 UTC, e.g. 2026-11-29T05:40:00Z")
    parser.add_argument("--until", default=datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
    parser.add_argument("--skip-logs", action="store_true")
    parser.add_argument("--json", type=pathlib.Path, help="also write the (masked) report here")
    args = parser.parse_args()
    project = os.environ["GOOGLE_CLOUD_PROJECT"]
    pairs = mask_output.load_values()
    out = {"window": [args.since, args.until]}
    if not args.skip_logs:
        out["logs"] = check_logs(project, args.since, args.until)
    try:
        out["model_invocations"] = model_invocations(project, args.since, args.until)
    except Exception as e:
        out["model_invocations"] = f"unavailable: {mask_output.mask(str(e), pairs)[:300]}"
    text = mask_output.mask(json.dumps(out, indent=2), pairs)
    print(text)
    if args.json:
        args.json.write_text(text)
    leaks = sum(sum(v["secrets"].values()) for v in out.get("logs", {}).values())
    print(f"\nSecret findings in logs: {leaks}")
    return 1 if leaks else 0


if __name__ == "__main__":
    sys.exit(main())
