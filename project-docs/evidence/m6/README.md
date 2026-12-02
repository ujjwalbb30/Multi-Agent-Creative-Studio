# Milestone 6 verification summary

Generated with `workshop/starter/scripts/verify_m6.py`. Bucket, project ID and project number are masked.

| Case | Checks | Duration | Images | Verdicts (POSTS / VISUALS) | Revision rounds | PM | Commit |
|---|---|---|---|---|---|---|---|
| [local_a2a](local_a2a.md): five local A2A servers + local orchestrator, no auth, Notion off | 12/12 | 229 s | 3 | 8 APPROVED / 8 APPROVED | 0 | ran (approved) | `bb4d5f7` |
| [pre-fix/deployed_strong](pre-fix/deployed_strong.md): first deployed attempt | 7/12 | 16 s | 0 | - | 0 | not reached | `9a84f76` (not counted: 403) |
| [pre-fix/deployed_strong_ungrounded](pre-fix/deployed_strong_ungrounded.md): after the auth fix | 7/12 | 68 s | 0 | - | 0 | not reached | `fa517ca` (not counted: stopped before the Designer) |
| [pre-fix/deployed_strong_not_approved](pre-fix/deployed_strong_not_approved.md): second re-ask + unverified fix | 11/12 | 284 s | 7 | 8/6, then 10/6 (NEEDS_REVISION) | 2 | not called (not approved) | `dab5a24` |
| [deployed_strong](deployed_strong.md): Designer reply in code, image rules in every prompt, summary sections, serviceUsageConsumer | 12/12 | 374 s | 3 | 9/8 APPROVED | 0 | called; Notion project + 10 tasks | `4e12ba0` + grant |
| deployed_borderline | not run (step 2) | | | | | | |

Campaign runs used: 8 of 8 counted, 11 of 11 attempts (403 and stopped-before-Designer runs are logged but not counted). M6 images: 32 of 36 (budget raised from 24 to 30, then 36; stop and report at 33). M6 images used: 3 of 24 (stop and report at 18). Full history: [run_log.json](run_log.json).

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

**First deployed attempt: 403 on every specialist card fetch (fixed in `b229e6e`).** The
Strategist's Cloud Run service logged two `GET /.well-known/agent-card.json` requests, both 403 in
0 s; the orchestrator saw empty replies, the gate blocked a third Strategist call, and the run
stopped and reported the error instead of continuing without research. Cause: Agent Engine runs
the agent object built and cloudpickled on the deploying machine, where `A2A_AUTH` was unset, so
every `RemoteA2aAgent` carried no auth client; the engine's `A2A_AUTH=google_id_token` was never
read. Fix: `AuthenticatedRemoteA2aAgent` decides on ID-token auth when it sends its first request.
A regression test builds the agent without `A2A_AUTH`, cloudpickles it, loads it in a new process
with `google_id_token`, and checks the token is attached. The engine itself runs as
`cs-creative-director` (confirmed from the engine's spec).

**The Designer's ~100 s delay: two 429s, confirmed.** Vertex AI's model-invocation metric for the
local_a2a window shows the image model with 3 successful calls (HTTP 200) and 2 rejected with 429:
two retries (about 30 s + 60 s) on one of the three parallel image calls. No logs or new image
runs were needed (`scripts/check_cloud_logs.py`, read-only).

**Cloud Logging check (deployed attempt window).** Five services and the engine: 0 hits for the
Notion token, either database ID, token-shaped text or bearer headers. The project ID appears only
in log metadata (resource labels). The engine's "429" mentions are not errors (the model metric
shows only successful calls in that window); they match the orchestrator prompt's own text.

**deployed_strong after the auth fix: auth works; stopped at research.** The Strategist's Cloud
Run service returned 200 for the agent card and for both A2A calls (24 s and 18 s; the first card
fetch took 15 s, a cold start). Both Strategist answers had no grounding metadata (its own log:
"Brand Strategist response has no grounding metadata", twice; no errors, no 429s). The re-ask fired
as designed, but the wrapper's final "ORCHESTRATOR NOTE: still fails the check" made the
orchestrator stop and ask the user, which is not what the plan said (continue with the research
marked unverified). That is an implementation mismatch to fix; it needs an orchestrator update.
Logs in this window: 0 secret findings across all services and the engine.

**Build-time vs request-time settings (`fa517ca`).** Audit of the orchestrator: `GEMINI_MODEL`
(agent and compaction summarizer), the five `*_AGENT_URL` values, `A2A_TIMEOUT_<AGENT>` and the
round cap in the prompt text were read when the agent was built on the deploying machine, so the
engine ran with the deployer's values. All now resolve at request time; the gate's round cap,
image cap, model-call cap, `A2A_AUTH` and the image tools already did. The pickle regression test
loads the agent in a process with different values for all of these and checks the engine's win.

**deployed_strong (attempt 4): the revision loop fired twice and stopped at the cap, not approved.**
Order: Strategist (grounded on the first try) -> Copywriter -> Designer (3 images) -> Critic
(POSTS 8, VISUALS 6: distorted hands, an Apple logo) -> Designer revision 1 (2 images) -> Critic
(POSTS 10, VISUALS 6: hands, garbled notebook text) -> Designer revision 2 (2 images). The second
revision's reply reached the orchestrator with no text, so it recorded no images for it; the
orchestrator tried a fourth Designer call, which the gate blocked (image budget), and then ended
with the campaign NOT APPROVED and no final review of the last two images. The Project Manager was
correctly not called. 284 s in total, 21 streamed events, first after 3.3 s, longest gap 54 s.
- Critic image reads on the bucket worked on Cloud Run (no `[REVIEW_ERROR]`; no errors in the
  Critic's logs), without a bucket grant for `cs-critic`.
- Designer turns at the service: 21.3, 24.6 and 53.8 s. The image model logged 7 successful calls
  and 1 rejected with 429 in the window; that the 429 explains the 53.8 s turn is unverified.
- Logs: 0 secret findings across the five services and the engine.
- **Signed image URLs** in the orchestrator's final summary (from `get_image_links`, valid for 1
  hour) were in this run's evidence before commit; `mask_output.py` now strips signed query
  strings and `check_secrets.py` flags any `X-Goog-Signature`. None reached git.

**deployed_strong (attempt 5): approved on the first review, PM and Notion ran.**
Order: Strategist (3.5 -> 91.6 s; re-asked twice, still ungrounded -> research marked unverified,
campaign continued) -> Copywriter (94 -> 125 s) -> Designer (128 -> 249 s, 3 images, reply ends
with the code-built GENERATED IMAGES list) -> display_image x3 (all succeeded) -> Critic (255 -> 294 s:
POSTS 9 APPROVED, VISUALS 8 APPROVED, overall 8) -> get_image_links -> Project Manager (305 -> 363 s,
Notion project + 10 tasks). 374 s total, 15 events, first after 3.5 s, longest gap 121 s (the Designer).
All five summary headings came from the model; nothing was assembled in code.
- Designer service turn 121.0 s; the image model logged 3 successes and 2 rejections with 429 in
  the window. That the 429s explain the 121 s turn is unverified.
- display_image 403 (attempt 4): the engine's identity `cs-creative-director` lacked
  `serviceusage.services.use` on the project (the Storage client names a quota project on Agent
  Engine); bucket objectViewer does not cover that. Fixed by granting
  `roles/serviceusage.serviceUsageConsumer` in `deploy_all_specialists.py`.
- Logs: 0 secret findings; no retry messages logged.

**Image links in Notion expire after one hour.** The Project Manager writes the "Generated Images"
links it receives from the orchestrator into the Notion project page. They come from
`get_image_links`, which returns V4 signed URLs valid for 1 hour, so the links in Notion stop
working after that. The images stay in the bucket under `campaign-images/`. Kept as is by
decision (no code change): the links are only for review right after a run. To see an image
later, use its `gs://` path from the run's evidence or the Designer's reply.

**deployed_borderline_abstract (attempt 6): clean pass, no revision.** Run by the author in their
terminal while recording ([console](deployed_borderline_abstract.console.txt), masked). 13/13 checks,
3 images, 226.7 s; POSTS 9 APPROVED, VISUALS 9
APPROVED. The engine logs show the orchestrator added the brief's constraints to the
Critic's request on its own (the prompt does not require it) and passed the captions as one-line
summaries, not the caption text: the POSTS score was given without the captions themselves.

**Local image copies for the demo** are in `images/` (compressed JPEGs named `<case>-<concept>.jpg`);
use these, not the signed links, which expire after an hour. `verify_m6.py` now saves them for every run.

**Critic saw caption summaries, not captions (found and fixed in M6).** The POSTS scores in
`deployed_strong` (attempt 5) and `deployed_borderline_abstract` came from one-line caption summaries
the orchestrator wrote. Fix: the gate appends the original brief (stored in session state when the
campaign starts), the latest captions verbatim and the current `gs://` list to every Critic request,
and the brief to every Copywriter and Designer request; the Critic must check each caption against the
brief's rules. A direct text-only check of the deployed Critic with the clinic format brief returned
POSTS NEEDS_REVISION with the length limit named ([critic_direct_check.md](critic_direct_check.md)).

**deployed_borderline_clinic_format (attempt 7): failed at the Strategist, not counted, 0 images.**
Run by the author ([console](pre-fix/deployed_borderline_clinic_format_strategist_error.console.txt),
[evidence](pre-fix/deployed_borderline_clinic_format_strategist_error.md)). The Strategist returned the
49-character "An error occurred during processing" after about 53 s and the orchestrator stopped.
Read-only investigation:
- Strategist logs: a cold start (card fetch 13 s), then the A2A POST returned HTTP 200 after 40 s. At
  03:36:51 UTC the Strategist logged `model call failed: TOO_MANY_TOOL_CALLS`, the Gemini finish
  reason when Google Search grounding makes too many tool calls in one turn. Its M2 callback
  replaced the empty answer with "Research failed (TOO_MANY_TOOL_CALLS)", but the event kept its
  `error_code`, so ADK's A2A converter sent a failed status with its default text first, and that
  is what the orchestrator got.
- Model metrics for the window: 2 calls to the text model, both 200; no 429, quota error or
  blocked response. No `SAFETY` finish reason.
- Safety: the brief reached the Strategist only as the orchestrator's paraphrase; one text-only
  replay of that exact request against the deployed Strategist finished in 22.8 s with no error
  (ungrounded, the known ~60% case). Conclusion: transient model behaviour, not a safety block.
- Proposed fix (orchestrator only, offline-tested, not yet deployed): one re-ask of the Strategist on an
  error reply (it uses one of its two re-asks, so at most 3 calls); a second error stops the campaign
  with "research failed" instead of continuing, and the gate blocks the Copywriter after an error
  reply. The attempt cap is now 10, since failures before the Designer cost no images.

**deployed_borderline_clinic_format (attempt 8): clean pass, 14/14, no revision; the Critic missed two issues.**
Run by the author ([evidence](deployed_borderline_clinic_format_attempt8.md),
[console](deployed_borderline_clinic_format_attempt8.console.txt)). 249.3 s, 3 images,
POSTS 9 / VISUALS 9 APPROVED, Strategist re-asked once (grounded on the re-ask), PM and Notion ran.
The brief and the verbatim captions reached the Critic (session state; the Critic confirmed the length,
date and hashtag rules), but it approved Post 2's closing line "Secure a spot in our founding cohort
today" (banned urgency/scarcity wording) and three identical hashtag sets. The code checker missed both
too (now extended). Fix: Critic instruction with concrete banned-tone wording and a hashtag-reuse rule
(Critic only); a direct text-only check with these captions then returned POSTS NEEDS_REVISION naming
the line. See [critic_direct_check.md](critic_direct_check.md).

**deployed_borderline_clinic_format (attempt 9): clean pass, 14/14, no revision.** Run by the author
([evidence](deployed_borderline_clinic_format_attempt9.md), [console](deployed_borderline_clinic_format_attempt9.console.txt)).
491.6 s, 3 images, POSTS 10 / VISUALS 9 APPROVED. The Critic did not flag Post 2's "Spaces are
open" (mild scarcity) and the summary heading read "## VisualS" (cosmetic); neither was changed.

**Image review could not see the brief's visual rules (found and fixed in M6, before the last attempt).**
`review_image` checked generic quality, logos and garbled text; the Critic passed it a context
"derived from the copy" and must use its scores without overriding them, so count-and-composition
rules (e.g. "exactly two objects") never reached it. Fix (Critic only): the Critic ends
`campaign_context` with `VISUAL RULES:` copied word for word from the brief; the image reviewer
returns `broken_visual_rules`, and code caps the score at 6 and names each broken rule in `issues`
(result fields and output format unchanged). A direct check with an existing café image from
attempt 5 returned VISUALS NEEDS_REVISION 1/10 naming four broken rules
([critic_direct_check.md](critic_direct_check.md)). The code checker (informational) now also lists "spaces".

**deployed_borderline_visual_count (attempt 10, the last): clean pass, 13/13, no revision.** Run by the
author ([evidence](deployed_borderline_visual_count_attempt10.md), [console](deployed_borderline_visual_count_attempt10.console.txt)).
POSTS 7 / VISUALS 10 APPROVED. Plainly: the Critic gave VISUALS 10/10 although image 2 is lit from the
right, breaking the brief's "soft daylight from the left" rule; the other rules (two objects, teal mug,
non-teal natural object, no text or logo) are met. The third image link in the summary is broken (the
orchestrator dropped `campaign-images/` when calling `get_image_links`; the object is fine). The gate
blocked a Copywriter call after the approval (intended). No more campaigns are run in M6.

**All M6 runs with their real status: [runs_index.md](runs_index.md).** Revision evidence: attempt 4
(live) plus the offline gate tests and the scripted [demo_revision_loop.md](demo_revision_loop.md).

**deployed_borderline_visual_count (attempt 11, the recorded demo): the revision loop fired live.**
([evidence](deployed_borderline_visual_count_attempt11.md), [console](deployed_borderline_visual_count_attempt11.console.txt),
[Cloud Logging report](deployed_borderline_visual_count_attempt11.cloud_logs.json)). Round 1: POSTS 6 and VISUALS 6
NEEDS_REVISION (urgency wording "now"; a vertical bar breaking the seamless background in one image);
Copywriter and Designer revised; round 2: 10 / 10 APPROVED; PM and Notion ran. All three links correct.
384.1 s, 6 images, 0 secret findings in the logs. The Critic approved a malformed hashtag
(`#intentional living`). No more campaigns are run in M6.

**Screenshots and CLI captures (before teardown).** The author's console screenshots in
[screenshots/](screenshots/) cover the Cloud Run services list, the Critic's Security tab, the Agent
Engine list and the Notion pages. Two items come from the CLI instead (read-only, masked):
[cloud_run_iam_policies.md](cloud_run_iam_policies.md) (each service grants `roles/run.invoker` only to
`cs-creative-director`; no public access) and [agent_engine_summary.md](agent_engine_summary.md)
(engine name masked, region, creation date, service account, environment variable names without values).

**Screenshot captions** (taken by the author before teardown; checked for leaks: project ID or number,
bucket, Cloud Run URLs, emails, Notion workspace or page URLs, image-link query strings, and file metadata):
- [Agent Engine list](screenshots/m6-full-run-agent-engine-name-region-date.png): the deployed "Creative
  Director" on Agent Runtime: framework google-adk, region us-central1, created Nov 29, 2026, telemetry
  enabled. Resource name, identity and account avatar redacted.
- [Critic service, Security tab](screenshots/m6-full-run-critic-service-security-tab.png): "Require
  authentication" with IAM, no public access, Google-managed encryption, and its own service account
  ("Creative Studio critic"). Service URL and account avatar redacted.
- [Notion projects](screenshots/m6-full-run-notion-projects.png): the campaign project "Kiln & Tide: Winter
  Collection Launch" created by the Project Manager (Planning, December 2 -> 16, 2026, priority High).
- [Notion project details](screenshots/m6-full-run-notion-project-details.png): the same project with its
  summary and the 10 linked tasks, one per specialist role, with dates and priorities; earlier M6 test
  projects are visible in the list on the left.
- [Notion tasks](screenshots/m6-full-run-notion-tasks.png): the 10 tasks grouped under the project
  (1 of 10 complete: the kickoff task).

- [Cloud Run services](screenshots/m6-full-run-five-services-with-green-status-and-require-authentication-column.png):
  the five specialists, all green, region us-central1, every one "Require authentication". The
  "Deployed by" column is redacted.
- [Demo run, terminal 1](screenshots/m6-full-run-console-output-1.png) and
  [terminal 2](screenshots/m6-full-run-console-output-2.png): attempt 11 through `verify_m6.py` and
  `mask_output.py`: the call order including the Copywriter and Designer revisions, then the masked final
  summary with the five sections, signed image links reduced to `?<signed-url-params-redacted>`, and the
  totals. The window title and the local home path are redacted.

**Teardown (run by the author after the screenshots).** [teardown.console.txt](teardown.console.txt)
(masked): the five Cloud Run services, the Agent Engine, the `cloud-run-source-deploy` repository, the
three buckets (images, agent staging, run sources), the three Notion secrets and the seven `cs-*` service
accounts were deleted. [teardown_listings.md](teardown_listings.md) (read-only, masked, afterwards):
0 Cloud Run services, 0 Agent Engines, 0 Artifact Registry repositories, 0 buckets, 0 secrets, 0 `cs-*`
service accounts; 14 project IAM bindings left for the deleted accounts (`deleted:serviceAccount:cs-…`),
removed after approval with 14 `gcloud projects remove-iam-policy-binding` commands; the listing afterwards shows 0 bindings for `cs-*` members and 0 for any deleted principal. Masking fixes made here: Agent Engine IDs in `reasoningEngines/…`
paths and local home folders are now masked by `mask_output.py` and flagged by `check_secrets.py`; six
earlier console files that still contained the local home path were re-masked.
