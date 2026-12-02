# M6 runs index

Real status of every M6 campaign attempt (and the one image-only check), from `run_log.json` and each
run's JSON evidence. "Counted" follows the M6 budget rules: 403 runs and runs that stop before the
Designer with 0 images are not counted. Totals: **8 of 8 counted campaigns, 11 of 11 attempts, 32 of 36
images**. All deployed runs: Agent Engine orchestrator, Cloud Run specialists with IAM auth, Notion on.

| # | Run | Evidence | Checks | Images | Verdicts (POSTS / VISUALS) | Revision rounds | PM | Status |
|---|---|---|---|---|---|---|---|---|
| 1 | local_a2a | [local_a2a.md](local_a2a.md) | 12/12 | 3 | 8 / 8 approved | 0 | yes (Notion off) | counted; pass |
| 2 | deployed_strong | [pre-fix/deployed_strong.md](pre-fix/deployed_strong.md) | 7/12 | 0 | none | 0 | no | **failed**, not counted: 403 on every specialist card (no auth client in the pickled agent); fixed in `b229e6e` |
| 3 | deployed_strong | [pre-fix/deployed_strong_ungrounded.md](pre-fix/deployed_strong_ungrounded.md) | 7/12 | 0 | none | 0 | no | **failed**, not counted: Strategist ungrounded twice, orchestrator stopped; fixed by the unverified-continue note and a second re-ask |
| 4 | deployed_strong | [pre-fix/deployed_strong_not_approved.md](pre-fix/deployed_strong_not_approved.md) | 11/12 | 7 | 8 / 6, then 10 / 6 (NEEDS_REVISION) | **2** | no (gate) | counted; **the live revision loop**: two Designer revisions, stopped at the cap NOT APPROVED; second revision's reply empty (fixed after) |
| - | constraint check image | [images/constraint_check_story_of_the_batch.jpg](images/constraint_check_story_of_the_batch.jpg) | - | 1 | - | - | - | image-only check of the prompt constraints (counts toward images only) |
| 5 | deployed_strong | [deployed_strong.md](deployed_strong.md) | 12/12 | 3 | 9 / 8 approved | 0 | yes | counted; clean pass (POSTS scored from caption summaries, fixed later) |
| 6 | deployed_borderline_abstract | [deployed_borderline_abstract.md](deployed_borderline_abstract.md) | 13/13 | 3 | 9 / 9 approved | 0 | yes | counted; clean pass (POSTS scored from caption summaries, fixed after) |
| 7 | deployed_borderline_clinic_format | [pre-fix/…_strategist_error.md](pre-fix/deployed_borderline_clinic_format_strategist_error.md) | 11/14 | 0 | none | 0 | no | **failed**, not counted: Strategist TOO_MANY_TOOL_CALLS (transient); Strategist error re-ask added after |
| 8 | deployed_borderline_clinic_format | […_attempt8.md](deployed_borderline_clinic_format_attempt8.md) | 14/14 | 3 | 9 / 9 approved | 0 | yes | counted; clean pass; **Critic missed** "Secure a spot … today" and identical hashtag sets (Critic fixed after) |
| 9 | deployed_borderline_clinic_format | […_attempt9.md](deployed_borderline_clinic_format_attempt9.md) | 14/14 | 3 | 10 / 9 approved | 0 | yes | counted; clean pass; **Critic missed** "Spaces are open" (mild scarcity) |
| 10 | deployed_borderline_visual_count | [deployed_borderline_visual_count.md](deployed_borderline_visual_count_attempt10.md) | 13/13 | 3 | 7 / 10 approved | 0 | yes | counted; clean pass; **VISUALS 10/10 although image 2 is lit from the right**; third summary link broken (folder dropped) |
| 11 | deployed_borderline_visual_count (recorded demo) | [deployed_borderline_visual_count_attempt11.md](deployed_borderline_visual_count_attempt11.md) | 13/13 | 6 | 6 / 6 (NEEDS_REVISION), then 10 / 10 approved | **1** | yes | counted; **the live revision loop**: Copywriter and Designer revised, approved on the second review; all links correct; Critic approved a malformed hashtag `#intentional living` |

**Revision-loop evidence.** The loop fired live in **attempt 4** (two Designer rounds, stopped at the
cap NOT APPROVED, PM kept out by the gate) and **attempt 11** (Critic -> Copywriter revision -> Designer
revision -> Critic approved -> PM). Attempts 6, 8, 9 and 10 used briefs designed to need a revision but
passed on the first review. The loop is also shown offline: the gate tests in
`scripts/test_m6_offline.py` and the scripted demo [demo_revision_loop.md](demo_revision_loop.md)
(real gate and orchestrator tool code, stub specialists).

**Direct Critic checks** (no campaign, no image generation): [critic_direct_check.md](critic_direct_check.md).
