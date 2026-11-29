# Milestone 6 verification summary

Generated with `workshop/starter/scripts/verify_m6.py`. Bucket, project ID and project number are masked.

| Case | Checks | Duration | Images | Verdicts (POSTS / VISUALS) | Revision rounds | PM | Commit |
|---|---|---|---|---|---|---|---|
| [local_a2a](local_a2a.md): five local A2A servers + local orchestrator, no auth, Notion off | 12/12 | 229 s | 3 | 8 APPROVED / 8 APPROVED | 0 | ran (approved) | `bb4d5f7` |
| deployed_strong | not run (step 2) | | | | | | |
| deployed_borderline | not run (step 2) | | | | | | |

Campaign runs used: 1 of 5. M6 images used: 3 of 24 (stop and report at 18). Full history: [run_log.json](run_log.json).

## Notes

**What local_a2a proves.** The five specialists ran as real A2A servers (uvicorn, `to_a2a`), each
serving its agent card at `/.well-known/agent-card.json`; the orchestrator ran locally with the
specialist URLs from env and called each one over HTTP (one request per call, seen in each server's
access log). Order: Strategist -> Copywriter -> Designer -> Critic -> Project Manager. The Critic's
verdict was parsed by the orchestrator's fail-closed contract parser, and the Project Manager ran
only because the latest verdict approved the current captions and images. The revision loop did
**not** fire in this run (approved on the first review); it is planned for `deployed_borderline`.

**Images.** The three images ([images/](images/)) have no logos, brand names or hands; the only
visible text is a "°C / TIME" chart on a roaster display. Bucket timestamps show images 1 and 2
created one second apart (in parallel) and image 3 about 100 s later, so the Designer's turn took
122 s rather than the ~11 s of one image. Whether the third call was issued later or delayed by
retries is not visible from the orchestrator; to check in the deployed runs.

**Found and fixed before this run.**
- The A2A card builder crashed on instructions built per request (Strategist, Project Manager:
  "expected string or bytes-like object, got function"), so those two could not start as A2A
  servers; it also copies the whole system instruction into the public card, which for the Project
  Manager with Notion includes the database IDs. Each specialist now builds its card from a copy
  without instructions or tools (name, description, URL). A Project Manager started with Notion
  configured served a card with no Notion IDs.
- The orchestrator's gate counted a negative "pending" as true; fixed and covered by an offline test.
- Dry runs of both deploy scripts showed the Vertex SDK calls the Cloud Resource Manager API,
  which is not enabled in the project; enabling it is a cloud change to ask about in step 2.

**Leak checks.** The orchestrator's and every server's captured output contained no Notion token,
bearer header or Notion database ID; the evidence folder passed `check_secrets.py`.
