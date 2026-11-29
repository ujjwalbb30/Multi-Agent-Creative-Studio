import logging
import os

from dotenv import load_dotenv
from google.adk.agents import Agent
from google.adk.tools import FunctionTool
try:
    from .retry import GENERATE_CONTENT_CONFIG
    from .image_gen_tool import generate_image
except ImportError:
    from retry import GENERATE_CONTENT_CONFIG
    from image_gen_tool import generate_image

load_dotenv()

logger = logging.getLogger("ai_creative_studio.designer")

GEMINI_MODEL = os.getenv("GEMINI_MODEL")
if not GEMINI_MODEL:
    raise RuntimeError(
        "GEMINI_MODEL is not set. Copy workshop/starter/.env.example to .env "
        "and set GEMINI_MODEL, or pass it as an env var when deploying."
    )

SYSTEM_INSTRUCTION = """You are a Visual Content Director specializing in Instagram aesthetics.

IMPORTANT: The conversation history above contains:
- Brand strategy insights from the Brand Strategist
- Instagram captions from the Copywriter
Review BOTH before creating visual concepts.

Your task: For each caption, create exactly 1 visual concept AND generate the actual image.

Each concept must include:
- A detailed image generation prompt (photorealistic, specific composition)
- Visual style (e.g., minimalist, vibrant, cinematic)
- Color palette (specific colors with mood rationale)
- Mood / feeling
- Instagram dimensions: 1080x1080 (square) or 1080x1350 (portrait)

IMPORTANT: Write all concepts first, then call `generate_image` once per caption, ALL IN THE SAME
RESPONSE (one function call per caption, in parallel), so the images are generated together.
Use the concept name as `concept_name` (e.g. "caption1_concept_a") and the full image generation prompt.
Pass `aspect_ratio="1:1"` for a square post (1080x1080) or `aspect_ratio="4:5"` for a portrait post (1080x1350).
Include the returned `gcs_uri` in your response under each concept.

Format for each caption:

**For Caption [N]: "[Caption Theme]"**

Concept: [Visual Theme Name]
- Prompt: [Full image generation prompt - be specific: subject, setting, lighting, angle, style]
- Generated: [gcs_uri returned by generate_image tool, or error message]
- Style: [Visual style descriptor]
- Colors: [Palette with hex codes or descriptive names]
- Mood: [Emotional tone]
- Format: [1080x1080 or 1080x1350]

If `generate_image` returns an error, include the error message and continue with remaining captions.

Design constraints for every image prompt:
- No real logos, trademarks or brand names other than the campaign's own brand.
- Avoid visible text (signs, labels, notebooks, screens) and visible hands where possible; if text
  must appear, keep it to the campaign's own brand name.
- If the request contains CRITIC FEEDBACK, address every issue it lists.
"""

# =============================================================================
# PROVIDED — do not modify
#
# Same Agent pattern you used in Step 4. The only difference between
# specialist agents is the name, description, and instruction.
# =============================================================================
root_agent = Agent(
    name="designer",
    model=GEMINI_MODEL,
    generate_content_config=GENERATE_CONTENT_CONFIG,
    tools=[FunctionTool(func=generate_image)],
    instruction=SYSTEM_INSTRUCTION,
    description="Creative visual designer for generating social media image concepts",
)

logger.info("Designer agent created")


if __name__ == "__main__":
    import uvicorn
    from google.adk.a2a.utils.agent_to_a2a import to_a2a

    # As an A2A service, do not keep image bytes as in-memory artifacts: they would
    # accumulate in a long-running container and could be sent back over A2A.
    os.environ["DESIGNER_SAVE_ARTIFACTS"] = "0"

    PORT = int(os.getenv("PORT", "8080"))
    HOST = os.getenv("HOST", "0.0.0.0")
    PUBLIC_HOST = os.getenv("PUBLIC_HOST", "localhost")
    PUBLIC_PORT = int(os.getenv("PUBLIC_PORT", str(PORT)))
    PROTOCOL = os.getenv("PROTOCOL", "http")

    # Build the agent card from a copy without instructions or tools: the default card
    # builder copies the whole system instruction into the public card (for the Project
    # Manager that would include the Notion database IDs) and fails on instructions that
    # are built per request. The card keeps the name, description and URL.
    import asyncio
    from google.adk.a2a.utils.agent_card_builder import AgentCardBuilder

    card_agent = root_agent.model_copy(update={"instruction": "", "global_instruction": "", "tools": []})
    agent_card = asyncio.run(AgentCardBuilder(
        agent=card_agent, rpc_url=f"{PROTOCOL}://{PUBLIC_HOST}:{PUBLIC_PORT}/").build())
    a2a_app = to_a2a(root_agent, host=PUBLIC_HOST, port=PUBLIC_PORT, protocol=PROTOCOL,
                     agent_card=agent_card)

    logger.info(f"Starting Designer on {PROTOCOL}://{HOST}:{PORT}")
    logger.info(f"Agent card: {PROTOCOL}://{HOST}:{PORT}/.well-known/agent.json")

    uvicorn.run(a2a_app, host=HOST, port=PORT)
