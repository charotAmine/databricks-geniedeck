# From Question to Boardroom: How We Built an AI-Powered Presentation Engine on Databricks

*Turn a single question into a fully narrated executive deck — research, synthesis, design, voice, and delivery, all automated.*

---

## The Problem Nobody Talks About

Every week, thousands of analysts at investment banks, consulting firms, and corporate strategy teams spend hours on the same ritual: query the data warehouse, copy numbers into a spreadsheet, paste them into PowerPoint, write speaker notes, rehearse, and present. A single comparable company analysis deck can eat an entire afternoon. A full sector overview? That's a day gone.

The irony is painful. Organizations pour millions into data platforms — lakehouse architectures, governed catalogs, real-time pipelines — only to have the "last mile" of insight delivery bottlenecked by manual slide-building.

**What if you could type a question and get a boardroom-ready, narrated presentation back?**

That's exactly what we built.

---

## The Solution: Deep Research to Executive Deck

Our application takes a single natural language query — something like *"Create a comparable company analysis with EV/EBITDA, EV/Revenue, margins, and growth rates across sectors"* — and delivers:

1. **A deep research report** synthesized from your enterprise data
2. **A polished PowerPoint deck** with charts, key metrics, and two-column comparisons
3. **AI-generated speaker notes** on every slide
4. **Voice narration** that presents each slide naturally
5. **Autonomous delivery** into a Microsoft Teams meeting, or export as an MP4 video

No copy-paste. No formatting battles. No "can you update slide 7 with the latest numbers." Just ask, and present.

---

## Architecture: The Full Pipeline

Here's how the components connect, from question to boardroom:

```mermaid
flowchart TB
    subgraph USER["User Interface"]
        A["User enters research question<br/><i>React + Framer Motion</i>"]
    end

    subgraph DATABRICKS["Databricks Platform"]
        direction TB
        B["Genie Deep Research API<br/><i>Data Rooms · Unity Catalog</i>"]
        C["Claude on AI Gateway<br/><i>databricks-claude-sonnet-4-5</i>"]
        D["GPT Audio Endpoint<br/><i>Model Serving · PCM16 streaming</i>"]
        
        subgraph DATA["Enterprise Data Lake"]
            E["Unity Catalog Tables"]
            F["SQL Warehouses"]
        end
        
        B -->|"Sub-questions<br/>& SQL queries"| DATA
    end

    subgraph BACKEND["Flask Backend · SSE Streaming"]
        G["Orchestrator<br/><i>app.py</i>"]
        H["LLM Processor<br/><i>Slide JSON synthesis</i>"]
        I["PPT Builder<br/><i>python-pptx · Charts</i>"]
        J["Teams Presenter<br/><i>Playwright bot</i>"]
        K["Video Exporter<br/><i>ffmpeg · MP4</i>"]
    end

    subgraph OUTPUT["Deliverables"]
        L["PowerPoint Deck<br/><i>.pptx with speaker notes</i>"]
        M["Live Teams Presentation<br/><i>Screen share + narration</i>"]
        N["Narrated Video<br/><i>.mp4 export</i>"]
    end

    A -->|"POST /api/generate"| G
    G -->|"1. Create conversation"| B
    B -->|"Research report<br/>(Markdown)"| G
    G -->|"2. Synthesize slides"| H
    H -->|"Chat completions"| C
    C -->|"Structured slide JSON"| H
    H -->|"3. Build deck"| I
    I --> L
    G -->|"4a. Narrate"| D
    D -->|"Audio stream"| J
    J --> M
    G -->|"4b. Export"| K
    K --> N

    style DATABRICKS fill:#FF3621,color:#fff,stroke:#FF3621
    style USER fill:#1B2A4A,color:#fff,stroke:#1B2A4A
    style BACKEND fill:#2D82B7,color:#fff,stroke:#2D82B7
    style OUTPUT fill:#10B981,color:#fff,stroke:#10B981
    style DATA fill:#E8792F,color:#fff,stroke:#E8792F
```

---

## How Databricks Makes This Possible

This project isn't just "calling an LLM." Every major capability leans on the Databricks platform in a way that would be extraordinarily difficult to replicate piecemeal.

### 1. Genie Deep Research: The Brain That Reads Your Lake

The journey starts with [Genie Deep Research](https://docs.databricks.com/en/genie/index.html), Databricks' agentic data analysis engine. When a user asks *"Analyse all precedent M&A transactions with multiples, premiums, and advisors,"* Genie doesn't just run one query. It:

- **Decomposes** the question into sub-questions
- **Plans** a multi-step research strategy
- **Writes and executes SQL** against your Unity Catalog tables
- **Reasons** over intermediate results
- **Synthesizes** everything into a comprehensive Markdown report

This is the critical differentiator. Genie understands your **specific data** — your schemas, your table descriptions, your governance policies. It's not hallucinating numbers from training data; it's querying your actual data warehouse through governed SQL endpoints.

We stream every reasoning step back to the UI in real time, so users can watch Genie think:

> *"Analyzing question..." → "What are the EV/EBITDA multiples by sector?" → "Executing query on `deals.precedent_transactions`" → "Research Complete — 12,847 chars"*

### 2. AI Gateway: One Endpoint, Any Model

The research report then flows to **Claude** (Anthropic's model) hosted through [Databricks AI Gateway](https://docs.databricks.com/en/ai-gateway/index.html). The AI Gateway gives us:

- **Unified API** — OpenAI-compatible `/chat/completions` endpoint for any model
- **Governance** — Token-level audit logging and rate limiting
- **Model routing** — Swap between Claude, GPT-4, Llama, or DBRX without changing a line of code
- **Enterprise auth** — Same Databricks PAT token secures everything

Claude's job is pure synthesis. It receives the raw research report and transforms it into a structured JSON schema defining 8-15 slides with layouts like `key_metrics`, `bar_chart`, `two_column`, and `takeaway` — each with speaker notes written in the voice of a senior banker.

### 3. Model Serving: Voice That Presents

For narration, we use **GPT Audio** deployed on [Databricks Model Serving](https://docs.databricks.com/en/machine-learning/model-serving/index.html). Each slide's content and speaker notes are streamed to the audio model, which returns PCM16 audio chunks in real time.

The result is a natural voice that says things like:

> *"Looking at the key metrics, we see median EV/EBITDA across the technology sector has compressed to 14.2x, down from 18.7x a year ago. This signals a broader de-rating that creates interesting entry points for buyers..."*

Not robotic TTS. Conversational, authoritative narration grounded in the actual data.

### 4. Unity Catalog: The Foundation

None of this works without **governed, discoverable data**. Unity Catalog ensures:

- Genie can find the right tables for each question
- Column descriptions guide SQL generation
- Row-level security respects who's asking
- Lineage tracking shows where every number came from

This is why a generic "ChatGPT + slides" approach falls short. Without a semantic layer over your actual enterprise data, you're just generating plausible-sounding fiction.

---

## Inside the Pipeline: Step by Step

### Step 1: Genie Researches Your Data

```python
client = GenieDeepResearchClient()
conv_id = await client._create_conversation(space_id, query)
msg_id = await client._send_message(space_id, conv_id, query)
# Poll for results, streaming reasoning steps to the UI
result = await client._poll_results(space_id, conv_id, msg_id)
report_text = result.report_summary  # ~10,000 chars of analysis
```

The Deep Research API uses a conversation model. We create a `DEEP_RESEARCH` conversation type, send the user's question with `force_deep_research_planning: True`, and poll until Genie signals completion. Along the way, we extract every sub-question, SQL query, and reasoning thought for the live progress UI.

### Step 2: Claude Designs the Deck

```python
slide_json = synthesize_to_slides(report_text)
# Returns: { "deck_title": "...", "slides": [ { "layout": "bar_chart", ... }, ... ] }
```

A carefully engineered system prompt tells Claude to behave like a *"senior management consultant"* — concise, data-driven, no filler. The schema supports 9 layout types including bar charts, line charts, pie charts, key metrics cards, and two-column comparisons. Claude decides which layouts fit the data best.

### Step 3: PowerPoint Gets Built

The `ppt_builder` module converts the JSON into a real `.pptx` file using `python-pptx`. Every slide follows a cohesive design system (navy + steel blue + warm orange), with proper chart formatting, accent bars, bullet styling, and slide numbers. Speaker notes from Claude's `pitch` field are embedded in each slide's notes pane.

### Step 4: Present or Export

Users get three output options:
- **Download** the `.pptx` and present it themselves
- **AI Presenter**: A Playwright bot joins a Teams meeting, shares a slide viewer tab, and plays the audio narration slide-by-slide
- **Video Export**: `ffmpeg` composites each slide PNG with its WAV narration into a single MP4

---

## Why This Matters

### For Investment Banking

An analyst can generate a comparable company analysis deck during a client call. "Let me pull that up" becomes "Here it is" — with live data, not last quarter's cached report.

### For Corporate Strategy

Board presentations that took days of data-gathering now start with a question. The team focuses on interpretation and strategy instead of slide formatting.

### For Any Data-Driven Organization

The pattern generalizes. Anywhere humans bridge the gap between "data in a warehouse" and "story in a meeting," this pipeline eliminates the manual middle.

---

## The Databricks Advantage, Summarized

| Capability | What It Replaces | Databricks Component |
|---|---|---|
| Agentic data research | Manual SQL + spreadsheet wrangling | **Genie Deep Research** |
| Governed model access | Self-hosted inference or raw API keys | **AI Gateway** |
| Voice narration | Recording yourself or hiring a narrator | **Model Serving (GPT Audio)** |
| Data discovery & security | Hoping the analyst picks the right table | **Unity Catalog** |
| Compute | Maintaining separate infra for each step | **Serverless SQL + Serving** |

The key insight: Databricks isn't just the data platform here — it's the **entire AI stack**. Data storage, governance, model serving, agentic research, and LLM routing all live under one roof, secured by one token. That collapses weeks of integration work into a weekend project.

---

## Try It Yourself

The entire application is a Flask backend with a React frontend. The core pipeline is ~800 lines of Python across four files. If you have a Databricks workspace with Genie and AI Gateway enabled, you can wire this up against your own data in an afternoon.

The future of data storytelling isn't about better templates or fancier animations. It's about **collapsing the distance between question and answer to zero** — and letting AI handle everything in between.

---

*Built with Databricks Genie Deep Research, AI Gateway (Claude), Model Serving (GPT Audio), Unity Catalog, Flask, React, python-pptx, Playwright, and ffmpeg.*
