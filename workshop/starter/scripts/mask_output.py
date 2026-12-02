"""Masks project identifiers and secrets in piped command output.

Reads stdin line by line and writes it to stdout with these values replaced, using
values loaded from .env in-process (they are never printed):
  GCS_IMAGES_BUCKET, GOOGLE_CLOUD_PROJECT_NUMBER, GOOGLE_CLOUD_PROJECT  -> <BUCKET> etc.
  NOTION_TOKEN and the Notion database IDs (with and without dashes)    -> <NOTION_...>
  any token-shaped text or bearer header                               -> <redacted>
  Cloud Run service URLs (both formats)                                -> https://<service>.<cloud-run-host>
  signed GCS URL query strings (X-Goog-Signature etc.)                 -> ?<signed-url-params-redacted>
  Agent Engine IDs in resource paths (reasoningEngines/<digits>)       -> reasoningEngines/<AGENT_ENGINE_ID>
  local home folders (/Users/<name>, /home/<name>)                     -> ~

Usage (from workshop/starter/):
  python3 deploy/deploy_all_specialists.py 2>&1 | uv run python scripts/mask_output.py
"""

import os
import pathlib
import re
import sys

STARTER_DIR = pathlib.Path(__file__).resolve().parents[1]
ORDER = ("NOTION_TOKEN", "NOTION_PROJECT_DATABASE_ID", "NOTION_TASKS_DATABASE_ID",
         "GCS_IMAGES_BUCKET", "GOOGLE_CLOUD_PROJECT_NUMBER", "GOOGLE_CLOUD_PROJECT")
# https://designer-ayyp4knn3a-uc.a.run.app  and  https://designer-123456789012.us-central1.run.app
CLOUD_RUN_RE = re.compile(r"https://([a-z][a-z0-9-]*?)-(?:[a-z0-9]{10}-[a-z]{2,4}\.a|\d{6,}\.[a-z0-9-]+)\.run\.app")
# A signed URL grants read access until it expires: drop its whole query string.
SIGNED_URL_RE = re.compile(r"\?(?=[^\s)\]\"']*X-Goog-(?:Signature|Credential|Algorithm))[^\s)\]\"']*")
# projects/<n>/locations/<region>/reasoningEngines/<digits>
ENGINE_ID_RE = re.compile(r"(reasoningEngines/)\d+")
# /Users/<name>/... (macOS) and /home/<name>/... (Linux): the local account name
HOME_RE = re.compile(r"(?<![\w.-])/(?:Users|home)/[^/\s:'\"]+")
TOKEN_RE = re.compile("(" + "ntn" + "_|" + "secret" + "_" + r")[A-Za-z0-9]{20,}|" + "Bear" + r"er\s+\S+")


def load_values() -> list[tuple[str, str]]:
    from dotenv import dotenv_values

    env = {**dotenv_values(STARTER_DIR / ".env"), **os.environ}
    pairs = []
    for name in ORDER:  # bucket before project ID: the bucket name contains it
        v = (env.get(name) or "").strip()
        if len(v) >= 6:
            pairs.append((v, f"<{name}>"))
            if "DATABASE_ID" in name and "-" in v:
                pairs.append((v.replace("-", ""), f"<{name}>"))
    return pairs


def mask(line: str, pairs: list[tuple[str, str]]) -> str:
    for value, tag in pairs:
        line = line.replace(value, tag)
    line = CLOUD_RUN_RE.sub(lambda m: f"https://{m.group(1)}.<cloud-run-host>", line)
    line = SIGNED_URL_RE.sub("?<signed-url-params-redacted>", line)
    line = ENGINE_ID_RE.sub(r"\1<AGENT_ENGINE_ID>", line)
    line = HOME_RE.sub("~", line)
    return TOKEN_RE.sub("<redacted>", line)


def main() -> int:
    pairs = load_values()
    for line in sys.stdin:
        sys.stdout.write(mask(line, pairs))
        sys.stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
