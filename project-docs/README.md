# Project guide: reading path and story

This folder is the **project story**: what was built in each milestone, what went wrong, what was
decided and where the proof is. The [root README](../README.md) stays the practical guide for setup,
running, verification and teardown.

## Start here

**Demo video:** [full campaign run on Google Cloud, including a live revision loop](https://drive.google.com/file/d/1HreuwRRlhBezpLT6igLphpJiRVh9YPft/view?usp=sharing)

**Demo call timeline** (seconds from the start of the run; `->` is a call, `<-` its result): the
first Critic review at 192 s, the Copywriter and Designer revisions from 240 s, the second review at
288 s and the Project Manager from 327 s.

![Demo run call timeline](demo_timestamps.jpg)

**Five-step reading path**

1. **Architecture**: the two diagrams below, then the [root README's Architecture section](../README.md#architecture).
2. **The milestone table** below: one line per milestone with its PR and evidence.
3. **The M6 story** (expand it below; PR [#6](https://github.com/ujjwalbb30/Multi-Agent-Creative-Studio/pull/6)): how the deployed system was made to work and what the runs exposed.
4. **The evidence**: start with the [M6 runs index](evidence/m6/runs_index.md), then the two live revision runs
   ([attempt 4](evidence/m6/pre-fix/deployed_strong_not_approved.md), [attempt 11](evidence/m6/deployed_borderline_visual_count_attempt11.md)).
5. **The rubric map** below: each rubric row linked to the code and the evidence that supports it.

### Architecture

The orchestrator runs on Vertex AI Agent Engine and calls five specialists on IAM-only Cloud Run services
over A2A with Google ID tokens. A code gate enforces the order, the Critic's verdict and a 2-round revision cap.

```mermaid
flowchart TD
    U(["User: one campaign brief"]) --> CD

    subgraph AE["Vertex AI Agent Engine"]
        CD{{"Creative Director (orchestrator)<br/>campaign gate: call order, verdict, round cap"}}
    end

    subgraph CRUN["Cloud Run: IAM-only services, one service account each"]
        BS["Brand Strategist<br/>research with Google Search"]
        CW["Copywriter<br/>3 captions with an ADK Skill"]
        DS["Designer<br/>one image per caption"]
        CR["Critic<br/>POSTS and VISUALS verdict"]
        PM["Project Manager<br/>timeline and tasks"]
    end

    CD -- "A2A + Google ID token" --> BS
    CD -- "A2A + Google ID token" --> CW
    CD -- "A2A + Google ID token" --> DS
    CD -- "A2A + Google ID token" --> CR
    CR --> V{"Critic's verdict"}
    V -- "NEEDS_REVISION, rounds left" --> REV["Revise the Copywriter and/or the Designer<br/>with the Critic's feedback, then review again"]
    REV --> CR
    V -- "NEEDS_REVISION, cap of 2 rounds reached" --> NA(["NOT APPROVED<br/>Project Manager not called"])
    V -- "APPROVED for the current captions and images" --> SEND["Send to the Project Manager"]
    SEND -- "A2A + Google ID token" --> PM
    PM --> OUT(["Campaign: research, captions, images,<br/>review and timeline"])

    subgraph EXT["External services"]
        VT["Vertex AI Gemini<br/>text model"]
        VI["Vertex AI Gemini<br/>image model"]
        GCS[("Cloud Storage<br/>generated images")]
        NO["Notion<br/>projects and tasks"]
    end

    DS -- "generate_image tool" --> VI
    DS -- "upload, return gs:// URI" --> GCS
    CR -- "review_image reads gs:// URI" --> GCS
    PM -- "MCP" --> NO
    AE -. "all agents use the text model" .-> VT
    CRUN -.-> VT
```

The same architecture rendered with [Archify](https://github.com/tt-a1i/archify) (interactive version:
[architecture/creative-studio-architecture.html](architecture/creative-studio-architecture.html)):

![Architecture rendered with Archify](architecture/creative-studio-architecture.png)

## Milestones

PRs and tags link to GitHub. Each `milestone-N` tag points at the merge commit of that milestone's PR.

| | Goal | What was built | PR | Tag | Evidence | Verify script |
|---|---|---|---|---|---|---|
| **M1** | Environment and cloud foundation | Python 3.12 pin, `uv.lock`, `.env.example`, APIs, ADC, images bucket | [#1](https://github.com/ujjwalbb30/Multi-Agent-Creative-Studio/pull/1) | [milestone-1](https://github.com/ujjwalbb30/Multi-Agent-Creative-Studio/tree/milestone-1) | in the PR description | manual self-check commands (in the PR) |
| **M2** | Brand Strategist and Copywriter | Research-only Strategist with Google Search and a grounding warning; Copywriter loading the `instagram-copywriting` ADK Skill | [#2](https://github.com/ujjwalbb30/Multi-Agent-Creative-Studio/pull/2) | [milestone-2](https://github.com/ujjwalbb30/Multi-Agent-Creative-Studio/tree/milestone-2) | [evidence/m2](evidence/m2/README.md) | [`verify_m2.py`](../workshop/starter/scripts/verify_m2.py) |
| **M3** | Designer and image generation | `generate_image` tool calling the Gemini image model directly, ratio hint in the prompt, upload to Cloud Storage, `gs://` URI returned | [#3](https://github.com/ujjwalbb30/Multi-Agent-Creative-Studio/pull/3) | [milestone-3](https://github.com/ujjwalbb30/Multi-Agent-Creative-Studio/tree/milestone-3) | [evidence/m3](evidence/m3/README.md) | [`verify_m3.py`](../workshop/starter/scripts/verify_m3.py), [`test_m3_designer_offline.py`](../workshop/starter/scripts/test_m3_designer_offline.py) |
| **M4** | Critic and quality gate | Strict POSTS / VISUALS / OVERALL verdict, `review_image` per image, verdict guard | [#4](https://github.com/ujjwalbb30/Multi-Agent-Creative-Studio/pull/4) | [milestone-4](https://github.com/ujjwalbb30/Multi-Agent-Creative-Studio/tree/milestone-4) | [evidence/m4](evidence/m4/README.md) | [`verify_m4.py`](../workshop/starter/scripts/verify_m4.py), [`test_m4_critic_offline.py`](../workshop/starter/scripts/test_m4_critic_offline.py) |
| **M5** | Project Manager and Notion MCP | Text timeline always; optional Notion sync over MCP; error hints; argument repair; secret scan and pre-push hook | [#5](https://github.com/ujjwalbb30/Multi-Agent-Creative-Studio/pull/5) | [milestone-5](https://github.com/ujjwalbb30/Multi-Agent-Creative-Studio/tree/milestone-5) | [evidence/m5](evidence/m5/README.md) | [`verify_m5.py`](../workshop/starter/scripts/verify_m5.py), [`test_m5_pm_offline.py`](../workshop/starter/scripts/test_m5_pm_offline.py) |
| **M6** | Orchestrator, A2A and deployment | Agent Engine orchestrator, IAM-only Cloud Run specialists, campaign gate, verdict contract, re-asks, deploy and teardown scripts | [#6](https://github.com/ujjwalbb30/Multi-Agent-Creative-Studio/pull/6) | [milestone-6](https://github.com/ujjwalbb30/Multi-Agent-Creative-Studio/tree/milestone-6) | [evidence/m6](evidence/m6/README.md) | [`verify_m6.py`](../workshop/starter/scripts/verify_m6.py), [`test_m6_offline.py`](../workshop/starter/scripts/test_m6_offline.py) |

## Milestone stories

Written from the evidence notes and PRs; every number below comes from the linked evidence.

<details>
<summary><strong>M1: Environment and cloud foundation</strong></summary>

The goal was a reproducible local setup and a cloud project the agents could use. Python was pinned
to 3.12 (the course allows 3.11 or 3.12) and `uv.lock` committed. The five APIs were enabled, ADC
set up with a user login (no service-account key), and the images bucket created in the same region
as Cloud Run. Two configuration decisions carried through every later milestone:
`GOOGLE_CLOUD_LOCATION=global` is the model endpoint (it unlocks the preview models), while
`CLOUD_RUN_REGION` must be a real region. Model names, region and bucket come only from environment
variables. Evidence: the self-check commands in [PR #1](https://github.com/ujjwalbb30/Multi-Agent-Creative-Studio/pull/1), with identifiers redacted.

</details>

<details>
<summary><strong>M2: Brand Strategist and Copywriter</strong></summary>

- **The Strategist invented a source.** In an early run it answered without searching and cited a
  source that was probably invented. Fix (`b9b0855`): search every research area, cite only search
  results, and a callback that appends a visible warning when an answer has no grounding metadata.
- **Then it searched too much.** One run returned nothing: Vertex AI stopped the turn with
  `TOO_MANY_TOOL_CALLS`. Fix (`4b45aee`): 2-3 searches per area (9 in total) and a visible
  "Research failed" message instead of an empty answer.
- **It still did not always search.** On the final instruction it searched in 3 of 5 runs. Direct
  Gemini calls with the same request all searched, so there was no code difference to fix. This was
  accepted as a known gap and handed to M6 as a re-ask.
- **A check was changed after a failure, visibly.** The first "no copywriting" check failed on any
  hashtag, but trend names such as `#WaterTok` are research. It now fails only on a hashtag block;
  the outputs that triggered the change are kept in [pre-fix/](evidence/m2/pre-fix/).
- **The Copywriter** loads the ADK Skill (`load_skill`, `load_skill_resource`) and reused 42
  distinctive research terms when given grounded research ([sequence_b](evidence/m2/sequence_b.md), 12/12).

</details>

<details>
<summary><strong>M3: Designer and multimodal image generation</strong></summary>

- The image model worked on the `global` endpoint on the first call. The aspect ratio is a hint in
  the prompt, as the rubric asks: 1:1 came back 1024x1024 and 4:5 came back 928x1152, so the shapes
  are right but not Instagram's exact pixel sizes.
- A real 429 cannot be triggered on demand, so retries are proven offline against a local stub
  (429, 429, success; no retry on 403; stop after 5 attempts).
- Two images were **not committed** because the model drew real third-party branding into them (a
  bottle brand's logo, "MacBook Pro" on a laptop). That became a job for the Critic in M4.

</details>

<details>
<summary><strong>M4: Critic and quality gate</strong></summary>

- The Critic calls `review_image` for every image; it never scores images from text. A verdict
  guard recomputes the fields that follow mechanically from the reviews. It made **0 corrections** in
  live runs and is there so the orchestrator never acts on a wrong aggregate.
- **Bug found: parallel review calls lost results.** ADK runs parallel tool calls each with its own
  copy of the session state, so a shared list kept only some reviews and the guard added a false
  `[REVIEW_ERROR]`. Fix (`204c7ea`): one state key per review, plus an offline test of the merge.
- **Scores vary between runs** on borderline images (one image got 6 in one run, 8 in another).
  That is why M6 caps the revision loop instead of looping until approved.
- Every M3 image had a real flaw the Critic rejected (distorted hands, garbled text, a real logo),
  so one clean test image was generated from a simpler prompt purely to test the APPROVED path.

</details>

<details>
<summary><strong>M5: Project Manager and Notion MCP, including the token leak</strong></summary>

- **Incident: the Notion token appeared in local tool output.** One read-only call with a
  deliberately invalid database ID made the Notion MCP server (version 1.9.1) write its whole error
  object, including the `Authorization` header, to stderr. Our process inherited that stderr. Nothing
  reached the repo, evidence or a PR, and nothing was pushed. On Cloud Run the same stderr would have
  gone to Cloud Logging. Response: the token was rotated at once.
- **The fix:** the server is started as `sh -c 'exec notion-mcp-server 2>/dev/null'`; our own error
  lines are masked. A regression test starts the real server with a **fake** token and fails if the
  token, a bearer header or a full database ID appears anywhere; a control run without the wrapper
  must leak, which proves the test can see a leak. A secret scan (`check_secrets.py`) now runs as a
  pre-push hook, and the project rules forbid reading `.env` values.
- **Quoted property keys:** the model wrote `"Project name"` with literal quotes inside the key, so
  nothing was created. A narrow repair (`dcfa632`) fixed it on 16 of 16 page writes.
- **The model bypassed the configuration** in the forced-error run: it read the real Tasks database
  from a relation and wrote there. Page creation is now allowed only in the two configured databases (`1442ec3`).
- **The error cap was only advice**: the model kept trying after three errors. M6 made it a hard block.

</details>

<details>
<summary><strong>M6: Orchestrator, A2A and deployment</strong></summary>

**The gate.** The orchestrator's model chooses which tool to call, so the workflow rules live in
code: a campaign gate around every tool call. It enforces the order, sends only an approved verdict
that covers the *current* captions and images to the Project Manager, allows at most 2 revision
rounds, appends the Critic's feedback word for word, and keeps a 9-image budget per campaign. A
strict verdict parser fails closed and is tested against the Critic's own parser.

**Deployment problems, in order.**
- The first specialist deploy failed 0/5: Cloud Build's default account could not read the source.
  A dedicated build service account fixed it, followed by one retry after an IAM propagation 403.
- **The 403 and pickling bug.** The first deployed campaign got 403 on every specialist. Agent
  Engine runs the object pickled on the deploying machine, and that machine had no A2A auth setting,
  so no ID-token client was baked in. Fix (`b229e6e`, `fa517ca`): auth, URLs, timeouts, the model
  and the round cap are read at request time, with a pickle regression test that builds with one
  environment and runs with another.
- `display_image` got 403 on Agent Engine: the project-level `serviceUsageConsumer` role was
  missing, not a bucket permission (`d448771`).

**What the runs exposed** (all 11 attempts are in the [runs index](evidence/m6/runs_index.md)):
- **Ungrounded research stopped the campaign** (attempt 3). Fix: two re-asks, then continue with
  the research marked unverified (`4653a6d`, `dab5a24`). Later, a transient `TOO_MANY_TOOL_CALLS`
  (attempt 7) led to one re-ask on an error reply and a clean stop after a second error (`dfc02de`).
- **The live revision loop fired** in attempt 4: two Designer revisions, then a stop at the cap,
  NOT APPROVED, with the Project Manager kept out. The second revision's reply arrived empty, so the
  Designer's reply is now built in code from its recorded images (`4e12ba0`).
- **The blind Critic.** The orchestrator passed the Critic one-line caption summaries, not the
  captions, so POSTS scores in attempts 5 and 6 were given without seeing any caption. Fix
  (`11da787`): the gate appends the original brief and the exact captions to every Critic request.
  Direct checks then exposed missed banned-tone wording and reused hashtags (`dad9759`), and an image
  review that could not see the brief's visual rules (`de83054`).
- **The broken image link** (attempt 10). The model dropped the `campaign-images/` folder when it
  called `get_image_links`, and the tool signs any path, so one link pointed to no object. The gate
  now fills those paths from the Designer's recorded output (`779f3a0`).
- **Attempt 11, the recorded demo**: the Critic flagged urgency wording and a broken background
  rule, the Copywriter and Designer revised, the second review approved and the Project Manager ran.

**Afterwards.** A fresh-clone check of the README found three bugs (system Python in the README's
deploy commands, a dry-run that failed silently, and a teardown step that would have skipped the
Agent Engine), fixed in `e64e4f4` and `fa080a7`. Teardown left 0 resources; 14 leftover IAM bindings
for the deleted accounts were removed after approval. Three screenshots were committed before they
were checked; they were re-redacted and the branch history rewritten.

</details>

## Rubric map

| Rubric row | Code | Evidence |
|---|---|---|
| 1. Multi-Agent Orchestration & Workflow | [creative_director/agent.py](../workshop/starter/agents/creative_director/agent.py), [campaign_gate.py](../workshop/starter/agents/creative_director/campaign_gate.py), [prompt.py](../workshop/starter/agents/creative_director/prompt.py) | [runs index](evidence/m6/runs_index.md), [attempt 11](evidence/m6/deployed_borderline_visual_count_attempt11.md) |
| 2. Quality Gate & Revision Loop | [critic/agent.py](../workshop/starter/agents/critic/agent.py), [critic/verdict.py](../workshop/starter/agents/critic/verdict.py), [image_review_tool.py](../workshop/starter/agents/critic/image_review_tool.py), [verdict_contract.py](../workshop/starter/agents/creative_director/verdict_contract.py) | [M4 evidence](evidence/m4/README.md), [attempt 4](evidence/m6/pre-fix/deployed_strong_not_approved.md), [attempt 11](evidence/m6/deployed_borderline_visual_count_attempt11.md), [scripted demo](evidence/m6/demo_revision_loop.md), [direct Critic checks](evidence/m6/critic_direct_check.md) |
| 3. A2A Communication & Distributed Architecture | [campaign_gate.py](../workshop/starter/agents/creative_director/campaign_gate.py) (authenticated A2A client), [deploy_all_specialists.py](../workshop/starter/deploy/deploy_all_specialists.py) | [Cloud Run IAM policies](evidence/m6/cloud_run_iam_policies.md), [Agent Engine summary](evidence/m6/agent_engine_summary.md), [local A2A run](evidence/m6/local_a2a.md) |
| 4. Multimodal Image Generation (Designer) | [designer/image_gen_tool.py](../workshop/starter/agents/designer/image_gen_tool.py), [designer/agent.py](../workshop/starter/agents/designer/agent.py) | [M3 evidence](evidence/m3/README.md), [M6 images](evidence/m6/images/) |
| 5. ADK Skills & MCP Integration | [copywriter/agent.py](../workshop/starter/agents/copywriter/agent.py), [the Skill](../workshop/starter/agents/copywriter/skills/instagram-copywriting/SKILL.md), [project_manager/agent.py](../workshop/starter/agents/project_manager/agent.py) | [M2 evidence](evidence/m2/README.md), [M5 evidence](evidence/m5/README.md), [Notion screenshots](#screenshots) |
| 6. Reliability & Verification | [creative_director/retry.py](../workshop/starter/agents/creative_director/retry.py) and each agent's `retry.py`, re-asks in [campaign_gate.py](../workshop/starter/agents/creative_director/campaign_gate.py) | [test_m6_offline.py](../workshop/starter/scripts/test_m6_offline.py), [Strategist grounding study](evidence/m6/strategist_grounding.md), [Cloud Logging report](evidence/m6/deployed_borderline_visual_count_attempt11.cloud_logs.json) |
| 7. Deployment, Code Quality & Documentation | [deploy_all_specialists.py](../workshop/starter/deploy/deploy_all_specialists.py), [deploy_orchestrator.py](../workshop/starter/deploy/deploy_orchestrator.py), [teardown_gcp.sh](../workshop/starter/deploy/teardown_gcp.sh), [.env.example](../workshop/starter/.env.example), a Dockerfile per specialist (e.g. [designer](../workshop/starter/agents/designer/Dockerfile)) | [fresh-clone check](evidence/m6/fresh_clone_check.md), [teardown listings](evidence/m6/teardown_listings.md), [root README](../README.md), demo video above, [PR #6](https://github.com/ujjwalbb30/Multi-Agent-Creative-Studio/pull/6) |

## Evidence guide

- **[M6 runs index](evidence/m6/runs_index.md)**: all 11 deployed attempts with their real status
  (8 counted, 3 failed and not counted), verdicts, revision rounds and links.
- **Live revision runs**: [attempt 4](evidence/m6/pre-fix/deployed_strong_not_approved.md) (two
  Designer rounds, stopped at the cap, NOT APPROVED) and
  [attempt 11](evidence/m6/deployed_borderline_visual_count_attempt11.md) (Copywriter and Designer
  revised, then approved).
- **[Scripted demo](evidence/m6/demo_revision_loop.md)**: the real gate and orchestrator tool code
  with stub specialists, labelled as scripted (`scripts/demo_revision_loop.py`, no cloud calls).
- **[Direct Critic checks](evidence/m6/critic_direct_check.md)**: three checks of the deployed Critic
  with no campaign and no image generation.
- **Per-milestone evidence**: [M2](evidence/m2/README.md), [M3](evidence/m3/README.md),
  [M4](evidence/m4/README.md), [M5](evidence/m5/README.md), [M6](evidence/m6/README.md).

### Screenshots

**M6, before teardown** (redacted by the author, checked before commit):

![Cloud Run services, all requiring authentication](evidence/m6/screenshots/m6-full-run-five-services-with-green-status-and-require-authentication-column.png)
![Critic service, Security tab](evidence/m6/screenshots/m6-full-run-critic-service-security-tab.png)
![Agent Engine deployment](evidence/m6/screenshots/m6-full-run-agent-engine-name-region-date.png)
![Demo run, terminal 1](evidence/m6/screenshots/m6-full-run-console-output-1.png)
![Demo run, terminal 2](evidence/m6/screenshots/m6-full-run-console-output-2.png)
![Notion project with linked tasks](evidence/m6/screenshots/m6-full-run-notion-project-details.png)

**Earlier milestones:**

![M2: Strategist sections](evidence/m2/screenshots/m2-02-strategist-sections.png)
![M2: Copywriter loading the Skill](evidence/m2/screenshots/m2-05-copywriter-skill-calls.png)
![M3: generated image, caption 1](evidence/m3/screenshots/m3-02-caption1-portrait.jpg)
![M4: strong campaign approved](evidence/m4/screenshots/m4-01-strong-approved.jpg)
![M4: weak campaign, NEEDS_REVISION](evidence/m4/screenshots/m4-02-weak-needs-revision.jpg)
![M5: Notion project page with linked tasks](evidence/m5/screenshots/m5-02-project-page-linked-tasks.jpg)

## Limitations, cost and budget, teardown

- **Known limitations** (Strategist grounding, Critic misses, image-link expiry): see the
  [root README's Known Limitations](../README.md#known-limitations) and [Future Work](../README.md#future-work).
- **Cost and budget**: measured usage per campaign, the budgets used in each milestone and what keeps
  billing while deployed are in the [root README's Cost Notes](../README.md#cost-notes).
- **Teardown**: the command is in the [root README's Running the App](../README.md#running-the-app);
  what it removed and the listings afterwards are in [teardown_listings.md](evidence/m6/teardown_listings.md).
