"""Multimodal image review tool. Loads image from GCS via Part.from_uri()."""
import os
from typing import Literal, Optional

from google import genai
from google.genai import types
from pydantic import BaseModel, Field
try:
    from .retry import REVIEW_HTTP_OPTIONS
except ImportError:
    from retry import REVIEW_HTTP_OPTIONS

# Same threshold as the Critic's scoring guide: 7 and above is APPROVED.
APPROVAL_THRESHOLD = 7
# A broken brief visual rule caps the score (fixed rule, applied in code).
BROKEN_RULE_MAX_SCORE = 6


def apply_visual_rules(review: "_GeminiReview") -> tuple[int, str]:
    """Score and issues after the brief's visual rules: a broken rule caps the score at 6 and is named."""
    broken = [r.strip() for r in review.broken_visual_rules if r and r.strip()]
    if not broken:
        return review.score, review.issues
    named = "; ".join(f"Broken visual rule: {r}" for r in broken)
    issues = named if (review.issues or "").strip() in ("", "None") else f"{named}; {review.issues}"
    return min(review.score, BROKEN_RULE_MAX_SCORE), issues


class _GeminiReview(BaseModel):
    """Internal schema used to force structured JSON output from Gemini."""
    score: int = Field(ge=1, le=10, description="Quality score from 1 to 10")
    approval_status: Literal["APPROVED", "NEEDS_REVISION"]
    what_works: str = Field(description="Specific visual strengths observed in the image")
    issues: str = Field(description="Specific problems identified, or 'None' if approved")
    suggestions: str = Field(description="Concrete improvements if NEEDS_REVISION, or 'None' if approved")
    broken_visual_rules: list[str] = Field(
        default_factory=list,
        description="Each VISUAL RULE from the campaign context that this image breaks, with what you see "
                    "(e.g. 'exactly two objects - there are four: mug, saucer, beans, spoon'); empty if none")


class ImageReviewResult(BaseModel):
    """Structured result returned to the Critic agent by the review_image tool."""
    status: Literal["success", "error"]
    concept_name: str
    gcs_uri: Optional[str] = None
    score: Optional[int] = None
    approval_status: Optional[Literal["APPROVED", "NEEDS_REVISION"]] = None
    what_works: Optional[str] = None
    issues: Optional[str] = None
    suggestions: Optional[str] = None
    # Set when the model's approval_status disagreed with its own score.
    status_overridden: Optional[bool] = None
    model_approval_status: Optional[Literal["APPROVED", "NEEDS_REVISION"]] = None
    error: Optional[str] = None


def status_for_score(score: int) -> Literal["APPROVED", "NEEDS_REVISION"]:
    return "APPROVED" if score >= APPROVAL_THRESHOLD else "NEEDS_REVISION"


async def review_image(gcs_uri: str, concept_name: str, campaign_context: str) -> dict:
    """
    Review an image stored in GCS using Gemini multimodal.

    Vertex AI fetches the image from GCS server-side - no GCS credentials needed
    on the Critic container.

    Args:
        gcs_uri: GCS URI of the image (gs://bucket/path.png)
        concept_name: Name/label for this image concept
        campaign_context: Brief describing the campaign, brand voice, target audience

    Returns:
        A dict (ImageReviewResult fields) with score (1-10), approval_status
        (APPROVED/NEEDS_REVISION) and structured feedback. On error, status="error"
        and error contains the message.
    """
    project_id = os.environ.get("GOOGLE_CLOUD_PROJECT")
    location = os.environ.get("GOOGLE_CLOUD_LOCATION", "global")
    model = os.environ.get("GEMINI_MODEL")

    def error(message: str) -> dict:
        return ImageReviewResult(status="error", concept_name=concept_name, gcs_uri=gcs_uri,
                                 error=message).model_dump(exclude_none=True)

    if not model:
        return error("GEMINI_MODEL env var not set")
    if not (gcs_uri or "").startswith("gs://"):
        return error(f"Not a GCS URI: {gcs_uri!r}")

    try:
        client = genai.Client(vertexai=True, project=project_id, location=location)

        # Infer mime type from the GCS URI extension
        ext = gcs_uri.rsplit(".", 1)[-1].lower() if "." in gcs_uri else "png"
        mime_map = {"jpg": "image/jpeg", "jpeg": "image/jpeg", "webp": "image/webp"}
        mime_type = mime_map.get(ext, "image/png")

        # Vertex AI fetches the image server-side - no GCS credentials needed here.
        image_part = types.Part.from_uri(file_uri=gcs_uri, mime_type=mime_type)

        prompt = f"""You are reviewing an AI-generated image for an Instagram campaign.

Campaign context: {campaign_context}
Concept name: {concept_name}

Evaluate this image on:
- Visual quality and composition
- Brand alignment and audience fit
- Instagram platform suitability
- Visual-copy alignment potential
- Real brand logos or trademarks (other than the campaign's own brand): flag any you can see
- Garbled or misspelled text anywhere in the image: flag it

If the campaign context contains VISUAL RULES, check every rule by looking at the image: count the
objects, check their colours, the background, the light and anything extra in the frame. List each
broken rule in broken_visual_rules with what you see. Any broken rule means a score of 6 or lower.

Scoring guide:
- 9-10: APPROVED (exceptional)
- 7-8:  APPROVED (good, minor polish only)
- 5-6:  NEEDS_REVISION (has potential but needs improvement)
- 1-4:  NEEDS_REVISION (significant issues)
"""

        # Async client so the review does not block the event loop.
        response = await client.aio.models.generate_content(
            model=model,
            contents=[image_part, prompt],
            config=types.GenerateContentConfig(
                response_schema=_GeminiReview,
                response_mime_type="application/json",
                http_options=REVIEW_HTTP_OPTIONS,
            ),
        )

        review = _GeminiReview.model_validate_json(response.text)
        score, issues = apply_visual_rules(review)
        if score != review.score:
            review.score, review.approval_status = score, status_for_score(score)
        review.issues = issues
        result = ImageReviewResult(status="success", concept_name=concept_name, gcs_uri=gcs_uri,
                                   **review.model_dump(exclude={"broken_visual_rules"}))
        # The status always follows the score (fixed rule, not a re-score).
        expected = status_for_score(review.score)
        if review.approval_status != expected:
            result.status_overridden = True
            result.model_approval_status = review.approval_status
            result.approval_status = expected
        # Plain dict: ADK wraps non-dict tool results as {"result": <object>}.
        return result.model_dump(exclude_none=True)

    except Exception as e:
        return error(f"{type(e).__name__}: {e}")
