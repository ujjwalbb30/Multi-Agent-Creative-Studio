# AI Creative Studio: Workshop

## Build a Multi-Agent Creative Studio with Google's Agent Stack: ADK, A2A, MCP on Cloud Run & Agent Runtime

This directory contains all the materials for the hands-on workshop codelab.

### Directory Structure

```
workshop/
├── diagrams/               # Screenshots and GIFs used in the codelab
├── setup_inspector.sh      # A2A Inspector setup helper
└── starter/                # Starter code given to participants
    ├── agents/             # Agent stubs with TODO comments
    └── deploy/             # Deployment scripts
```

> The published codelab lives in the `docs/` directory at the **repository root** (a sibling of `workshop/`, not inside it).

### What Participants Build

A distributed multimodal multi-agent system for Instagram campaign generation:

| Agent | Platform | Role |
|---|---|---|
| Brand Strategist | Cloud Run | Market research with Google Search |
| Copywriter | Cloud Run | Instagram captions using ADK Skills |
| Designer | Cloud Run | Visual concepts + real image generation via Gemini |
| Critic | Cloud Run | Quality review and structured feedback |
| Project Manager | Cloud Run | Timeline, tasks, and Notion sync via MCP |
| Creative Director | Gemini Enterprise Agent Platform Runtime | Orchestrator that routes tasks via A2A |

### Architecture

The Creative Director runs on Agent Engine and calls the five specialists on Cloud Run over **A2A**,
each request carrying a Google ID token (the services are IAM-only, one service account each). A code
gate around every call enforces the order, sends only an approved campaign to the Project Manager, and
stops after 2 revision rounds. The Project Manager syncs tasks to Notion through **MCP**.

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

### How a campaign flows over A2A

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

### Workshop Details

| | |
|---|---|
| **Duration** | ~2.5 hours |
| **Level** | Intermediate |
| **Environment** | GCP Cloud Shell |
| **Topics** | Google ADK, ADK Skills, A2A Protocol, MCP, Multimodal, Cloud Run, Gemini Enterprise Agent Platform Runtime |

### Prerequisites for Participants

- Google Cloud project with billing enabled
- Owner or Editor IAM role
- (Optional) Notion account for MCP integration

### Starter Code

The `starter/` directory contains the code participants start from:

- Agent files have numbered `# TODO` comments guiding participants through each implementation step
- Deploy scripts are fully functional; participants only implement agent logic
- Pre-written infrastructure includes retry config, error handling callbacks, and MCP toolset setup

### Published Codelab

The codelab is published via GitHub Pages at [ani-in.github.io/Multi-Agent-Creative-Studio](https://ani-in.github.io/Multi-Agent-Creative-Studio/).

The `docs/` directory (at the repository root) is the GitHub Pages source. Commit changes there to publish updates.
