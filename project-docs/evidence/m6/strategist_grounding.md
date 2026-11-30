# Is the deployed Strategist less grounded than the local one?

Run 2026-11-30 09:43-09:46 UTC with `workshop/starter/scripts/investigate_strategist_grounding.py`:
the same brief (the `deployed_strong` brief), alternating Cloud Run (A2A, IAM auth with the
developer's identity token) and local (in-process), no orchestrator, no images.
"Grounded" = the Strategist's own warning ("No Google Search results were used") is absent.

| Run | Cloud Run | Local (search queries) |
|---|---|---|
| 1 | ungrounded ("No reliable ... data") | grounded (9 queries) |
| 2 | grounded | ungrounded (0 queries, "No reliable ... data") |
| 3 | ungrounded ("No reliable ... data") | grounded (6 queries) |
| 4 | ungrounded ("No reliable ... data") | ungrounded (0 queries, "No reliable ... data") |
| **Total** | **1 of 4** | **2 of 4** |

**Not a Cloud Run problem.** 1/4 vs 2/4 is within noise for 4 samples each; the Strategist is
ungrounded about half the time in both places (3 of 8 grounded here; 3 of 5 on the final M2
instruction). When it is ungrounded it made no search at all (0 queries locally) and says so.

**The warning is not a false alarm.** It is computed inside the Strategist service by its
`after_model_callback`, before any A2A conversion: the service logged 3 "no grounding metadata"
lines for its 4 requests in this window, matching the 3 ungrounded answers. Locally the warning
appears exactly when the model made 0 search queries.

**Same configuration in both places.**
- Environment: Cloud Run has `GOOGLE_GENAI_USE_VERTEXAI`, `GOOGLE_CLOUD_PROJECT`,
  `GOOGLE_CLOUD_LOCATION`, `GEMINI_MODEL` (plus the A2A address variables), all set; the same
  four are set locally, and `GEMINI_MODEL` and `GOOGLE_CLOUD_LOCATION` are identical (compared
  in-process, values not printed). The service runs as `cs-brand-strategist`.
- Build: the Strategist folder has no `uv.lock`, so the container resolves dependencies at build
  time; resolving its `pyproject.toml` today gives the same `google-genai` 1.75.0, `google-adk`
  1.31.1 and `a2a-sdk` 0.3.26 as local (only `httpx` 0.29.0 vs 0.28.1).
- Runtime: the A2A executor runs the agent with a default `RunConfig` (no streaming), like the
  local Runner. The agent object is the same `root_agent`; the server only adds the agent card.
