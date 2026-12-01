import logging
import os

from dotenv import load_dotenv

from google.adk.agents import Agent
from google.adk.agents.remote_a2a_agent import RemoteA2aAgent
from google.adk.plugins.logging_plugin import LoggingPlugin
from google.adk.tools import FunctionTool
from google.adk.tools.agent_tool import AgentTool
from google.adk.apps import App
from google.adk.apps.app import EventsCompactionConfig
from google.adk.apps.llm_event_summarizer import LlmEventSummarizer
from google.adk.models import Gemini
from a2a.utils.constants import AGENT_CARD_WELL_KNOWN_PATH
try:
    from .retry import RETRY_CONFIG
    from .display_image_tool import display_image
    from .get_image_links_tool import get_image_links
except ImportError:
    from retry import RETRY_CONFIG
    from display_image_tool import display_image
    from get_image_links_tool import get_image_links

try:
    from .prompt import SYSTEM_INSTRUCTION_TEMPLATE
    from .campaign_gate import (CRITIC, COPYWRITER, DESIGNER, PM, STRATEGIST, ReaskingAgentTool,
                                AuthenticatedRemoteA2aAgent, RuntimeModelGemini, critic_needs_reask, strategist_final_note, designer_needs_reask, designer_reask_allowed, remember_final_text, ensure_summary_sections, gate_after_tool, gate_before_tool,
                                limit_llm_calls, max_revision_rounds, strategist_needs_reask)
except ImportError:
    from prompt import SYSTEM_INSTRUCTION_TEMPLATE  # direct execution fallback
    from campaign_gate import (CRITIC, COPYWRITER, DESIGNER, PM, STRATEGIST, ReaskingAgentTool,
                               AuthenticatedRemoteA2aAgent, RuntimeModelGemini, critic_needs_reask, strategist_final_note, designer_needs_reask, designer_reask_allowed, remember_final_text, ensure_summary_sections, gate_after_tool, gate_before_tool,
                               limit_llm_calls, max_revision_rounds, strategist_needs_reask)

load_dotenv()

logger = logging.getLogger("ai_creative_studio.creative_director")
logger.setLevel(logging.INFO)


GEMINI_MODEL = os.getenv("GEMINI_MODEL")
if not GEMINI_MODEL:
    raise RuntimeError(
        "GEMINI_MODEL is not set. Copy workshop/starter/.env.example to .env "
        "and set GEMINI_MODEL, or pass it as an env var when deploying."
    )

# (agent name, URL env var, list entry for the prompt, description, default A2A timeout s, re-ask check)
SPECIALISTS = [
    (STRATEGIST, "STRATEGIST_AGENT_URL",
     "- **brand_strategist**: Researches market trends, competitors, and audience insights",
     "Brand strategist for market research and competitive insights", 600, strategist_needs_reask),
    (COPYWRITER, "COPYWRITER_AGENT_URL",
     "- **copywriter**: Writes three Instagram captions from the research, using the instagram-copywriting Skill",
     "Copywriter for Instagram captions, hashtags and CTAs", 600, None),
    # Image generation can take minutes when quota is busy (see project-docs/plan.md).
    (DESIGNER, "DESIGNER_AGENT_URL",
     "- **designer**: Creates one visual concept per caption and generates the images (returns gcs_uri values)",
     "Designer that generates campaign images and returns their gcs_uri values", 1800, None),
    (CRITIC, "CRITIC_AGENT_URL",
     "- **critic**: Reviews the captions and every image; returns the POSTS / VISUALS / OVERALL verdict",
     "Critic that reviews captions and real images and returns a strict verdict", 900, critic_needs_reask),
    (PM, "PM_AGENT_URL",
     "- **project_manager**: Turns an APPROVED campaign into a timeline and tasks (optionally in Notion)",
     "Project manager for timelines, tasks and budget", 600, None),
]


def create_creative_director():
    """
    Create the Creative Director orchestrator.
    Reads specialist URLs from environment variables at runtime.
    """
    available_agents_list = []
    agent_tools = [
        FunctionTool(func=display_image),
        FunctionTool(func=get_image_links),
    ]

    # Each specialist is a remote A2A agent, wrapped as an agent-tool. No specialist
    # logic lives here; the gate callbacks only decide whether a call may happen.
    for name, url_env, listing, description, default_timeout, needs_reask in SPECIALISTS:
        url = os.getenv(url_env)
        if not url:
            continue
        timeout = float(os.getenv(f"A2A_TIMEOUT_{name.upper()}", str(default_timeout)))
        # Auth is decided at request time, not here: Agent Engine runs the object that
        # was built (and pickled) on the deploying machine.
        remote = AuthenticatedRemoteA2aAgent(
            name=name,
            description=description,
            agent_card=f"{url.rstrip('/')}{AGENT_CARD_WELL_KNOWN_PATH}",
            timeout=timeout,
            url_env=url_env,  # URL, timeout and auth are re-read at request time
        )
        if name == STRATEGIST:
            # Still ungrounded after the re-ask -> continue, research marked unverified.
            # Ungrounded about half the time (see evidence/m6/strategist_grounding.md): re-ask twice.
            # An A2A error reply (TOO_MANY_TOOL_CALLS seen once in M6) -> one re-ask; if it fails
            # again the orchestrator stops with "research failed" instead of continuing.
            tool = ReaskingAgentTool(agent=remote, needs_reask=needs_reask, max_reasks=2,
                                     final_note=strategist_final_note, reask_on_error=True)
        elif name == DESIGNER:
            # An empty reply / no gs:// lines -> re-ask once, only if the image budget allows it.
            tool = ReaskingAgentTool(agent=remote, needs_reask=designer_needs_reask,
                                     allow_reask=designer_reask_allowed)
        elif needs_reask:
            # Critic: still unparseable / [REVIEW_ERROR] -> a failure; the gate stops the campaign.
            tool = ReaskingAgentTool(agent=remote, needs_reask=needs_reask)
        else:
            tool = AgentTool(agent=remote)
        agent_tools.append(tool)
        available_agents_list.append(listing)

    available_agents_text = (
        "\n".join(available_agents_list)
        if available_agents_list
        else "No specialist agents configured. Set agent URLs in environment variables."
    )

    # Built per request, so the round cap in the prompt is the same runtime value the
    # gate enforces (the agent object itself is built on the deploying machine).
    def system_instruction(ctx) -> str:
        return SYSTEM_INSTRUCTION_TEMPLATE.format(
            available_agents=available_agents_text,
            max_revision_rounds=max_revision_rounds(),
        )

    from google.genai import types
    generation_config = types.GenerateContentConfig(
        max_output_tokens=20000,
        temperature=0.2,
        http_options=types.HttpOptions(
            retry_options=RETRY_CONFIG,
            timeout=120_000,  # 120 second timeout for model calls
        ),
    )

    agent = Agent(
        name="creative_director",
        model=RuntimeModelGemini(model=GEMINI_MODEL),  # GEMINI_MODEL re-read per request
        description="Creative Director orchestrator that coordinates specialist agents",
        instruction=system_instruction,
        tools=agent_tools,
        generate_content_config=generation_config,
        before_model_callback=limit_llm_calls,
        after_model_callback=remember_final_text,
        after_agent_callback=ensure_summary_sections,
        before_tool_callback=gate_before_tool,
        after_tool_callback=gate_after_tool,
    )

    # Compaction keeps long five-agent runs (with revisions) under the token limit.
    compaction_config = EventsCompactionConfig(
        summarizer=LlmEventSummarizer(llm=RuntimeModelGemini(model=GEMINI_MODEL)),
        compaction_interval=3,
        overlap_size=1,
    )
    app = App(
        name="creative_director",
        root_agent=agent,
        events_compaction_config=compaction_config,
        plugins=[LoggingPlugin()],
    )
    return agent, app


root_agent, root_app = create_creative_director()
