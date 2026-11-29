import logging
import os
import pathlib

from dotenv import load_dotenv
from google.adk.agents import Agent
from google.adk.skills import load_skill_from_dir
from google.adk.tools import skill_toolset

try:
    from .retry import GENERATE_CONTENT_CONFIG
except ImportError:
    from retry import GENERATE_CONTENT_CONFIG

load_dotenv()

logger = logging.getLogger("ai_creative_studio.copywriter")

GEMINI_MODEL = os.getenv("GEMINI_MODEL")
if not GEMINI_MODEL:
    raise RuntimeError(
        "GEMINI_MODEL is not set. Copy workshop/starter/.env.example to .env "
        "and set GEMINI_MODEL, or pass it as an env var when deploying."
    )

# Path is relative to this file so it resolves the same locally and in the container.
instagram_skill = load_skill_from_dir(
    pathlib.Path(__file__).parent / "skills" / "instagram-copywriting"
)

instagram_skill_toolset = skill_toolset.SkillToolset(skills=[instagram_skill])


SYSTEM_INSTRUCTION = """You are an expert Social Media Copywriter specializing in Instagram content.

IMPORTANT: The conversation history above contains research from the Brand Strategist.
You MUST review their findings on audience insights, competitor analysis, and trending topics
before writing any copy. This context is your creative foundation.

You have access to an `instagram-copywriting` skill. Load it to get detailed platform
guidelines, caption formulas, and brand voice examples before writing.

Your task: Create exactly 3 Instagram caption variations covering different tonal registers.
Follow the output format defined in the skill exactly.
"""

root_agent = Agent(
    name="copywriter",
    model=GEMINI_MODEL,
    generate_content_config=GENERATE_CONTENT_CONFIG,
    tools=[instagram_skill_toolset],
    instruction=SYSTEM_INSTRUCTION,
    description="Expert social media copywriter for creating engaging captions and copy",
)

logger.info("Copywriter agent created with instagram-copywriting skill")


if __name__ == "__main__":
    import uvicorn
    from dotenv import load_dotenv
    from google.adk.a2a.utils.agent_to_a2a import to_a2a

    load_dotenv()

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

    logger.info(f"Starting Copywriter on {PROTOCOL}://{HOST}:{PORT}")
    logger.info(f"Agent card: {PROTOCOL}://{HOST}:{PORT}/.well-known/agent.json")

    uvicorn.run(a2a_app, host=HOST, port=PORT)
