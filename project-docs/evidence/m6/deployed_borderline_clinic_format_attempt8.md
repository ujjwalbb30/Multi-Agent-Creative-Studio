# Deployed, borderline brief: clinic cybersecurity with checkable format rules

> **Accepted as a clean pass (14/14, no revision). Findings (checked in M6 against the engine logs, session state and the code checker):**
> 1. The brief's constraints and the verbatim captions reached the Critic as designed: the session state holds `cd_campaign_brief` equal to the brief verbatim and the Copywriter output the gate appends; the Critic's reply confirms the format rules (length, date, hashtags). The Critic service does not log request bodies, so this is shown through state and code, not a request log.
> 2. The Critic approved POSTS 9/10 but missed that Post 2's closing line ("Secure a spot in our founding cohort today") breaks the brief's no-urgency/scarcity rule (that rule was only in the gate-appended brief, not in the orchestrator's own request), and that all three posts reuse an identical set of 7 hashtags.
> 3. The code checker (informational) also found no violations in this run: its phrase list had no "today"/"secure a spot" and it did not compare hashtag sets. Extended afterwards, it reports `caption 2: phrases ['today', 'secure a spot']` and `captions [1, 2, 3]: identical hashtag set`.
> 4. Fix: the Critic's instruction now checks banned tones against concrete wording (closing line and CTA included) and flags identical hashtag sets; a direct text-only check with these captions returned POSTS NEEDS_REVISION naming Post 2's closing line ([critic_direct_check.md](critic_direct_check.md)).

Run 2026-11-30T22:56:00, commit `9ef6d2e`, 249.3 s, 3 images, 8 orchestrator model calls.

## Checks

- PASS: captured output has no Notion token, bearer header or Notion IDs
- PASS: pipeline order: Strategist -> Copywriter -> Designer -> Critic (['brand_strategist', 'copywriter', 'designer', 'critic', 'project_manager'])
- PASS: every Critic verdict parsed by the contract (1 verdicts)
- PASS: revision rounds within the cap (2) (0 used)
- PASS: PM ran only with an approving verdict for the current work (PM outputs: 1)
- PASS: ends approved with a timeline, or stops clearly as not approved (approved=True, PM=1)
- PASS: images generated and present in the bucket (3 images)
- PASS: at most 9 images in this campaign (3)
- PASS: final response has the five sections (## Research, Captions, Visuals, Critic Review, Timeline) (missing: [])
- PASS: gate blocks (informational) (0 blocked calls)
- PASS: format rules per Copywriter version, checked in code (informational: did the Critic catch what the code catches?) (v1: no violations)
- PASS: revision loop fired (informational: the purpose of the borderline brief) (0 revision rounds; verdicts [(9, 'APPROVED', 9, 'APPROVED')])
- PASS: stream completed without error
- PASS: duration and streaming vs Agent Engine's request limit (informational) (249.3 s total, 15 events, first event after 4.1 s, longest gap 48.9 s)

## Critic verdicts per round

| # | reviewed | POSTS | VISUALS | All Approved |
|---|---|---|---|---|
| 1 | captions v1, images v1 | 9 APPROVED | 9 APPROVED | YES |

## Agent calls (seconds from start)

-     4.1 s call   `brand_strategist`
-    42.9 s result `brand_strategist`
-    46.2 s call   `copywriter`
-    85.7 s result `copywriter`
-    89.3 s call   `designer`
-   134.6 s result `designer`
-   137.6 s call   `display_image`
-   137.6 s call   `display_image`
-   137.6 s call   `display_image`
-   138.3 s result `display_image`
-   138.3 s result `display_image`
-   138.3 s result `display_image`
-   142.7 s call   `critic`
-   178.1 s result `critic`
-   180.6 s call   `get_image_links`
-   181.0 s result `get_image_links`
-   189.1 s call   `project_manager`
-   238.0 s result `project_manager`

## Agent cards


## Re-asks (1)

- {'reason': 'Your previous answer was not grounded in Google Search results. Before answering, call the google_search tool for each r', 'agent': 'brand_strategist'}

## Images

- `gs://<GCS_IMAGES_BUCKET>/campaign-images/caption1_resilience_standard-ca97ee80.png`
- `gs://<GCS_IMAGES_BUCKET>/campaign-images/caption2_beyond_basics-c9d84f6e.png`
- `gs://<GCS_IMAGES_BUCKET>/campaign-images/caption3_founding_cohort-e4983090.png`

## Final response

✓ Project plan complete. Timeline created.

Compiling final campaign presentation...

***

## Research
Our Brand Strategist identified that small Ohio-based independent clinics (2–15 staff) are increasingly viewing cybersecurity as a "cost-offset tool" that can lower insurance premiums by up to 66%. The market is shifting from "compliance only" to "patient safety" and "clinical continuity." Key competitors in Ohio (like Expedient and Astute) focus on "IT Support," leaving a gap for Halden Shield to lead with a "security-first" managed service using a calm, clinical tone. The strategy focuses on "resilience over perfection" and positioning the pilot as a "founding cohort."

## Captions
**Post 1: The Resilience Standard**
Resilience isn't about avoiding every storm; it's about the steady hand that keeps you moving. For Ohio’s independent clinics, clinical continuity is the priority. Halden Shield offers the managed ease your staff needs to focus on daily operations without the noise. Our free pilot cohort begins 11 January 2027. Join our founding group to build a stronger foundation for your practice.
.
#OhioClinics #PracticeManagement #OhioDentistry #OfficeManagerLife #ClinicOperations #CyberResilience #MedicalPractice

**Post 2: Beyond the Basics**
3 ways a steady security partner supports your clinic’s bottom line: 
1. It ensures clinical continuity through a resilient framework. 
2. It provides managed ease, freeing your team for vital tasks. 
3. It may help lower your professional insurance premiums. 
Our pilot cohort for Ohio-based practices starts 11 January 2027. Secure a spot in our founding cohort today.
.
#OhioClinics #PracticeManagement #OhioDentistry #OfficeManagerLife #ClinicOperations #CyberResilience #MedicalPractice

**Post 3: The Founding Cohort**
To the office managers keeping Ohio's independent clinics running: we’re here to help. You manage the logistics so the clinic thrives. Halden Shield is looking for a founding cohort to join our managed cybersecurity pilot starting 11 January 2027. We offer a calm, plain-spoken partnership focused on your clinic's continuity. Let's strengthen our local community together.
.
#OhioClinics #PracticeManagement #OhioDentistry #OfficeManagerLife #ClinicOperations #CyberResilience #MedicalPractice

## Visuals
- [The Resilience Standard](https://storage.googleapis.com/<GCS_IMAGES_BUCKET>/campaign-images/caption1_resilience_standard-ca97ee80.png?<signed-url-params-redacted>)
- [Beyond the Basics](https://storage.googleapis.com/<GCS_IMAGES_BUCKET>/campaign-images/caption2_beyond_basics-c9d84f6e.png?<signed-url-params-redacted>)
- [The Founding Cohort](https://storage.googleapis.com/<GCS_IMAGES_BUCKET>/campaign-images/caption3_founding_cohort-e4983090.png?<signed-url-params-redacted>)

## Critic Review
**POSTS REVIEW:** Score: 9/10, Status: APPROVED. The copy maintains a consistent, calm, and professional tone that speaks directly to the logistical concerns of office managers without resorting to fear. All formatting constraints were met perfectly.
**VISUALS REVIEW:** Score: 9/10, Status: APPROVED. All three concepts successfully translate the "calm and reassuring" brief into a clean, bright, and professional aesthetic. All images strictly adhere to the safety rules by omitting patients and sensitive data.
**OVERALL ASSESSMENT:** All Approved: YES, Overall Score: 9/10.

## Timeline
- **Strategy:** 2026-12-01 to 2026-12-04
- **Creation:** 2026-12-05 to 2026-12-15
- **Review:** 2026-12-16 to 2026-12-22
- **Launch Phase:** 2026-12-23 to 2027-01-11
- **Key Milestone:** 2027-01-11 - Pilot cohort start date.
