# AI Creative Studio

> Turn a single prompt into a complete Instagram campaign with a team of collaborating AI agents, built on Google's ADK, the A2A protocol, MCP, Cloud Run, and Vertex AI Agent Engine.

[![License: Apache 2.0](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)
[![Upstream codelab: live](https://img.shields.io/badge/upstream%20codelab-live-success.svg)](https://ani-in.github.io/Multi-Agent-Creative-Studio/)
[![Python 3.11 or 3.12](https://img.shields.io/badge/Python-3.11%20%7C%203.12-3776AB?logo=python&logoColor=white)](https://github.com/ujjwalbb30/Multi-Agent-Creative-Studio)
[![Built with Google ADK](https://img.shields.io/badge/built%20with-Google%20ADK-4285F4?logo=google&logoColor=white)](https://google.github.io/adk-docs/)
[![Protocols: A2A + MCP](https://img.shields.io/badge/protocols-A2A%20%2B%20MCP-5f6368.svg)](https://github.com/a2aproject)

> Build status / test coverage badges are intentionally omitted: this repository ships a pre-built static codelab and a teaching scaffold, so it has no CI pipeline; the offline test suites in `workshop/starter/scripts/test_m*_offline.py` run locally (see [Intentionally not included](#intentionally-not-included)).

AI Creative Studio is a hands-on codelab and starter kit for building a **distributed, multimodal, multi-agent system**. You type one campaign idea, and six specialized agents collaborate over the network to return audience research, three caption variations, real generated images, a quality review, and a full project timeline. It is written for engineers who want to learn the modern Google agent stack by building a working system, not by reading slides.

The original workshop codelab is published by the upstream project at **https://ani-in.github.io/Multi-Agent-Creative-Studio/** (the "Upstream codelab" badge links there as an acknowledgment). This repository, [ujjwalbb30/Multi-Agent-Creative-Studio](https://github.com/ujjwalbb30/Multi-Agent-Creative-Studio), is a fork that extends it.

**Project story and reading guide:** [project-docs/README.md](project-docs/README.md): milestones, incidents, decisions, rubric map and evidence.

**Architecture at a glance:** see the [architecture diagram](#architecture): the orchestrator on Agent Engine, five specialists on IAM-only Cloud Run over authenticated A2A, the Critic's verdict gate with a 2-round revision cap, and Vertex AI, Cloud Storage and Notion (MCP).

## Table of Contents

- [The Problem](#the-problem)
- [The Solution](#the-solution)
- [Who It Is For and Use Cases](#who-it-is-for-and-use-cases)
- [Key Features](#key-features)
- [Demo and Screenshots](#demo-and-screenshots)
- [Architecture](#architecture)
- [Tech Stack](#tech-stack)
- [Prerequisites](#prerequisites)
- [Installation](#installation)
- [Configuration](#configuration)
- [Running the App](#running-the-app)
- [Using the App Step by Step](#using-the-app-step-by-step)
- [Code Walkthrough](#code-walkthrough)
- [Sample Data and Things to Try](#sample-data-and-things-to-try)
- [Customization](#customization)
- [Cost Notes](#cost-notes)
- [Known Limitations](#known-limitations)
- [Future Work](#future-work)
- [Troubleshooting](#troubleshooting)
- [Project Structure](#project-structure)
- [Security Notes](#security-notes)
- [Contributing](#contributing)
- [License](#license)
- [Acknowledgments](#acknowledgments)

## The Problem

Producing a single social media campaign is a slow, multi-disciplinary relay. A marketer briefs a strategist, who researches the audience and competitors. The strategist hands off to a copywriter, who drafts captions. The copywriter waits on a designer for visuals. A reviewer checks both, sends revisions back, and waits again. Finally someone builds a timeline and loads tasks into a project tracker. Each handoff is a queue, each reviewer is a bottleneck, and a "small" campaign can take days of calendar time across four or five people.

The pain is concrete:

- **Sequential handoffs.** Research, copy, design, review, and planning happen one after another, with idle waiting between each step.
- **Revision loops are manual.** When a reviewer rejects copy or a visual, someone has to route the feedback back to the right person and track the rework.
- **Context is lost between roles.** The designer rarely reads the full audience research; the copywriter rarely sees the visual constraints.
- **It does not scale.** Running ten campaign variations means ten times the people-hours.

The deeper engineering problem this repository teaches: **how do you build a system of independent AI services that coordinate like a real team**, communicate over standard protocols, generate real media (not just text), enforce a quality gate with a revision loop, and deploy to managed cloud infrastructure?

## The Solution

AI Creative Studio models the creative team as software. Each role becomes an autonomous agent with its own tools and system instruction. A **Creative Director** orchestrator runs them as a pipeline, carries context forward automatically, enforces the Critic's quality gate, and loops revisions back to the right specialist without a human in the middle.

| Pain point (before) | Capability (after) |
|---|---|
| Days of sequential handoffs across people | One prompt drives the whole pipeline in a single run |
| Manual feedback routing on rejections | The orchestrator parses the Critic's verdict and re-runs the Copywriter or Designer automatically |
| Context dropped between roles | Each agent receives the upstream output as structured context |
| Text-only drafts, images done separately | The Designer calls a Gemini image model and stores real images in Cloud Storage |
| Hard to run many variations | Agents are independent network services that scale on Cloud Run |
| Plans live in someone's head | The Project Manager emits a timeline and can sync tasks to Notion via MCP |

**Before:** a Slack thread, five calendars, and a shared doc.
**After:** `one prompt -> research -> copy -> visuals -> review (with a revision loop) -> timeline`, produced by collaborating agents and returned as one campaign.

## Who It Is For and Use Cases

This is a learning project first. It is for engineers and technical builders who want to understand multi-agent systems on Google Cloud by building one. Three realistic scenarios:

1. **The ADK learner.**
   *Persona:* a backend or ML engineer new to agent frameworks.
   *Situation:* they have used a single LLM call but never wired several agents together, given them tools, or deployed them.
   *Outcome:* by completing the codelab they build six agents, connect them over A2A, add a Skill and an MCP toolset, and deploy to Cloud Run and Agent Engine, ending with a working campaign generator.

2. **The platform engineer evaluating A2A and MCP.**
   *Persona:* a senior engineer deciding whether agent-to-agent and Model Context Protocol fit their stack.
   *Situation:* they need a concrete, end-to-end reference rather than a toy snippet.
   *Outcome:* they study how independent agents expose A2A endpoints, how the orchestrator wraps remote agents as tools, and how MCP connects an agent to Notion without custom glue code.

3. **The workshop facilitator.**
   *Persona:* a developer advocate or instructor running a hands-on session.
   *Situation:* they want a 2 to 3 hour lab with a complete, scaffolded starter and a published guide.
   *Outcome:* they run the live codelab, hand participants `workshop/starter/` with guided TODOs, and end with each attendee deploying a real distributed system.

## Key Features

**What you build (user-facing capabilities):**

- **One-prompt campaigns.** A single brief produces research, three caption variations, real images, a quality review, and a timeline.
- **Real image generation.** The Designer calls a Gemini native image model and stores results in Google Cloud Storage, returning a `gcs_uri` for each visual.
- **Automatic quality gate.** The Critic scores copy and visuals and returns a structured `APPROVED` or `NEEDS_REVISION` verdict that drives a revision loop.
- **Optional project tracking.** The Project Manager can sync the campaign's project and tasks into a Notion database; without Notion it still returns a full text timeline.

**What you learn (technical features):**

- **ADK agents** with tools, system instructions, and callbacks.
- **ADK Skills**: packaging reusable knowledge (`instagram-copywriting`) into modular files a Copywriter loads on demand.
- **Multimodal bridging**: connecting a text agent to an image model through a `FunctionTool`.
- **A2A protocol**: agents running as independent HTTPS services and calling each other as remote agents.
- **MCP toolsets**: wiring an agent to an external service (Notion) without bespoke integration code.
- **`after_tool_callback`**: intercepting tool responses to inject error-recovery hints.
- **Cloud deployment**: five specialists on Cloud Run and the orchestrator on Vertex AI Agent Engine.

### Intentionally not included

This repository is deliberately a teaching scaffold, not a turnkey product. By design it does **not** ship:

- A CI pipeline (hence no build or coverage badges). Offline test suites and deploy dry-runs run locally; see Installation.
- A web frontend of its own. You interact through ADK's dev UI, the deployed Agent Engine, or `run_campaign.py`.
- A persistence layer beyond Cloud Storage for images and optional Notion for tasks.

## Demo and Screenshots

**Demo video:** [a full campaign on the deployed system, including a live revision loop](https://drive.google.com/file/d/1HreuwRRlhBezpLT6igLphpJiRVh9YPft/view?usp=sharing).
The call timeline of that run (seconds from the start; `->` is a call, `<-` its result) shows the
Critic's first review, the Copywriter and Designer revisions, the second review and then the Project Manager:

![Demo run call timeline](project-docs/demo_timestamps.jpg)

The workshop's original demo recordings follow. A full campaign generated end-to-end in the ADK dev UI:

![Full campaign running in the ADK web UI](workshop/diagrams/adkweb-fullcampain.gif)

The same flow against the deployed system on Google Cloud:

![Full campaign on Google Cloud](workshop/diagrams/GCP-fullcomapin.gif)

Inspecting a deployed agent's A2A agent card with the A2A Inspector:

![Brand Strategist agent card in the A2A Inspector](workshop/diagrams/brandstrategist-agentcard.jpg)

Example input and output:

```text
Input  (one brief):
  "Launch campaign for EcoFlow, a smart water bottle that tracks hydration
   and syncs to a phone app. Target health-conscious millennials."

Output (one run):
  - Audience + competitor research and 3 to 5 trend topics
  - 3 Instagram caption variations (different tones, hashtags, CTAs)
  - 1 generated image per concept, stored in Cloud Storage
  - A Critic score per post and visual (APPROVED / NEEDS_REVISION)
  - A campaign timeline and task list (optionally synced to Notion)
```

## Architecture

Six agents collaborate. Five specialists run as independent A2A services on Cloud Run; the Creative Director orchestrator runs on Vertex AI Agent Engine and calls each specialist as a remote tool.

**High-level architecture (hosting, authenticated A2A, the Critic's verdict gate and external services):**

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

The same architecture rendered with [Archify](https://github.com/tt-a1i/archify) from a generic
description (no project identifiers). The gate conditions sit on the links: revisions at most 2 rounds,
the Project Manager only if APPROVED, otherwise NOT APPROVED back to the user. Interactive version:
[`project-docs/architecture/creative-studio-architecture.html`](project-docs/architecture/creative-studio-architecture.html).

![Architecture rendered with Archify](project-docs/architecture/creative-studio-architecture.png)

**One campaign over A2A (request, response, and the revision loop with its cap):**

```mermaid
sequenceDiagram
    actor User
    participant CD as Creative Director (Agent Engine)
    participant BS as Brand Strategist
    participant CW as Copywriter
    participant DS as Designer
    participant CR as Critic
    participant PM as Project Manager

    User->>CD: Campaign brief
    Note over CD,PM: Every call below is A2A with a Google ID token to an IAM-only Cloud Run service
    CD->>BS: Research audience, competitors and trends
    BS-->>CD: Research
    CD->>CW: Write 3 captions (brief appended verbatim)
    CW-->>CD: Captions
    CD->>DS: Create one image per caption
    DS-->>CD: One gs:// URI per concept
    CD->>CR: Review the exact captions and the current images
    CR-->>CD: Verdict for POSTS and VISUALS
    loop At most 2 revision rounds, while the verdict is NEEDS_REVISION
        opt POSTS need revision
            CD->>CW: Revise with the Critic's feedback
            CW-->>CD: Revised captions
        end
        opt VISUALS need revision
            CD->>DS: Revise with the Critic's feedback
            DS-->>CD: New gs:// URIs
        end
        CD->>CR: Review the revised work
        CR-->>CD: Verdict
    end
    alt APPROVED for the current captions and images
        CD->>PM: Build the timeline (Notion via MCP)
        PM-->>CD: Timeline
        CD-->>User: Complete campaign
    else Still NEEDS_REVISION after 2 rounds
        CD-->>User: NOT APPROVED with the last verdict, Project Manager not called
    end
```

The infrastructure diagram below is the **original workshop reference** from the upstream codelab. It
predates this project's changes: it shows unauthenticated A2A links and no verdict gate or round cap.
The two Mermaid diagrams above describe the current design.

![Original workshop architecture](workshop/diagrams/ai-creative-studio-architecture.svg)

There is no separate `docs/architecture.md`; the diagrams above and the [Code Walkthrough](#code-walkthrough) are the architecture reference.

## Tech Stack

| Layer | Tool | Why it is there |
|---|---|---|
| Agent framework | Google ADK (`google-adk[a2a]==1.31.1`) | Defines agents, tools, callbacks, Skills, and the A2A server bootstrap |
| Agent-to-agent protocol | A2A (shipped via the `google-adk[a2a]` extra) | Lets each specialist run as an independent HTTPS service the orchestrator calls remotely |
| LLM and image model | Gemini on Vertex AI via `google-genai` (`>=1.51.0`) | Text generation for every agent; native image generation for the Designer |
| External tool protocol | MCP (Notion MCP server, Node package `@notionhq/notion-mcp-server@1.9.1`) | Connects the Project Manager to Notion without custom integration code |
| Specialist runtime | Cloud Run | Hosts the five specialist agents as autoscaling containers on port 8080 |
| Orchestrator runtime | Vertex AI Agent Engine | Hosts the Creative Director as a managed reasoning engine |
| Object storage | Google Cloud Storage | Stores generated campaign images; returns a `gcs_uri` per image |
| Secrets | Google Cloud Secret Manager | Stores the Notion token and database IDs at deploy time |
| Container build | Artifact Registry plus Cloud Build (via `gcloud run deploy --source`) | Builds and stores the specialist images |
| Local tooling | `uv`, `python-dotenv` | Dependency management and `.env` loading |
| Observability | OpenTelemetry (ADK and Agent Engine telemetry env flags) | Optional tracing and message-content capture |
| Codelab site | `claat` static HTML in `docs/`, served by GitHub Pages | The published, step-by-step guide |

## Prerequisites

- **Python 3.11 or later.** Every `pyproject.toml` declares `requires-python = ">=3.11"`. The agent Dockerfiles build on `python:3.12-slim`, so 3.11 and 3.12 are the tested targets.
- **[`uv`](https://docs.astral.sh/uv/)** for dependency management (`uv sync`, `uv run`).
- **Google Cloud CLI (`gcloud`)**, authenticated, with a project that has **billing enabled**.
- **A Google Cloud project** with these APIs enabled: Vertex AI, Cloud Run, Cloud Storage, Secret Manager, and Artifact Registry. New to Google Cloud? The [Free Trial](https://cloud.google.com/free) grants $300 in credits (a card is required to verify the trial; you are not charged during it).
- **IAM:** Owner on the project. The deploy script creates one service account per service and grants IAM roles (including `roles/run.invoker` on each specialist), which Editor alone cannot do.
- **Node.js and npm** if you want the Notion MCP integration (the Project Manager's Dockerfile installs `@notionhq/notion-mcp-server`) or the A2A Inspector.
- **(Optional) A Notion account and integration token** to see the MCP project-tracking integration.

## Installation

The application code lives in `workshop/starter/`. Clone the repo and work from there.

### Local (virtual environment via `uv`)

```bash
git clone https://github.com/ujjwalbb30/Multi-Agent-Creative-Studio.git
cd Multi-Agent-Creative-Studio/workshop/starter

# Install dependencies into a managed virtual environment
uv sync

# Create your local configuration from the template
cp .env.example .env
# Edit .env and fill in your project values (see Configuration below)

# Authenticate gcloud for Application Default Credentials
gcloud auth application-default login

# Check the setup offline (no cloud calls): unit tests and deploy dry-runs
uv run python scripts/test_m6_offline.py
uv run python deploy/deploy_all_specialists.py --dry-run
uv run python deploy/deploy_orchestrator.py --action deploy --dry-run

# Run the agents in ADK's dev UI
uv run adk web agents --allow_origins='*'
```

### Docker (per agent)

Each specialist ships a Dockerfile (the orchestrator does not; it deploys to Agent Engine). The pattern is identical across specialists: `python:3.12-slim`, `uv sync`, a non-root user, and the agent's A2A server on port 8080.

```bash
cd Multi-Agent-Creative-Studio/workshop/starter/agents/brand_strategist

docker build -t brand-strategist .
docker run --rm -p 8080:8080 \
  -e GOOGLE_CLOUD_PROJECT="your-project-id" \
  -e GOOGLE_GENAI_USE_VERTEXAI=1 \
  brand-strategist
# The A2A agent card is then served on http://localhost:8080
```

For the full managed deployment (Cloud Run plus Agent Engine), see [Running the App](#running-the-app).

## Configuration

Configuration is driven by `workshop/starter/.env` (copied from `.env.example`). The deploy scripts load it via `deploy/env_utils.py` (`load_env_file`) and require at minimum a project and a region (`validate_required_vars`).

The **Sensitive** column uses three values: **Secret** (never commit or print), **Identifier** (not secret, but kept out of public output and evidence; masked by `scripts/mask_output.py`) and **No**.

| Variable | Configures | Default in `.env.example` | Sensitive |
|---|---|---|---|
| `GOOGLE_CLOUD_PROJECT` | GCP project ID | `your-project-id` | Identifier |
| `GOOGLE_CLOUD_PROJECT_NUMBER` | Project number (used for the compute service-account email) | `your-project-number` | Identifier |
| `GOOGLE_CLOUD_LOCATION` | Vertex AI model endpoint; `global` unlocks preview models. Not the Cloud Run region | `global` | No |
| `CLOUD_RUN_REGION` | Cloud Run and Agent Engine region; must be a real region (not `global`) | `us-central1` | No |
| `GCS_IMAGES_BUCKET` | Bucket for generated images | `your-project-id-campaign-images` | Identifier |
| `SIGNING_SERVICE_ACCOUNT` | Optional service-account email to sign image URLs when running locally with user ADC | empty | Identifier |
| `GOOGLE_GENAI_USE_VERTEXAI` | Route `google-genai` through Vertex AI | `1` | No |
| `GEMINI_MODEL` | Text model for all agents | `gemini-3-flash-preview` | No |
| `GEMINI_IMAGE_MODEL` | Native image model (Designer) | `gemini-3.1-flash-image` | No |
| `GOOGLE_CLOUD_AGENT_ENGINE_ENABLE_TELEMETRY` | Agent Engine OpenTelemetry | `true` | No |
| `OTEL_PYTHON_LOGGING_AUTO_INSTRUMENTATION_ENABLED` | OTel log auto-instrumentation | `true` | No |
| `OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT` | Capture GenAI message content in traces | `true` | No |
| `ADK_CAPTURE_MESSAGE_CONTENT_IN_SPANS` | Capture message content in ADK spans | `true` | No |
| `COPYWRITER_AGENT_URL` | Copywriter Cloud Run URL | empty (auto-populated) | Identifier |
| `CRITIC_AGENT_URL` | Critic Cloud Run URL | empty (auto-populated) | Identifier |
| `DESIGNER_AGENT_URL` | Designer Cloud Run URL | empty (auto-populated) | Identifier |
| `PM_AGENT_URL` | Project Manager Cloud Run URL | empty (auto-populated) | Identifier |
| `STRATEGIST_AGENT_URL` | Brand Strategist Cloud Run URL | empty (auto-populated) | Identifier |
| `AGENT_ENGINE_ID` | Deployed Agent Engine ID (needed by `run_campaign.py`) | empty (auto-populated) | Identifier |
| `AGENT_ENGINE_RESOURCE_NAME` | Full Agent Engine resource name | empty (auto-populated) | Identifier |
| `NOTION_TOKEN` | Notion API token (optional) | empty | **Secret** |
| `NOTION_PROJECT_DATABASE_ID` | Notion projects database ID (optional) | empty | Identifier (stored as a secret) |
| `NOTION_TASKS_DATABASE_ID` | Notion tasks database ID (optional) | empty | Identifier (stored as a secret) |

At deploy time the three `NOTION_*` values are written to **Secret Manager** as `notion-token`, `notion-project-db-id`, and `notion-tasks-db-id`, and injected into the Project Manager via `--set-secrets`; only the Project Manager's service account can read them.

Orchestrator settings that are not in `.env.example` (set on the engine by `deploy_orchestrator.py`, optional overrides):

| Variable | Configures | Default | Sensitive |
|---|---|---|---|
| `A2A_AUTH` | `google_id_token` sends a Google ID token with each A2A call; `none` for local specialists | `google_id_token` on the engine, `none` locally | No |
| `MAX_REVISION_ROUNDS` | Revision rounds the gate allows before NOT APPROVED | `2` | No |
| `MAX_ORCHESTRATOR_LLM_CALLS` | Cap on the orchestrator's own model calls per request | `60` | No |

### Knobs (where to change behavior)

| Knob | Where to change it |
|---|---|
| Text model for all agents | `GEMINI_MODEL` in `.env` (required: there is no code fallback; agents fail at start without it) |
| Image model | `GEMINI_IMAGE_MODEL` in `.env` (required: the Designer's tool returns an error without it) |
| Retry attempts and backoff | `agents/<specialist>/retry.py` (`attempts=3`); `agents/creative_director/retry.py` (`attempts=5`) |
| Orchestrator generation limits | the inline `GenerateContentConfig` in `agents/creative_director/agent.py` (`max_output_tokens`, `temperature`, `timeout`) and `MAX_ORCHESTRATOR_LLM_CALLS` |
| Revision-loop behavior | `MAX_REVISION_ROUNDS`; the rules are enforced in `agents/creative_director/campaign_gate.py` and described to the model in `agents/creative_director/prompt.py` |
| Cloud Run resources (memory, CPU, timeout, scaling) | the `deploy_single_agent` flags in `deploy/deploy_all_specialists.py` |
| Caption count and tone | the Copywriter Skill at `agents/copywriter/skills/instagram-copywriting/SKILL.md` |

## Running the App

There are two ways to run it.

**A. Locally in the ADK dev UI** (fastest for iterating on one agent):

```bash
cd Multi-Agent-Creative-Studio/workshop/starter
uv run adk web agents --allow_origins='*'
```

This serves the ADK web UI; pick an agent and chat with it. Specialists also start their own A2A server when run directly: `uv run python agents/brand_strategist/agent.py` exposes that agent's A2A card on port 8080.

**B. Fully deployed on Google Cloud** (the real distributed system):

```bash
cd Multi-Agent-Creative-Studio/workshop/starter

# 1) Deploy the 5 specialists to Cloud Run (sequential, to respect Cloud Build quota).
#    Writes the *_AGENT_URL values back into .env.
uv run python deploy/deploy_all_specialists.py

# 2) Deploy the Creative Director orchestrator to Vertex AI Agent Engine.
#    Writes AGENT_ENGINE_ID and AGENT_ENGINE_RESOURCE_NAME back into .env.
uv run python deploy/deploy_orchestrator.py --action deploy
#    Or do both in one shot:
uv run python deploy/deploy_orchestrator.py --action deploy --auto-deploy-specialists

# 3) Run an end-to-end campaign against the deployed orchestrator.
uv run run_campaign.py
```

To tear everything down (Cloud Run services, Agent Engine, Artifact Registry repo, GCS buckets, and Notion secrets):

```bash
bash deploy/teardown_gcp.sh   # interactive; asks for confirmation
```

## Using the App Step by Step

This repository is the starter for a guided codelab. The recommended path:

1. **Open the codelab (upstream).** Read the steps at https://ani-in.github.io/Multi-Agent-Creative-Studio/. It walks through each agent in order; this fork adds authentication, a code gate and the verification described in [project-docs/README.md](project-docs/README.md).
2. **Configure your environment.** `cp .env.example .env`, fill in `GOOGLE_CLOUD_PROJECT`, `GOOGLE_CLOUD_PROJECT_NUMBER`, `CLOUD_RUN_REGION`, and `GCS_IMAGES_BUCKET`, then `gcloud auth application-default login`.
3. **Build the agents.** Each `agents/<name>/agent.py` has numbered `# TODO` comments. Fill them in as the codelab directs: write the Brand Strategist instruction and add `google_search`; load the `instagram-copywriting` Skill into the Copywriter; implement the Designer's image-generation tool body; implement the Critic's image review; write the Project Manager instruction and optional Notion MCP toolset; and wire the Creative Director's remote A2A agents.
4. **Run a specialist locally** to check it: `uv run adk web agents --allow_origins='*'`.
5. **Deploy.** Run the two deploy scripts (see [Running the App](#running-the-app)).
6. **Generate a campaign.** `uv run run_campaign.py`, or `uv run python deploy/deploy_orchestrator.py --action test`.
7. **(Optional) Inspect A2A.** Run `bash workshop/setup_inspector.sh` to set up the A2A Inspector and view each deployed agent's card.

## Code Walkthrough

All paths below are relative to `workshop/starter/`. References name files and functions rather than line numbers, so they stay valid as the code changes.

**Specialist agents (`agents/<name>/agent.py`).** Each specialist is an ADK `Agent` exported as `root_agent`, using the `GEMINI_MODEL` env value (required, no code fallback), and starts its own A2A server in its `__main__` block with a minimal agent card (no instructions or IDs published).

- **Brand Strategist** (`brand_strategist/agent.py`): research only, with the `google_search` tool and the current year in queries (`build_instruction`); `flag_missing_grounding` appends a visible warning when an answer has no search grounding.
- **Copywriter** (`copywriter/agent.py`): writes three caption variations by loading the `instagram-copywriting` Skill through a `SkillToolset`; no caption rules are hardcoded.
- **Designer** (`designer/agent.py`, `designer/image_gen_tool.py`): `generate_image` calls the image model named in `GEMINI_IMAGE_MODEL` directly (not as an agent), injects the 1:1 or 4:5 format and composition rules into the prompt (`build_image_prompt`), uploads to Cloud Storage and returns a `gcs_uri`. The Designer's final reply is built in code from the recorded results.
- **Critic** (`critic/agent.py`, `critic/image_review_tool.py`): returns the strict `POSTS / VISUALS / OVERALL` verdict; calls `review_image` for every image (structured JSON from Gemini; a broken brief visual rule caps the score at 6); `enforce_verdict` recomputes the fields that follow from the reviews.
- **Project Manager** (`project_manager/agent.py`): built by `create_project_manager_agent()`, which always produces a text timeline and adds the Notion MCP toolset when configured. `handle_notion_error` and `handle_notion_exception` turn Notion errors into masked recovery hints; `make_notion_arg_repair` fixes known argument mistakes and allows page creation only in the two configured databases.

**Orchestrator (`agents/creative_director/`).** `create_creative_director()` in `agent.py` builds `root_agent` and `root_app`. Each specialist is a `RemoteA2aAgent` (URL from its `*_AGENT_URL` env var, authenticated with a Google ID token) wrapped as an agent tool; no specialist logic is copied in. `campaign_gate.py` runs around every tool call: call order, the verdict gate before the Project Manager, the revision cap, the image budget, re-asks, and the context it appends (the original brief, the exact captions, the current images). `verdict_contract.py` parses the Critic's verdict and fails closed. `prompt.py` describes the workflow to the model. Helper tools: `display_image_tool.py` and `get_image_links_tool.py` (short-lived signed URLs).

**Configuration and deploy (`deploy/`).** `env_utils.py` loads and validates `.env` (`load_env_file`, `validate_required_vars`) and writes service URLs back. `deploy_all_specialists.py` creates the service accounts (`ensure_service_accounts`), deploys each Cloud Run service (`deploy_single_agent`, IAM-only) and grants the orchestrator `roles/run.invoker` (`grant_invoker`). `deploy_orchestrator.py` wraps the app in `AdkApp` and creates or updates the Agent Engine (`deploy_orchestrator`; `--action update`, `--dry-run`). `teardown_gcp.sh` removes everything.

**Running a campaign (`run_campaign.py`).** Reads `AGENT_ENGINE_ID`, gets the deployed engine, creates a session, sends the built-in `campaign_brief` and streams the response.

**Verification (`scripts/`).** `verify_m2.py` to `verify_m6.py` run the live checks per milestone; `test_m3_designer_offline.py` to `test_m6_offline.py` run offline (no cloud calls); `demo_revision_loop.py` is a scripted, offline demo of the gate.

## Sample Data and Things to Try

`run_campaign.py` ships a built-in brief (an EcoFlow smart-water-bottle Instagram campaign, the `campaign_brief` string). Edit that string, or chat with the orchestrator in ADK web, to try your own.

| Try this brief | What it exercises |
|---|---|
| "Instagram campaign for a smart water bottle for health-conscious millennials" | The built-in default: full pipeline end-to-end |
| "Launch a sustainable sneaker brand for Gen Z, eco and street-style angle" | Audience research plus a distinct visual concept |
| "Promote a B2B SaaS analytics tool to startup founders" | Tone shift; tests the Copywriter's tonal registers |
| "Holiday gift-guide campaign for an artisan coffee roaster" | Multiple concepts; exercises the Critic revision loop |
| "Re-launch a fitness app with a 30-day challenge" | Urgency and CTA formulas from the Copywriter Skill |

Reference material the Copywriter draws on lives in `agents/copywriter/skills/instagram-copywriting/` (`SKILL.md`, `references/caption-formulas.md`, `references/platform-guide.md`, `assets/brand-voice-examples.md`).

## Customization

| You want to | Change |
|---|---|
| Use a different text or image model | `GEMINI_MODEL` / `GEMINI_IMAGE_MODEL` in `.env` (both required) |
| Change how many caption variations are produced or their tone | `agents/copywriter/skills/instagram-copywriting/SKILL.md` |
| Tune the revision loop (limits, when to re-run whom) | `MAX_REVISION_ROUNDS`, and the rules in `agents/creative_director/campaign_gate.py` |
| Adjust the Critic's scoring rubric or output format | the instruction in `agents/critic/agent.py` (the output format is parsed by `agents/creative_director/verdict_contract.py`, so change both together) |
| Change image aspect ratio handling | `build_image_prompt` in `agents/designer/image_gen_tool.py` |
| Change retry attempts / backoff | `agents/<specialist>/retry.py` and `agents/creative_director/retry.py` |
| Resize Cloud Run instances (memory, CPU, scaling) | `deploy_single_agent` in `deploy/deploy_all_specialists.py` |
| Add or remove a specialist | register a new `agent.py` plus Dockerfile, add it to the `AGENTS` list in `deploy/deploy_all_specialists.py`, and wire its `*_AGENT_URL` into the orchestrator |

## Cost Notes

Measured usage only; no prices are given here, check current Google Cloud pricing for your region.

- **Images per campaign:** 3 when the first review approves (one per caption); each revision round
  that reaches the Designer adds up to 3 more. The gate caps a campaign at 9 images (1 + 2 rounds).
  Measured: 3 images in each first-pass approval, 7 in a run with two Designer revisions, 6 in the
  demo run with one revision ([M6 runs index](project-docs/evidence/m6/runs_index.md)).
- **Text-model calls per campaign:** 35 calls to the text model and 6 to the image model in the
  measured demo run with one revision round (all agents together, from Vertex AI's model invocation
  metric; [Cloud Logging report](project-docs/evidence/m6/deployed_borderline_visual_count_attempt11.cloud_logs.json)).
  The orchestrator also caps its own model calls per request (`MAX_ORCHESTRATOR_LLM_CALLS`, default 60).
- **Budgets used while building** (recorded in each milestone's evidence): M2 19 agent runs; M3 5 of 10
  images; M4 11 Critic runs and 6 of 10 images in total; M5 6 of 8 Project Manager runs; M6 8 of 8
  counted campaigns, 11 of 11 attempts and 32 of 36 images.
- **Always-on cost:** the orchestrator on Vertex AI Agent Engine is billed while it is deployed, even
  when idle. The Cloud Run specialists are deployed with `--min-instances=0` and scale to zero when
  idle. Generated images stay in Cloud Storage until deleted. Run the teardown (see
  [Running the App](#running-the-app)) when you are done.

## Known Limitations

**Brand Strategist grounding is unreliable.** In M6 measurements the Strategist's answer was not
grounded in Google Search results in roughly 60% of calls (5 of 8 ungrounded in a Cloud Run vs.
local comparison; about the same on Cloud Run and locally, so it is not a deployment problem).
When it is ungrounded it made no search at all and says "No reliable ... data". The Strategist
detects this itself and appends a warning ("No Google Search results were used").
See `project-docs/evidence/m6/strategist_grounding.md`.

**The Strategist's model call can end with `TOO_MANY_TOOL_CALLS`.** Seen once in M6: Google Search
grounding made too many tool calls in one turn and the model returned no answer. Over A2A the
orchestrator then receives ADK's default error text, "An error occurred during processing". A replay
of the same request succeeded, so it is intermittent.

**What the orchestrator does about both** (`agents/creative_director/campaign_gate.py`):

| Strategist reply | Orchestrator behaviour |
|---|---|
| Ungrounded (warning present) | Re-asked with an explicit instruction to search first; up to 2 re-asks |
| Still ungrounded after the re-asks | Campaign continues; research marked "research unverified" in the summary |
| Error reply (A2A default error text, empty, or "Research failed (...)") | Re-asked once; this uses one of the 2 re-asks, so at most 3 Strategist calls |
| Error again after that re-ask | Campaign stops with "research failed"; the gate blocks the Copywriter |

**The Critic is a model judging against rules, not a rule checker.** Known misses in M6:
- It estimates caption character counts (in one check it said ~670/~600/~550 for captions of
  642/623/680 characters), so a caption only slightly over a length limit may pass.
- It approved banned-tone wording before it was given concrete examples ("Secure a spot in our
  founding cohort today") and still approved milder wording after ("Spaces are open").
- It gave VISUALS 10/10 to a set where one image was lit from the right although the brief required
  daylight from the left, and wrote that all images met that rule.
- It approved POSTS 10/10 with a malformed hashtag, `#intentional living` (the space splits it into
  `#intentional` plus the word "living"). Object count, colours and
  background were judged correctly in the same run.
What helps: the gate sends the Critic the brief and the exact captions verbatim, brief visual rules
go word for word into the image review and cap a broken image at 6, and `scripts/verify_m6.py` runs
an informational code checker for the format rules it can measure (length, date, hashtags, phrases).

**Strategist reliability, in short:** about 60% of Strategist answers are ungrounded and
`TOO_MANY_TOOL_CALLS` happens intermittently; see the table above for how the orchestrator re-asks,
continues with "research unverified", or stops with "research failed".

**Image links** written to Notion are signed URLs that expire after one hour. The orchestrator's gate
fills `get_image_links` with the Designer's recorded `gs://` paths (in M6 the model once dropped the
`campaign-images/` folder from a path, which produced a link to no object).

## Future Work

- **Targeted image revisions.** When the Critic flags one image, the Designer still regenerates all
  three (seen in M6: one flagged image, six images generated). Pass the flagged concept names to the
  Designer and regenerate only those, keeping the approved images.
- **Rule checks in code where rules are measurable.** Caption length, required dates, hashtag counts,
  banned phrases and malformed hashtags can be checked in code and fed to the Critic as facts; the
  informational checker in `scripts/verify_m6.py` is a starting point.
- **Strategist grounding.** Reduce the ungrounded rate (about 60%) and `TOO_MANY_TOOL_CALLS`, e.g. by
  fewer, broader searches per call or a dedicated search tool.

## Troubleshooting

| Symptom | Likely cause and fix |
|---|---|
| `google.auth ... could not automatically determine credentials` | Application Default Credentials are not set. Run `gcloud auth application-default login` and confirm `gcloud config get-value project`. |
| `ValueError: Missing required environment variables` from `env_utils.py` | `PROJECT_ID` or `REGION` is unresolved. Set `GOOGLE_CLOUD_PROJECT` and `CLOUD_RUN_REGION` in `.env` (`validate_required_vars`). |
| Specialist deploy stalls or errors on Cloud Build polling | Cloud Build polling is limited to 60 requests/minute; the script deploys agents **sequentially** by design. If you still hit it, wait a minute and re-run `deploy_all_specialists.py`. |
| Image generation fails or returns no bytes | Check that `GEMINI_IMAGE_MODEL` is available in your `GOOGLE_CLOUD_LOCATION` (use `global` for preview models). Note the image model does not support function calling, so it is called from the tool, not as an agent (see the comment in `designer/image_gen_tool.py`). The designer retries on quota errors via `retry.py`. |
| `403` or unreachable when the orchestrator calls a specialist | The specialists are IAM-only (`--no-allow-unauthenticated`). Check that the orchestrator's service account (`cs-creative-director`) holds `roles/run.invoker` on each service (the deploy script grants it), that the engine has `A2A_AUTH=google_id_token` (set by `deploy_orchestrator.py`), that the `*_AGENT_URL` values are populated, and that the agent-card host config (`PUBLIC_HOST`, `PUBLIC_PORT=443`, `PROTOCOL=https`) was set by the deploy script. To call a deployed specialist yourself, send `gcloud auth print-identity-token` as a bearer token from an account that holds `roles/run.invoker`. |
| Notion calls fail with 400/404 | `handle_notion_error` in `project_manager/agent.py` injects hints: set the database parent with `database_id` (not `page_id`), do not set people/person properties, and confirm `NOTION_TOKEN` plus both database IDs are in Secret Manager and the integration is shared with those databases. The text timeline is still produced regardless. |
| Signed image URLs fail when running locally | Set `SIGNING_SERVICE_ACCOUNT` to a service-account email and grant your account `roles/iam.serviceAccountTokenCreator`. Without a signer, `get_image_links` returns unsigned links, which do not open because the bucket is not public. On Agent Engine the orchestrator's own service account signs them. |
| `run_campaign.py` cannot find the engine | `AGENT_ENGINE_ID` is empty. Deploy the orchestrator first (`deploy_orchestrator.py --action deploy`), which writes it back to `.env`. |

## Project Structure

```
.
├── docs/                       The published codelab (claat HTML), the GitHub Pages source
│   ├── index.html              The codelab content (plus copy-button and dark-mode enhancements)
│   ├── codelab.json            Codelab metadata
│   ├── .nojekyll               Serve files as-is on GitHub Pages
│   └── img/                    Codelab images (referenced with relative paths)
├── CLAUDE.md                   Working rules for the AI coding assistant used on this project (milestone workflow, secret handling, design constraints)
├── LICENSE                     Apache License 2.0
├── README.md                   This file: setup, run, verify and teardown
├── project-docs/               Project story and evidence: reading guide (README.md), rubric, milestones, plan, per-milestone evidence, architecture diagrams
└── workshop/
    ├── README.md               Workshop facilitator notes
    ├── setup_inspector.sh       Sets up the A2A Inspector for debugging agent cards
    ├── diagrams/               Screenshots, GIFs, and the architecture diagram
    └── starter/                Application code (began as the workshop's guided TODOs; now implemented)
        ├── .env.example         Configuration template
        ├── pyproject.toml       Root dependencies (Python >=3.11)
        ├── run_campaign.py      Runs an end-to-end campaign against the deployed orchestrator
        ├── scripts/             Verification (verify_m*.py), offline tests, masking and secret scan
        ├── agents/
        │   ├── brand_strategist/    Audience and competitor research (google_search)
        │   ├── copywriter/          Captions; includes the instagram-copywriting ADK Skill
        │   ├── designer/            Visual concepts plus Gemini image generation to GCS
        │   ├── critic/              Structured APPROVED / NEEDS_REVISION review
        │   ├── project_manager/     Timeline and tasks; optional Notion via MCP
        │   └── creative_director/   Orchestrator (Agent Engine); no Dockerfile
        └── deploy/
            ├── deploy_all_specialists.py   Deploy the 5 specialists to Cloud Run
            ├── deploy_orchestrator.py      Deploy the orchestrator to Agent Engine
            ├── env_utils.py                Load and validate .env, rewrite agent URLs
            └── teardown_gcp.sh             Delete all provisioned cloud resources
```

## Security Notes

- **Secrets** (the Notion token and database IDs) are stored in Google Cloud **Secret Manager** at deploy time, never committed. `.env` is for local development and is git-ignored; only `.env.example` (with placeholders) is tracked.
- **Application Default Credentials** drive local access; do not commit service-account keys. Use `gcloud auth application-default login`.
- **Authenticated A2A, IAM-only services.** The five specialists are deployed with `--no-allow-unauthenticated`, each with its own service account (`cs-<service>`). Only the orchestrator's service account (`cs-creative-director`) holds `roles/run.invoker` on them, and the orchestrator sends a Google ID token with every A2A call. Cloud Build uses a dedicated service account (`cs-builder`). Each service account has only the roles it needs (Vertex AI user and log writer; object creator on the images bucket for the Designer; Secret Manager access to the Notion secrets for the Project Manager only).
- **Upstream history.** The original workshop deployed the specialists with `--allow-unauthenticated` (public endpoints) for simplicity; the [original architecture image](#architecture) still shows that design. This fork no longer does.
- **Output masking and secret scan.** Commands that may print identifiers are piped through `scripts/mask_output.py`, and `scripts/check_secrets.py` runs as a git pre-push hook against tokens, configured IDs, signed-URL parameters, Agent Engine IDs and local home paths.
- **Signed URLs** for images are short-lived (one hour) and minted on demand by `agents/creative_director/get_image_links_tool.py`; the paths are filled from the Designer's recorded output.

A dedicated `SECURITY.md` describes how to report a vulnerability: see [SECURITY.md](SECURITY.md).

## Contributing

This is a fork of an educational codelab; contributions that improve clarity, fix bugs in the starter, or extend the workshop are welcome. Please read [CONTRIBUTING.md](CONTRIBUTING.md) and the [Code of Conduct](CODE_OF_CONDUCT.md) before opening a pull request, and keep changes focused and well described.

## License

Licensed under the Apache License 2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE). The original codelab copyright is retained and modifications are noted alongside it, as required by the license.

## Acknowledgments

- **Original codelab** by Saoussen Chaabnia and Mete Atamel, adapted by Animesh in the upstream repository [ANI-IN/Multi-Agent-Creative-Studio](https://github.com/ANI-IN/Multi-Agent-Creative-Studio). This fork builds on it.
- **[Google ADK](https://google.github.io/adk-docs/)** for the agent framework, Skills, and A2A server support.
- **[A2A protocol](https://github.com/a2aproject)** and the **[A2A Inspector](https://github.com/a2aproject/a2a-inspector)** for agent-to-agent communication and debugging.
- **[Model Context Protocol](https://modelcontextprotocol.io/)** and the **[Notion MCP server](https://github.com/makenotion/notion-mcp-server)** for the project-tracking integration.
- **Gemini models on Vertex AI** for text and native image generation.
- **Google Cloud** (Cloud Run, Vertex AI Agent Engine, Cloud Storage, Secret Manager) for the runtime.
- **[`claat`](https://github.com/googlecodelabs/tools)** for generating the static codelab in `docs/`.
