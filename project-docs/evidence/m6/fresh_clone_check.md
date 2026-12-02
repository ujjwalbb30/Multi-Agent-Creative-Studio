# README fresh-clone check (M6, no real deploy)

A fresh clone of `m6-orchestrator-deploy` into a temporary directory, following the README's
Installation steps. Cloud access was cut off on purpose: gcloud pointed at an empty config directory
and Application Default Credentials at a missing file, and `.env` held placeholder values only
(`fresh-clone-test`), so any step that tried to reach Google Cloud would fail visibly.

## First pass (`05fcd1d`)

| Step | Result |
|---|---|
| `git clone`, `cd workshop/starter` | ok |
| `uv sync` | ok |
| `cp .env.example .env`, fill placeholders | ok |
| `scripts/test_m3_designer_offline.py` / `m4_critic` / `m5_pm` / `m6` | all passed: 23 / 31 / 45 / 125 checks |
| `python3 deploy/deploy_all_specialists.py --dry-run` (README form) | **failed**: the system `python3` (3.9 here) has no `dotenv`; the README should use `uv run python` |
| `uv run python deploy/deploy_all_specialists.py --dry-run` | ok: 54 `[dry-run]` commands, `.env` not updated |
| `uv run python deploy/deploy_orchestrator.py --action deploy --dry-run` | **failed with no error shown**: in dry-run mode Vertex AI was not initialised, so `AdkApp` could not find a project, and the `--action deploy` handler printed a generic "CONCLUSION" without the exception |

Other README problems found while following it: the Knobs table and Code Walkthrough still named
code fallbacks (`gemini-2.5-flash`, an image-model default) that no longer exist; both models are required.

## Fixes (`e64e4f4`)
- `deploy_orchestrator.py`: in dry-run mode, `vertexai.init(project, location)` (settings only, no
  network); the `--action deploy` handler now prints the exception.
- README: deploy commands use `uv run python`; stale model fallbacks removed; an offline check block
  (offline tests and both dry-runs) added to Installation.

## Second pass (fresh clone of `e64e4f4`)

| Step | Result |
|---|---|
| `uv sync`, `.env` from the template | ok |
| `uv run python scripts/test_m6_offline.py` | 125 checks passed |
| `uv run python deploy/deploy_all_specialists.py --dry-run` | ok (54 commands) |
| `uv run python deploy/deploy_orchestrator.py --action deploy --dry-run` | ok: "[dry-run] would call agent_engines.create(...); nothing created" |
| `.env` after the dry-runs | unchanged (URLs and engine ID still empty) |

Not run (need real credentials or a browser): `gcloud auth application-default login`, `adk web`,
real deploys, `run_campaign.py`.

## Teardown script (found while preparing the teardown)
`deploy/teardown_gcp.sh` deleted the Agent Engine with the system `python3`, which has no `vertexai`,
so that step printed "vertexai not installed — skipping" and the engine would have stayed. It also read
project and region from variables that were not exported. Fixed: the step runs with `uv run --project`
and gets the project and region explicitly; a missing `vertexai` now stops the script. Tested offline:
the block reaches the delete call (and, with no credentials, fails with a visible warning).
