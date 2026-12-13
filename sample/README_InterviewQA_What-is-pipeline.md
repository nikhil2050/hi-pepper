# Interview Guide — Company Research Agent Pipeline

A practical explanation of the `backend/` project for an AI/GenAI or backend engineering interview.
Read the 60-second answer first, then the deeper sections. The goal is to explain the system
confidently, defend the design choices, and name the gaps honestly.

---

## 1. The 60-second answer (memorize this)

> "It's a five-node LangGraph pipeline that turns a company name into a structured research report.
>
> The graph is: input guardrails → research agent → analysis chain → report chain → output guardrails.
>
> State is a typed dict passed between nodes; each node returns only the keys it changed.
>
> The `research node` is a ReAct agent over Gemini with Tavily search tools. \
> `Analysis` is an LCEL chain that extracts JSON. \
> `Report` is an LCEL chain that writes Markdown. \
> `Guardrails` are plain Python before and after the agents.
>
> The whole run is traced with Langfuse: a root span, node events, automatic model/tool spans via
> `CallbackHandler`, then relevance/quality/feedback scores attached after the graph finishes.
>
> It runs as a CLI. The FastAPI/Next.js parts in the README are planned, not implemented."

That is the honest, complete picture. Then let the interviewer pick a thread.

---

## 2. Architecture

```
main.py (CLI)
  └─ run_research_pipeline(company, user_id, session_id)      orchestrator.py:207
       ├─ Langfuse root span "company-research-pipeline"       :228
       ├─ propagate_attributes(user, session, tags, version)   :236
       ├─ build_graph(handler).compile()                       :173
       └─ graph.invoke(initial_state)                          :256
            START
              │
              ▼
        input_guardrails      plain Python: length, empty, blocked words
              │
              ▼
        research              create_agent + Gemini + Tavily tools
              │
              ▼
        analysis              prompt | Gemini | JsonOutputParser
              │
              ▼
        report                prompt | Gemini | StrOutputParser
              │
              ▼
        output_guardrails     non-empty + PII mask
              │
              ▼
             END
              │
              ▼
        attach_scores(trace_id, ...)    heuristic scores
```

Whiteboard order: entry point → graph → five nodes → state → tracing → scores → gaps.

---

## 3. File-by-file, with the "why"

| File | What it does | Why it is separate |
|---|---|---|
| `main.py` | Loads `.env`, calls the pipeline for a company | Entry point; env must load before Langfuse imports |
| `orchestrator.py` | Defines state, nodes, graph, root trace | Orchestration is not agent logic |
| `agents/research_agent.py` | Tool-using ReAct agent | Only this step needs search + a loop |
| `agents/analysis_agent.py` | Text → JSON chain | Deterministic extraction, no tools |
| `agents/report_agent.py` | JSON → Markdown chain | Prose generation, no tools |
| `tools.py` | `@tool` wrappers around Tavily | Tools are infrastructure, not prompts |
| `guardrails.py` | Input/output validation + PII masking | Safety must work even if the model misbehaves |
| `evaluators.py` | Scores attached after the run | Evaluation is post-hoc, not part of generation |
| `config.py` | Model name, app version, limits | One place to change behavior |

---

## 4. The state contract

`orchestrator.py:38`:

```python
class ResearchState(TypedDict):
    company_name:   str
    clean_input:    Optional[str]
    research_raw:   Optional[str]
    analysis_data:  Optional[dict]
    final_report:   Optional[str]
    error:          Optional[str]
    trace_id:       Optional[str]
```

Key interview point:

> "Nodes don't return the whole state. They return a partial dict, and LangGraph merges it.
> That keeps nodes small and makes the state flow explicit."

The `error` field is the manual skip signal. Every downstream node starts with
`if state.get("error"): return {}`. That is simple, but the graph still visits the node;
it just does nothing. A stronger design is conditional edges.

---

## 5. Node-by-node

### Node 1 — input guardrails (`orchestrator.py:56`)

- Checks non-empty and length ≤ 150 chars (`guardrails.py:31`).
- Blocks dangerous words (`guardrails.py:19`).
- On failure, sets `error`; the remaining nodes skip.
- Emits Langfuse events: `input-guardrail-check`, `-passed`, `-blocked`.

Why plain Python? Fast, deterministic, no tokens, no model to jailbreak.

### Node 2 — research (`orchestrator.py:87`)

- Calls `run_research(clean_input, langfuse_handler)`.
- `research_agent.py:38`: `create_agent(model=Gemini, tools=ALL_TOOLS, system_prompt=...)`.
- Tools: `search_company`, `get_company_summary` (Tavily, 3 and 2 results).
- Invoked with `recursion_limit=10` to stop infinite tool loops.
- Returns the last message's `.content` — raw facts, not JSON.

Why an agent? The model must decide *what to search* and *how many times*. That is not
knowable in advance.

### Node 3 — analysis (`orchestrator.py:111`)

- `analysis_agent.py:50`: `ANALYSIS_PROMPT | Gemini | JsonOutputParser()`.
- Temperature `0.1` for consistency.
- Prompt requires exact keys: `company_name`, `summary`, `products`, `recent_news`,
  `tech_signals`, `opportunities`, `risks`.
- On parse failure, returns a safe fallback dict (`analysis_agent.py:58`).

Why a chain, not an agent? No tool choice and no loop. A fixed pipeline is cheaper, faster,
and testable.

### Node 4 — report (`orchestrator.py:129`)

- `report_agent.py:56`: `REPORT_PROMPT | Gemini | StrOutputParser()`.
- Temperature `0.5` for readable prose.
- Produces Markdown with fixed sections.

### Node 5 — output guardrails (`orchestrator.py:148`)

- Rejects empty output.
- Masks emails and Indian phone numbers (`guardrails.py:55`).
- On failure, sets `error` and clears `final_report`.

Important: this is regex-based, not a full DLP system. Say that before they ask.

---

## 6. Observability and evaluation

`run_research_pipeline` does five things:

1. Creates one root span (`orchestrator.py:228`).
2. `propagate_attributes` stamps `user_id`, `session_id`, `tags`, `version` on every child
   span (`:236`).
3. Passes the callback handler into every agent/chain call, so LangChain calls become child
   spans automatically.
4. Nodes add `create_event` markers for guardrail pass/fail and agent start/complete.
5. After the graph, reads `root_span.trace_id` and calls `attach_scores` (`:273`), then
   `flush()` (`:275`).

Scores (`evaluators.py`):

- `relevance` — numeric keyword overlap.
- `report_quality` — categorical by length/section count.
- `user_feedback` — boolean, simulated thumbs-up.

Be explicit:

> "These are heuristic offline scores, not an LLM-as-judge. In production I would add a judge
> evaluator and a golden dataset."

---

## 7. Design decisions to defend

**Why not one prompt do everything?**

- Search needs tools and a loop.
- Analysis needs strict JSON.
- Report needs prose.

Separate steps are cheaper, testable, traceable, and retryable independently. A single
mega-prompt hides which step failed.

**Why LangGraph instead of plain Python?**

- Explicit state contract.
- Each step is a node, so it appears in the trace.
- Easy to add routing, retries, checkpointing, and human approval later.
- The compiled graph is a Runnable with `invoke`, `stream`, and `batch`.

**Why Langfuse?**

- Not just logs: trace trees, latency, token cost, sessions/users, and scores.
- `CallbackHandler` means zero manual instrumentation inside the agents.

**Why guardrails in plain Python?**

- Deterministic, fast, free.
- Input checks run before any token is spent.
- Output PII masking runs even if the model ignores instructions.

**Why `create_agent` for research but chains for analysis/report?**

- Research requires tool selection and iteration.
- Analysis and report are single deterministic transformations.
- Chains avoid unnecessary agent overhead and are easier to evaluate.

---

## 8. Limitations to mention proactively

Interviewers respect this more than perfection.

| Gap | What to say |
|---|---|
| Not deployed | "It's a CLI. FastAPI/Next.js are planned, not built." |
| Linear graph | "No conditional edges; nodes manually skip on `error`. I would route instead." |
| No retries/timeouts | "A Tavily/Gemini failure propagates. I would add `RetryPolicy` and timeouts." |
| No checkpointing | "No multi-turn memory; I would add `InMemorySaver`/Postgres + `thread_id`." |
| Heuristic scores | "Not an LLM judge; no datasets or experiments yet." |
| PII regex | "Only email + Indian phone; production needs Presidio or a DLP service." |
| Content filter | "Substring match; `hackathon` would be blocked. Use word boundaries." |
| Prompt hardcoded | "I would move prompts to Langfuse prompt management." |
| `get` fallback bug | "`final_state.get('final_report', default)` never uses the default because the key exists with `None`; `or` is the fix." |
| Duplicate imports | "Harmless, but I would clean them up." |
| Analysis swallows errors | "It returns a fallback dict; I would also emit an error event/log." |

---

## 9. Likely follow-up questions

**"Why three agents?"**

Because the tasks have different shapes: tool loop, structured extraction, prose. They also
need different temperatures and parsers.

**"How does the model call Tavily?"**

`@tool` exposes a JSON schema plus docstring. The model returns a `tool_call`; the runtime
executes the Python function and sends a `ToolMessage` back. The model never runs code directly.

**"How do you know which step failed?"**

Open the Langfuse trace: each node has events, each model/tool call has a span. You can see
latency, input/output, and errors per step.

**"How would you make it production-ready?"**

Conditional error routing, retry policies, timeouts, checkpointing for sessions, prompt
versioning, dataset + LLM-judge evals, PII via a real DLP service, and a FastAPI layer with auth
and streaming.

**"How would you reduce cost?"**

Keep research on the cheapest capable model, cap `recursion_limit`, cap Tavily results, keep
analysis at temperature 0, batch independent analyses, cache repeated company lookups, and
measure cost per node in Langfuse.

**"How do you test it?"**

Unit-test guardrails/parsers, test the graph with fake models, run a small dataset with
deterministic evaluators, and use an LLM judge for subjective quality.

**"Why not use `AgentExecutor`?"**

It is legacy on LangChain 1.x. `create_agent` is the canonical API and returns a compiled
LangGraph, which integrates cleanly with the orchestrator graph.

**"What is the difference between LangChain, LangGraph, and Langfuse?"**

- LangChain: model/prompt/tool/parser building blocks.
- LangGraph: stateful orchestration runtime for multi-step/cyclic workflows.
- Langfuse: observability and evaluation for the running system.

---

## 10. Demo script (2 minutes)

1. `cd backend && python main.py`
2. Say: "Five nodes, three model-backed steps, two guardrails."
3. Open Langfuse → trace `company-research-pipeline`.
4. Point at the tree: root span → node events → research agent → Tavily tool spans →
   analysis generation → report generation.
5. Open **Scores**: relevance, report_quality, user_feedback.
6. Show a blocked input by running with `"exploit malware"` (commented test case in `main.py`).
7. Close with the gaps and next steps from Section 8 — that is what makes it credible.

If you can say the 60-second version, draw the diagram, and name two limitations with fixes,
you will sound like you built it rather than copied it.

---

## 11. Quick glossary

| Term | Plain meaning |
|---|---|
| LLM / chat model | A service that predicts text from messages. |
| Token | A chunk of text (~4 characters); billing/rate-limit unit. |
| Prompt | Instructions + data sent to the model. |
| Temperature | Randomness knob: 0 predictable, 1 creative. |
| Chain | Fixed steps: prompt → model → parser. |
| Agent | A model that chooses tools in a loop until it stops. |
| Tool | A normal function the model may request. |
| ReAct loop | Reason → call tool → observe → repeat → answer. |
| LCEL | LangChain Expression Language; the `|` composition. |
| State | Shared dict passed between graph nodes. |
| Node | A function `(state) -> partial update`. |
| Edge | "What runs next" in a graph. |
| Checkpoint | Saved state keyed by `thread_id`. |
| Trace | One end-to-end request containing nested spans. |
| Span | A timed step inside a trace. |
| Generation | A span specialized for one LLM call. |
| Event | A point-in-time marker with no duration. |
| Score | An evaluation attached to a trace. |
| Guardrail | Safety check before (input) or after (output) the model. |
| RAG | Retrieve relevant text, put it in the prompt, generate. |
