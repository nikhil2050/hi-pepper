# Company Research Agent — Backend Agentic AI
> **Stack:**\
> Python 3.11+ · LangGraph · LangChain · Gemini (Free) · Langfuse SDK v4 (Free Hobby tier)
> 
> **Problem:**\
> Research any company name → structured report (summary, news, tech signals, risks)
> 
> **Covers:**\
> Session · Trace · Span · Generation · Event · User · Tags · Version · Evaluators · Guardrails

---

## Langfuse Cloud Free Tier
| Plan | Cost | Units/month | Retention | Card needed? |
|---|---|---|---|---|
| **Hobby** | **$0** | **50,000** | 30 days | No |

A "unit" = one trace + its observations (spans, generations, events) + scores.

One full research run ≈ 10–15 units. 50,000 is more than enough.

---

```
python -m venv .venv
source .venv/bin/activate

pip install ... ... ...

# Save dependencies
pip freeze > requirements.txt

# Install from file
pip install -r requirements.txt

# List installed packages
pip list

```

---

## Project Structure

```
company-research-agent/
├── .env                        # API keys
├── requirements.txt
├── config.py                   # centralised config
├── tools.py                    # LangChain tools (search, scrape)
├── guardrails.py               # input + output safety
├── agents/
│   ├── research_agent.py       # Agent 1 — web search + raw facts
│   ├── analysis_agent.py       # Agent 2 — structure facts → JSON
│   └── report_agent.py         # Agent 3 — JSON → Markdown report
├── orchestrator.py             # LangGraph StateGraph wiring all agents
├── evaluators.py               # custom + LLM-as-judge scores
└── main.py                     # entry point — run from terminal
```

---

## `requirements.txt`

```
langfuse>=4.0.0
langchain>=0.3.0
langchain-core>=0.3.0
langchain-google-genai>=2.0.0
langgraph>=0.2.0
tavily-python>=0.5.0
python-dotenv>=1.0.0
```

> ⚠️ Always run `pip show langfuse langchain langgraph langchain-google-genai` to verify installed versions match.

---

## `.env`

```env
# Langfuse Cloud (Hobby — Free, no card needed)
# Get from: cloud.langfuse.com → Settings → API Keys
LANGFUSE_PUBLIC_KEY=pk-lf-your-key
LANGFUSE_SECRET_KEY=sk-lf-your-key
LANGFUSE_HOST=https://cloud.langfuse.com

# Google Gemini (Free tier)
# Get from: aistudio.google.com → Get API Key
GOOGLE_API_KEY=your-gemini-api-key

# Tavily Search (Free — 1,000 searches/month)
# Get from: app.tavily.com → API Keys
TAVILY_API_KEY=your-tavily-key
```

---

## `config.py` — Centralised Configuration

```python
# config.py
# Single place for all constants.
# Change model name or version here and it updates everywhere.

GEMINI_MODEL        = "gemini-2.0-flash"   # free-tier Gemini model; VERIFY at aistudio.google.com
APP_VERSION         = "v1.0"               # Langfuse Version tag — change when you deploy a new version
MAX_SEARCH_RESULTS  = 3                    # Tavily results per query
BLOCKED_WORDS       = {                    # ContentFilter blocked terms
    "hack", "malware", "exploit",
    "jailbreak", "ddos", "ransomware"
}
```

---

## `tools.py` — LangChain Tools

```python
# tools.py
# LangChain @tool functions that agents can call.
# Each tool is a plain Python function decorated with @tool.
# LangGraph/LangChain handles tool routing automatically.

from langchain_core.tools import tool
from tavily import TavilyClient
from config import MAX_SEARCH_RESULTS
import os

tavily = TavilyClient(api_key=os.getenv("TAVILY_API_KEY"))


@tool
def search_company(query: str) -> str:
    """
    Search the web for information about a company.
    Use this for recent news, funding, products, and leadership.
    Returns raw text snippets from search results.
    """
    results = tavily.search(
        query=query,
        max_results=MAX_SEARCH_RESULTS,
        search_depth="basic"          # "basic" is free; "advanced" costs more quota
    )
    # Concatenate all result snippets into one string for the LLM to process
    snippets = [r.get("content", "") for r in results.get("results", [])]
    return "\n\n".join(snippets) if snippets else "No results found."


@tool
def get_company_summary(company_name: str) -> str:
    """
    Get a brief factual summary about a company.
    Use this for overview, founding year, headquarters, and industry.
    """
    results = tavily.search(
        query=f"{company_name} company overview founding year headquarters",
        max_results=2,
        search_depth="basic"
    )
    snippets = [r.get("content", "") for r in results.get("results", [])]
    return "\n\n".join(snippets) if snippets else "No summary found."


# List of all tools — passed to agents that need them
ALL_TOOLS = [search_company, get_company_summary]
```

---

## `guardrails.py` — Input + Output Safety

```python
# guardrails.py
# Guardrails are safety checks that run BEFORE the agent (input)
# and AFTER the agent (output). They are plain Python — no LangChain needed.
#
# Pattern:
#   GuardrailError is raised → pipeline stops → safe error message returned
#   No exception → pipeline continues

import re
from config import BLOCKED_WORDS


class GuardrailError(Exception):
    """Raised when a guardrail blocks the input or output."""
    pass


# ── INPUT GUARDRAILS ────────────────────────────────────────────────────────

def check_content_policy(user_input: str) -> str:
    """
    Guardrail 1: Content Policy (BEFORE agent)
    Blocks inputs containing dangerous or policy-violating words.
    Returns the input unchanged if clean.
    Raises GuardrailError if blocked.
    """
    found = [w for w in BLOCKED_WORDS if w in user_input.lower()]
    if found:
        raise GuardrailError(f"Input blocked — policy violation: {found}")
    return user_input


def check_input_length(user_input: str, max_chars: int = 200) -> str:
    """
    Guardrail 2: Input Length (BEFORE agent)
    Prevents excessively long inputs that waste LLM tokens.
    """
    if len(user_input) > max_chars:
        raise GuardrailError(
            f"Input too long ({len(user_input)} chars). Max allowed: {max_chars}."
        )
    return user_input


def check_non_empty(user_input: str) -> str:
    """
    Guardrail 3: Non-empty check (BEFORE agent)
    """
    if not user_input.strip():
        raise GuardrailError("Input cannot be empty.")
    return user_input


# ── OUTPUT GUARDRAILS ───────────────────────────────────────────────────────

# Regex patterns for PII detection in output
_EMAIL_RE = re.compile(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+")
_PHONE_RE = re.compile(r"(\+91[-\s]?)?\b[6-9]\d{9}\b")


def mask_pii_in_output(text: str) -> str:
    """
    Guardrail 4: PII Masking (AFTER agent)
    Masks email addresses and phone numbers in the agent's output
    before returning to the user. Does NOT raise — always returns.
    """
    text = _EMAIL_RE.sub("[EMAIL_REDACTED]", text)
    text = _PHONE_RE.sub("[PHONE_REDACTED]", text)
    return text


def check_output_not_empty(output: str) -> str:
    """
    Guardrail 5: Output Non-empty (AFTER agent)
    Ensures the agent actually produced a response.
    """
    if not output or not output.strip():
        raise GuardrailError("Agent produced an empty response.")
    return output


# ── CONVENIENCE RUNNERS ─────────────────────────────────────────────────────

def run_input_guardrails(user_input: str) -> str:
    """Run all input guardrails in sequence. Returns cleaned input."""
    user_input = check_non_empty(user_input)
    user_input = check_input_length(user_input)
    user_input = check_content_policy(user_input)
    return user_input


def run_output_guardrails(output: str) -> str:
    """Run all output guardrails in sequence. Returns safe output."""
    output = check_output_not_empty(output)
    output = mask_pii_in_output(output)
    return output
```

---

## `agents/research_agent.py` — Research Agent

```python
# agents/research_agent.py
# Research Agent: takes a company name, calls search tools, returns raw facts.
# This is a LangChain ReAct agent using Gemini + Tavily tools.
# Langfuse traces this via the CallbackHandler — no manual span code needed here.

from langchain_google_genai import ChatGoogleGenerativeAI
from langchain.agents import create_react_agent, AgentExecutor
from langchain_core.prompts import PromptTemplate
from langfuse.langchain import CallbackHandler       # SDK v4 LangChain integration
from tools import ALL_TOOLS
from config import GEMINI_MODEL


# System prompt for the Research Agent
# Note: for ReAct agents, the prompt MUST include {tools}, {tool_names},
# {input}, and {agent_scratchpad} placeholders.
RESEARCH_PROMPT = PromptTemplate.from_template("""
You are a professional company researcher.
Your job is to gather factual information about a company using the available tools.
Search for: recent news, main products/services, leadership, funding, and market position.

Available tools: {tools}
Tool names: {tool_names}

Company to research: {input}

Think step by step. Use tools to gather information.
{agent_scratchpad}
""")


def build_research_agent() -> AgentExecutor:
    """
    Builds and returns a LangChain AgentExecutor for research.
    The AgentExecutor handles the ReAct loop: think → act → observe → repeat.
    Langfuse traces every LLM call and tool use via the CallbackHandler.
    """
    llm = ChatGoogleGenerativeAI(
        model=GEMINI_MODEL,
        temperature=0.3,         # low temperature = more factual
        max_retries=2,
    )

    # create_react_agent wires: LLM + tools + prompt → a runnable agent
    agent = create_react_agent(llm, ALL_TOOLS, RESEARCH_PROMPT)

    # AgentExecutor runs the ReAct loop with safety limits
    return AgentExecutor(
        agent=agent,
        tools=ALL_TOOLS,
        verbose=True,            # prints reasoning steps to console (useful during dev)
        max_iterations=5,        # prevents infinite loops
        handle_parsing_errors=True,  # returns error message instead of crashing
    )


def run_research(company_name: str, langfuse_handler: CallbackHandler) -> str:
    """
    Runs the Research Agent for a given company.
    langfuse_handler is passed in from the orchestrator so all agents
    share the same trace context.
    """
    executor = build_research_agent()
    result = executor.invoke(
        {"input": company_name},
        config={"callbacks": [langfuse_handler]}  # Langfuse auto-traces this
    )
    return result.get("output", "")
```

---

## `agents/analysis_agent.py` — Analysis Agent

```python
# agents/analysis_agent.py
# Analysis Agent: takes raw research text, structures it into a JSON-like dict.
# Uses Gemini with structured output via a simple chain (no tools needed here).
# This is a chain, not a full agent — cleaner for structured extraction tasks.

from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import JsonOutputParser
from langfuse.langchain import CallbackHandler
from config import GEMINI_MODEL


ANALYSIS_PROMPT = ChatPromptTemplate.from_messages([
    ("system", """
You are a business analyst. Extract and structure the following company research into JSON.

Return ONLY valid JSON with these exact keys:
{{
  "company_name": "string",
  "summary": "2-3 sentence overview",
  "products": ["list of main products/services"],
  "recent_news": ["list of 2-3 recent news items"],
  "tech_signals": ["list of technologies or technical signals mentioned"],
  "opportunities": ["list of 2 business opportunities"],
  "risks": ["list of 2 potential risks"]
}}

Do NOT include any text outside the JSON.
"""),
    ("human", "Research data:\n{research_text}")
])


def run_analysis(research_text: str, langfuse_handler: CallbackHandler) -> dict:
    """
    Runs the Analysis Agent.
    Returns a structured dict. Falls back to raw dict if JSON parsing fails.
    """
    llm = ChatGoogleGenerativeAI(
        model=GEMINI_MODEL,
        temperature=0.1,         # near-zero for consistent structured output
        max_retries=2,
    )

    # Chain: prompt | llm | json_parser
    # JsonOutputParser auto-parses the LLM's JSON string into a Python dict
    chain = ANALYSIS_PROMPT | llm | JsonOutputParser()

    try:
        result = chain.invoke(
            {"research_text": research_text},
            config={"callbacks": [langfuse_handler]}
        )
        return result
    except Exception as e:
        # If JSON parsing fails, return a safe fallback dict
        return {
            "company_name": "Unknown",
            "summary": research_text[:300],
            "products": [],
            "recent_news": [],
            "tech_signals": [],
            "opportunities": [],
            "risks": [f"Analysis parsing failed: {str(e)}"]
        }
```

---

## `agents/report_agent.py` — Report Agent

```python
# agents/report_agent.py
# Report Agent: takes structured JSON dict → generates a Markdown report.
# Simple LLM chain — no tools needed.

from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser
from langfuse.langchain import CallbackHandler
from config import GEMINI_MODEL
import json


REPORT_PROMPT = ChatPromptTemplate.from_messages([
    ("system", """
You are a professional business report writer.
Convert the structured company data into a clean, readable Markdown report.

Format:
# Company Research Report: [Company Name]

## Overview
[2-3 sentences]

## Products & Services
- bullet list

## Recent News
- bullet list

## Tech Signals
- bullet list

## Opportunities & Risks
| Opportunities | Risks |
|---|---|
| opp 1 | risk 1 |
| opp 2 | risk 2 |

## Summary
[1 paragraph closing summary]
"""),
    ("human", "Company data:\n{analysis_json}")
])


def run_report(analysis_data: dict, langfuse_handler: CallbackHandler) -> str:
    """
    Generates a Markdown report from structured analysis data.
    """
    llm = ChatGoogleGenerativeAI(
        model=GEMINI_MODEL,
        temperature=0.5,         # moderate creativity for readable prose
        max_retries=2,
    )

    chain = REPORT_PROMPT | llm | StrOutputParser()

    report = chain.invoke(
        {"analysis_json": json.dumps(analysis_data, indent=2)},
        config={"callbacks": [langfuse_handler]}
    )
    return report
```

---

## `evaluators.py` — Custom + LLM-as-Judge Scores

```python
# evaluators.py
# Evaluators run AFTER the pipeline and attach scores to the Langfuse trace.
# Three types demonstrated:
#   1. Numeric   — keyword relevance (your own Python logic)
#   2. Categorical — quality classification
#   3. Boolean   — simulated user feedback
#
# LLM-as-Judge is configured in the Langfuse UI (see UI walkthrough in roadmap).
# Here we show how to run a simple LLM judge via Python for educational purposes.

from langfuse import get_client


def evaluate_relevance(company_name: str, report: str) -> float:
    """
    Numeric evaluator (0.0 – 1.0): keyword overlap between company name and report.
    Simple proxy — in production use embedding similarity instead.
    """
    keywords = set(company_name.lower().split())
    report_lower = report.lower()
    hits = sum(1 for w in keywords if w in report_lower)
    return round(hits / len(keywords), 2) if keywords else 0.0


def evaluate_report_quality(report: str) -> str:
    """
    Categorical evaluator: classifies report quality by length and section count.
    Returns "High", "Medium", or "Low".
    """
    word_count = len(report.split())
    section_count = report.count("##")       # number of markdown sections

    if word_count >= 200 and section_count >= 4:
        return "High"
    elif word_count >= 100:
        return "Medium"
    else:
        return "Low"


def attach_scores(trace_id: str, company_name: str, report: str):
    """
    Attaches all evaluation scores to a Langfuse trace by trace_id.
    Call this AFTER the pipeline completes and you have the trace_id.
    """
    langfuse = get_client()

    # Score 1: Numeric relevance
    relevance = evaluate_relevance(company_name, report)
    langfuse.create_score(
        trace_id=trace_id,
        name="relevance",
        value=relevance,
        data_type="NUMERIC",
        comment=f"Keyword overlap for '{company_name}'"
    )

    # Score 2: Categorical quality
    quality = evaluate_report_quality(report)
    langfuse.create_score(
        trace_id=trace_id,
        name="report_quality",
        value=quality,
        data_type="CATEGORICAL",
    )

    # Score 3: Boolean — simulated user feedback
    # In a real app: capture a thumbs-up/down from your API endpoint
    langfuse.create_score(
        trace_id=trace_id,
        name="user_feedback",
        value=True,
        data_type="BOOLEAN",
        comment="Simulated positive feedback for demo"
    )

    langfuse.flush()
    print(f"Scores attached — relevance={relevance}, quality={quality}")
```

---

## `orchestrator.py` — LangGraph StateGraph

```python
# orchestrator.py
# The orchestrator wires all three agents into a LangGraph StateGraph.
#
# Flow:
#   START → input_guardrails → research → analysis → report → output_guardrails → END
#
# LangGraph StateGraph:
#   - State: shared dict passed between all nodes
#   - Nodes: functions that read state, do work, return updated state
#   - Edges: define the execution order
#
# Langfuse SDK v4 tracing:
#   - Root span wraps the entire graph execution
#   - propagate_attributes sets session_id, user_id, tags, version on ALL child spans
#   - CallbackHandler auto-traces every LangChain agent/chain call inside nodes
#   - Events mark key decision points (guardrail pass, agent complete)
#   - Scores are attached after the graph finishes

from typing import TypedDict, Optional
from langgraph.graph import StateGraph, END
from langfuse import get_client, propagate_attributes
from langfuse.langchain import CallbackHandler

from agents.research_agent  import run_research
from agents.analysis_agent  import run_analysis
from agents.report_agent    import run_report
from guardrails             import run_input_guardrails, run_output_guardrails, GuardrailError
from evaluators             import attach_scores
from config                 import APP_VERSION


# ── 1. STATE DEFINITION ─────────────────────────────────────────────────────
# TypedDict defines the shape of state passed between all nodes.
# Every node receives the full state and returns a partial update dict.

class ResearchState(TypedDict):
    company_name:   str                # original user input
    clean_input:    Optional[str]      # after input guardrails
    research_raw:   Optional[str]      # output of Research Agent
    analysis_data:  Optional[dict]     # output of Analysis Agent (structured JSON)
    final_report:   Optional[str]      # output of Report Agent (Markdown)
    error:          Optional[str]      # set if any guardrail or agent fails
    trace_id:       Optional[str]      # Langfuse trace_id — for attaching scores later


# ── 2. NODE FUNCTIONS ────────────────────────────────────────────────────────
# Each node is a function: (state) → dict of updated state keys.
# Nodes do NOT return the full state — only the keys they changed.
# LangGraph merges the returned dict into the existing state automatically.

def node_input_guardrails(state: ResearchState) -> dict:
    """
    Node 1: Input Guardrails
    Validates and cleans user input before the agents run.
    If blocked, sets state["error"] so downstream nodes can skip.
    """
    langfuse = get_client()

    # Event: marks the guardrail check as a point-in-time marker in the trace
    langfuse.create_event(
        name="input-guardrail-check",
        metadata={"input": state["company_name"]}
    )

    try:
        clean = run_input_guardrails(state["company_name"])
        langfuse.create_event(
            name="input-guardrail-passed",
            metadata={"clean_input": clean}
        )
        return {"clean_input": clean, "error": None}
    except GuardrailError as e:
        langfuse.create_event(
            name="input-guardrail-blocked",
            metadata={"reason": str(e)}
        )
        return {"clean_input": None, "error": str(e)}


def node_research(state: ResearchState, langfuse_handler: CallbackHandler) -> dict:
    """
    Node 2: Research Agent
    Skips if a previous node set an error.
    """
    if state.get("error"):
        return {}   # skip — error already set

    langfuse = get_client()
    langfuse.create_event(name="research-agent-start")

    # run_research passes langfuse_handler so LangChain traces are nested
    # under the same root span that the orchestrator started
    raw = run_research(state["clean_input"], langfuse_handler)

    langfuse.create_event(
        name="research-agent-complete",
        metadata={"output_length": len(raw)}
    )
    return {"research_raw": raw}


def node_analysis(state: ResearchState, langfuse_handler: CallbackHandler) -> dict:
    """
    Node 3: Analysis Agent
    """
    if state.get("error") or not state.get("research_raw"):
        return {}

    langfuse = get_client()
    langfuse.create_event(name="analysis-agent-start")
    data = run_analysis(state["research_raw"], langfuse_handler)
    langfuse.create_event(
        name="analysis-agent-complete",
        metadata={"keys_extracted": list(data.keys())}
    )
    return {"analysis_data": data}


def node_report(state: ResearchState, langfuse_handler: CallbackHandler) -> dict:
    """
    Node 4: Report Agent
    """
    if state.get("error") or not state.get("analysis_data"):
        return {}

    langfuse = get_client()
    langfuse.create_event(name="report-agent-start")
    report = run_report(state["analysis_data"], langfuse_handler)
    langfuse.create_event(
        name="report-agent-complete",
        metadata={"report_length": len(report)}
    )
    return {"final_report": report}


def node_output_guardrails(state: ResearchState) -> dict:
    """
    Node 5: Output Guardrails
    Masks PII and validates the final report before returning to user.
    """
    if state.get("error") or not state.get("final_report"):
        return {}

    langfuse = get_client()
    langfuse.create_event(name="output-guardrail-check")

    try:
        safe_report = run_output_guardrails(state["final_report"])
        langfuse.create_event(name="output-guardrail-passed")
        return {"final_report": safe_report}
    except GuardrailError as e:
        langfuse.create_event(
            name="output-guardrail-blocked",
            metadata={"reason": str(e)}
        )
        return {"error": str(e), "final_report": None}


# ── 3. BUILD THE GRAPH ────────────────────────────────────────────────────────

def build_graph(langfuse_handler: CallbackHandler) -> StateGraph:
    """
    Builds and compiles the LangGraph StateGraph.
    langfuse_handler is passed in so all nodes share the same trace context.

    Graph edges (all sequential here — extend with conditional edges for branching):
    START → input_guardrails → research → analysis → report → output_guardrails → END
    """
    graph = StateGraph(ResearchState)

    # Add nodes
    # For nodes that need langfuse_handler, wrap them in a lambda to inject it
    graph.add_node("input_guardrails",   node_input_guardrails)
    graph.add_node("research",           lambda s: node_research(s, langfuse_handler))
    graph.add_node("analysis",           lambda s: node_analysis(s, langfuse_handler))
    graph.add_node("report",             lambda s: node_report(s, langfuse_handler))
    graph.add_node("output_guardrails",  node_output_guardrails)

    # Add edges (execution order)
    graph.set_entry_point("input_guardrails")
    graph.add_edge("input_guardrails",  "research")
    graph.add_edge("research",          "analysis")
    graph.add_edge("analysis",          "report")
    graph.add_edge("report",            "output_guardrails")
    graph.add_edge("output_guardrails", END)

    return graph.compile()


# ── 4. MAIN ORCHESTRATION FUNCTION ──────────────────────────────────────────

def run_research_pipeline(
    company_name: str,
    user_id:     str = "anonymous",
    session_id:  str = "default-session",
) -> str:
    """
    Runs the full research pipeline for a given company name.
    Returns the final Markdown report or an error message.

    Langfuse instrumentation:
    - Root span: wraps the entire graph execution
    - propagate_attributes: stamps ALL child spans with session_id, user_id, tags, version
    - CallbackHandler: auto-traces every LangChain call inside the graph nodes
    - Events: key milestones captured by node functions above
    - Scores: attached after graph completes using trace_id
    """
    langfuse = get_client()
    langfuse_handler = CallbackHandler()   # one handler per pipeline run

    # Root Span: wraps the entire pipeline
    # as_type="span" because this is orchestration work, not an LLM call directly
    with langfuse.start_as_current_observation(
        as_type="span",
        name="company-research-pipeline",
        input={"company_name": company_name},
    ) as root_span:

        # propagate_attributes: ALL spans created inside this block — by any agent
        # or chain — automatically inherit these trace-level attributes
        with propagate_attributes(
            session_id=session_id,       # Session concept: groups related runs
            user_id=user_id,             # User concept: who triggered this run
            tags=["research", "agent", "demo"],   # Tags: for filtering in UI
            version=APP_VERSION,         # Version: track which app version ran
            trace_name="company-research-pipeline",
        ):
            # Build and run the LangGraph pipeline
            graph = build_graph(langfuse_handler)

            initial_state: ResearchState = {
                "company_name":  company_name,
                "clean_input":   None,
                "research_raw":  None,
                "analysis_data": None,
                "final_report":  None,
                "error":         None,
                "trace_id":      None,
            }

            final_state = graph.invoke(initial_state)

            # Determine output
            if final_state.get("error"):
                output = f"ERROR: {final_state['error']}"
                root_span.update(output={"error": final_state["error"]})
            else:
                output = final_state.get("final_report", "No report generated.")
                root_span.update(output={"report_preview": output[:200]})

            # Capture trace_id for attaching scores
            # In SDK v4, root_span.trace_id gives the Langfuse trace ID
            # VERIFY: check langfuse.com/docs if attribute name differs in your version
            trace_id = getattr(root_span, "trace_id", None)

    # Attach evaluation scores AFTER the span closes
    if trace_id and not final_state.get("error"):
        attach_scores(trace_id, company_name, output)

    langfuse.flush()   # always flush in scripts so buffered events are sent
    return output
```

---

## `main.py` — Entry Point

```python
# main.py
# Run from terminal: python main.py
# Tests the full pipeline end-to-end with two companies.

from dotenv import load_dotenv
load_dotenv()   # loads .env BEFORE any langfuse or langchain imports

from orchestrator import run_research_pipeline


def main():
    test_cases = [
        {
            "company":    "Patsnap",           # normal input — should succeed
            "user_id":    "user-nikhil-001",
            "session_id": "session-demo-001",
        },
        {
            "company":    "exploit malware",   # blocked by content filter guardrail
            "user_id":    "user-nikhil-001",
            "session_id": "session-demo-002",
        },
    ]

    for tc in test_cases:
        print(f"\n{'='*60}")
        print(f"Researching: {tc['company']}")
        print('='*60)

        result = run_research_pipeline(
            company_name=tc["company"],
            user_id=tc["user_id"],
            session_id=tc["session_id"],
        )

        print(result[:600] if len(result) > 600 else result)
        print(f"\n[Done. Check Langfuse UI → Traces for session: {tc['session_id']}]")


if __name__ == "__main__":
    main()
```

---

## Langfuse Concept → Code Mapping

| Concept | Where in code | Line/function |
|---|---|---|
| **Session** | `orchestrator.py` | `propagate_attributes(session_id=session_id)` |
| **Trace** | `orchestrator.py` | `start_as_current_observation(as_type="span", name="company-research-pipeline")` |
| **Span** | Each node + root span | `start_as_current_observation(as_type="span")` |
| **Generation** | Inside each agent chain | Auto-created by `CallbackHandler` for every LLM call |
| **Event** | Every node function | `langfuse.create_event(name=..., metadata=...)` |
| **User** | `orchestrator.py` | `propagate_attributes(user_id=user_id)` |
| **Tags** | `orchestrator.py` | `propagate_attributes(tags=["research", "agent", "demo"])` |
| **Version** | `config.py` + `orchestrator.py` | `APP_VERSION` → `propagate_attributes(version=APP_VERSION)` |
| **Evaluators** | `evaluators.py` | `langfuse.create_score(trace_id=..., name=..., value=...)` |
| **Guardrails** | `guardrails.py` | `run_input_guardrails()` + `run_output_guardrails()` |

---

## Run Order

```bash
# 1. Install dependencies
pip install -r requirements.txt

# 2. Add your API keys to .env

# 3. Verify Langfuse connection
python -c "from dotenv import load_dotenv; load_dotenv(); from langfuse import get_client; print(get_client())"

# 4. Run the pipeline
python main.py

# 5. Open Langfuse UI
# cloud.langfuse.com → Traces → find "company-research-pipeline"
```

---

## What to Show in Interviews

| Demo step | What you say |
|---|---|
| Open Langfuse → Traces | "Every agent run is fully observable — I can see every LLM call, latency, and token cost" |
| Click trace → tree view | "Research → Analysis → Report are separate agents in a LangGraph StateGraph" |
| Show Events | "I instrument key decision points as Events — guardrail pass/fail, agent start/complete" |
| Show Scores tab | "I evaluate every run automatically — relevance score, quality classification, user feedback" |
| Show Sessions tab | "Multiple runs for the same user are grouped into sessions for conversation-level analysis" |
| Show guardrails blocking | "Input content policy + output PII masking — production safety baked in from day one" |

---

## ⚠️ Items to Verify Before Running

| Item | Why | Where to check |
|---|---|---|
| `GEMINI_MODEL = "gemini-2.0-flash"` | Free-tier model names change | aistudio.google.com |
| `root_span.trace_id` attribute | SDK v4 OTEL-based span attribute name | langfuse.com/docs |
| `from langfuse.langchain import CallbackHandler` | v4 import path | langfuse.com/docs/integrations/langchain |
| `langfuse.create_event(...)` | Confirm top-level client method in v4 | langfuse.com/docs |
| `data_type="NUMERIC"/"CATEGORICAL"/"BOOLEAN"` | Enum values in create_score | langfuse.com/docs/scores/custom |
| `JsonOutputParser` from `langchain_core` | May need `langchain` package | `pip show langchain-core` |
