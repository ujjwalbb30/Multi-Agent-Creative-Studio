"""Masks project identifiers and secrets in piped command output.

Reads stdin line by line and writes it to stdout with these values replaced, using
values loaded from .env in-process (they are never printed):
  GCS_IMAGES_BUCKET, GOOGLE_CLOUD_PROJECT_NUMBER, GOOGLE_CLOUD_PROJECT  -> <BUCKET> etc.
  NOTION_TOKEN and the Notion database IDs (with and without dashes)    -> <NOTION_...>
  any token-shaped text or bearer header                               -> <redacted>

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
    return TOKEN_RE.sub("<redacted>", line)


def main() -> int:
    pairs = load_values()
    for line in sys.stdin:
        sys.stdout.write(mask(line, pairs))
        sys.stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
