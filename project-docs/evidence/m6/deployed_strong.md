# Deployed: Agent Engine orchestrator + Cloud Run specialists (IAM auth, Notion on), strong brief

> **Note (found and fixed in M6):** in this run the Critic's POSTS score came from caption *summaries* written by the orchestrator, not the full captions (shown in the engine logs for the abstract run; this run used the same prompt). Since commit after `afb9155`, the gate appends the original brief, the verbatim captions and the current image list to every Critic request, and the Critic checks each caption against the brief's rules. See [critic_direct_check.md](critic_direct_check.md).

Run 2026-11-30T15:37:54, commit `d448771 (uncommitted changes)`, 374.0 s, 3 images, 8 orchestrator model calls.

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
- PASS: stream completed without error
- PASS: duration and streaming vs Agent Engine's request limit (informational) (374.0 s total, 15 events, first event after 3.5 s, longest gap 121.3 s)

## Critic verdicts per round

| # | reviewed | POSTS | VISUALS | All Approved |
|---|---|---|---|---|
| 1 | captions v1, images v1 | 9 APPROVED | 8 APPROVED | YES |

## Agent calls (seconds from start)

-     3.5 s call   `brand_strategist`
-    91.6 s result `brand_strategist`
-    94.2 s call   `copywriter`
-   124.8 s result `copywriter`
-   127.9 s call   `designer`
-   249.3 s result `designer`
-   251.2 s call   `display_image`
-   251.2 s call   `display_image`
-   251.2 s call   `display_image`
-   251.8 s result `display_image`
-   251.8 s result `display_image`
-   251.8 s result `display_image`
-   254.5 s call   `critic`
-   293.9 s result `critic`
-   296.2 s call   `get_image_links`
-   296.5 s result `get_image_links`
-   304.5 s call   `project_manager`
-   362.6 s result `project_manager`

## Agent cards


## Re-asks (3)

- {'reason': 'Your previous answer was not grounded in Google Search results. Before answering, call the google_search tool for each r', 'agent': 'brand_strategist'}
- {'final': True, 'agent': 'brand_strategist', 'reason': 'Your previous answer was not grounded in Google Search results. Before answering, call the google_search tool for each r'}
- {'agent': 'brand_strategist', 'reason': 'Your previous answer was not grounded in Google Search results. Before answering, call the google_search tool for each r'}

## Images

- `gs://<GCS_IMAGES_BUCKET>/campaign-images/deep_work_audit-73afe544.png`
- `gs://<GCS_IMAGES_BUCKET>/campaign-images/morning_sanctuary-a704ddcc.png`
- `gs://<GCS_IMAGES_BUCKET>/campaign-images/neighborhood_third_space-47ff71c8.png`

## Final response

✓ Project plan complete. The timeline and task list for Ember & Oak's Instagram campaign are ready.

Here is the complete campaign package:

## Research
(Note: Research unverified)
*   **Target Audience:** Young professionals (25–40) in Austin seeking "productivity-focused sanctuaries" to escape home distractions.
*   **Competitive Gap:** While competitors like Greater Goods or Radio Coffee focus on education or high-energy social scenes, Ember & Oak can win by offering "crafted silence" and premium work amenities.
*   **Key Trends:** #SlowMorningAustin, "Deep Work" spaces, and "Work-from-Cafe" audits.
*   **Strategic Pivot:** Position as the "Premium Focus Hub" of Austin, highlighting fiber speeds, acoustics, and ergonomic comfort.

## Captions

**Post 1: [The Morning Sanctuary]**
Your most productive hour shouldn’t feel like a chore. At Ember & Oak, we believe the transition from "morning" to "work" should be a ritual, not a rush. We’ve traded the chaotic clatter of typical coffee shops for a sanctuary of crafted silence. Imagine a space where the aroma of small-batch beans meets an acoustic profile designed for deep, uninterrupted flow. It’s about more than just caffeine; it’s about reclaiming your focus in a room that respects it.
*   **Hashtags:** #SlowMorningAustin #AustinCoffee #ATXWorkLife #EmberAndOak #CoffeeRoastery #DeepWork #AustinTexas #WorkFromAnywhere
*   **CTA:** Save this for the next morning you need a total focus reset.

**Post 2: [The Deep Work Audit]**
3 things your home office is missing (that we have on tap). If you’ve been struggling to hit that afternoon deadline, it might not be your motivation. It’s likely your environment. We ran an audit on what makes a "Third Space" actually work for Austin’s remote community:
1. **High-Speed Fiber:** Seamless video calls without the lag.
2. **Intentional Acoustics:** A curated soundscape that blocks distractions, not your thoughts.
3. **Ergonomic Craft:** Seating designed for long-haul projects, paired with plenty of natural Texas light.
Everything you need for a premium focus session, with a perfect pour-over within arm’s reach.
*   **Hashtags:** #AustinRemoteWork #ATXCoffee #WorkFromCafe #SlowMorningAustin #ProductivityHacks #AustinCreatives #ATXLocal #CoffeeCulture
*   **CTA:** Send this to a friend who needs a change of scenery this week.

**Post 3: [Your Neighborhood Third Space]**
To the Austin remote workers who crave a community, not just a cubicle. We know the feeling of staring at the same four walls by Wednesday. That’s why we built Ember & Oak to be your living room away from home. We’re more than a roastery; we’re a gathering spot for the thinkers, the builders, and the dreamers who make this city move. Whether you’re here for the fiber-optic speeds or the familiar face behind the bar, you’re part of the craft here. Come for the coffee, stay for the connection.
*   **Hashtags:** #EmberAndOak #AustinTX #CommunityFirst #SlowMorningAustin #ATXLocal #ThirdSpace #AustinLiving #CoffeeCommunity
*   **CTA:** Tell us in the comments—what’s your go-to beverage for a deep work session?

## Visuals
*   [The Morning Sanctuary](https://storage.googleapis.com/<GCS_IMAGES_BUCKET>/campaign-images/morning_sanctuary-a704ddcc.png?<signed-url-params-redacted>)
*   [The Deep Work Audit](https://storage.googleapis.com/<GCS_IMAGES_BUCKET>/campaign-images/deep_work_audit-73afe544.png?<signed-url-params-redacted>)
*   [Your Neighborhood Third Space](https://storage.googleapis.com/<GCS_IMAGES_BUCKET>/campaign-images/neighborhood_third_space-47ff71c8.png?<signed-url-params-redacted>)

## Critic Review
**POSTS REVIEW:** Score: 9/10, Status: APPROVED
*   **Issues:** None.
*   **Suggestions:** Ensure "The Deep Work Audit" includes a specific CTA for weekday bookings.

**VISUALS REVIEW:** Score: 8/10, Status: APPROVED
*   **Issues:** Minor AI artifacts on the laptop keyboard and some anatomical inaccuracies in the customer's hand.
*   **Suggestions:** Refine the "Neighborhood Third Space" image to fix hand anatomy and clarify the name tag text.

**OVERALL ASSESSMENT:** All Approved: YES, Overall Score: 8/10

## Timeline
*   **Strategy & Planning:** 2026-11-30 to 2026-12-01
*   **Content Production:** 2026-12-02 to 2026-12-03
*   **Review & Scheduling:** 2026-12-04 to 2026-12-05
*   **Campaign Launch:** 2026-12-07 (Post 1), 2026-12-09 (Post 2), 2026-12-11 (Post 3)
*   **Engagement & Reporting:** 2026-12-12 to 2026-12-14
