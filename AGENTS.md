# Agent Instructions — hi-pepper

> **Single source of truth.** This file applies to any coding agent (Codex, Claude Code,
> Gemini CLI, Cursor, Copilot, Windsurf, Cline, Aider, OpenCode, …). Tool-specific files
> (`CLAUDE.md`, `GEMINI.md`, `.cursor/rules/`, `.github/copilot-instructions.md`,
> `.windsurfrules`, `.clinerules`, `.aider.conf.yml`) only point here. Edit this file,
> not the pointers.

This repository's reference implementation is `sample/` (a Company Research Agent).
When writing new agentic code, **mirror the structure, layering, and conventions of `sample/`**
and use the same stack where possible:

> Python 3.11+ · LangChain · LangGraph · Langfuse SDK v4 · Gemini (free tier) · Tavily

The project roadmap (`docs/Chatbot Backbone_ Architecture, Build Spec and Tracker.md`) says:
build the core by hand first, then compare with the framework. When you reach the framework
step, use the `sample/` style below rather than inventing a new one.

---

## 1. Repository layout

Follow this layout for any new agent pipeline:

```
<feature>/
├── .env                  # secrets (never commit); .env.example with fakes
├── requirements.txt
├── config.py             # centralized constants; no literals scattered in code
├── tools.py              # LangChain @tool functions + ALL_TOOLS list
├── guardrails.py         # plain-Python input/output safety
├── agents/
│   ├── <name>_agent.py   # one file per agent/chain, each exposes run_<name>()
├── orchestrator.py       # LangGraph StateGraph wiring + Langfuse tracing
├── evaluators.py         # scores attached after the run
└── main.py               # CLI entry point
```

Rules:
- **One file per agent.** Keep orchestration out of agent files and agent logic out of the orchestrator.
- **Tools are infrastructure, not prompts.** Put every `@tool` in `tools.py` and export `ALL_TOOLS`.
- **Guardrails are plain Python.** They must work even if the model misbehaves.
- **Config is centralized.** Model name, app version, limits, and blocked words live in `config.py`.
- **No hard-coded provider/model names outside config.** Respect the provider gate from the roadmap.

---

## 2. File conventions (match `sample/` exactly)

### Header + section comments
Every module starts with a short block comment stating **what it is and why it exists**:

```python
# orchestrator.py
# The orchestrator wires all three agents into a LangGraph StateGraph.
#
# Flow:
#   START → input_guardrails → research → analysis → report → output_guardrails → END
```

Use the `# ── SECTION ────` divider style for major sections, and inline `#` comments to
explain **why** a line exists, not what it does. Keep docstrings on every public function.

### Naming
- `run_<agent>(..., langfuse_handler)` for agent entry points.
- `node_<step>(state, ...) -> dict` for graph nodes.
- `build_graph(handler)`, `run_<pipeline>_pipeline(...)` for orchestration.
- `check_*` / `run_*_guardrails` for guardrails, `evaluate_*` / `attach_scores` for evals.
- `ALL_TOOLS` for the exported tool list.

### Entry point
`main.py` must load `.env` **before** importing Langfuse or LangChain:

```python
from dotenv import load_dotenv
load_dotenv()   # loads .env BEFORE any langfuse or langchain imports

from orchestrator import run_research_pipeline
```

### Comments for a learner (required)

The maintainer knows **basic Python, LangChain, LangGraph, and Langfuse**, and is new to
most other concepts. Write code so a beginner can read it top to bottom:

- Add a plain-language `#` comment for every concept outside that base knowledge —
  for example: decorators, `TypedDict`/type hints, generics, async/await, generators,
  regular expressions, closures/lambdas, `with` context managers, Pydantic, HTTP/SSE,
  Docker, SQL, embeddings/vector search/RAG.
- Explain **what the concept is** and **why it is used here**, in one or two short lines.
  Prefer a brief analogy over jargon where it helps.
- Put the comment directly above the line it explains; keep it short so the code stays readable.
- Do **not** over-comment trivial Python (`x = 1`, imports you already know). Comment the
  unfamiliar part, not every line.
- Docstrings should state inputs, outputs, and side effects for every public function.
- Keep comments accurate: never simplify in a way that becomes wrong.

Use a consistent prefix so learners can spot them, e.g. `# Beginner: ...`.
The files in `sample/` are annotated this way — treat them as the worked example.

---

## 3. LangChain style

- Use **LCEL** composition — `prompt | llm | parser` — for deterministic steps.
- Use `ChatPromptTemplate.from_messages([...])` for chat prompts; put strict output
  contracts in the system message and request JSON-only output where structured data is needed.
- Use `JsonOutputParser` for structured extraction and `StrOutputParser` for prose.
  Wrap parsing in `try/except` and return a safe fallback dict/value.
- Choose temperature by task: `0.1` for extraction, `0.3` for factual research,
  `0.5` for readable prose.
- Always set `max_retries` on the model.
- Prefer **`create_agent(model=..., tools=ALL_TOOLS, system_prompt=...)`** (LangChain 1.x /
  canonical API) over legacy `create_react_agent` + `AgentExecutor`.
  Invoke with `{"messages": [("user", ...)]}` and read `result["messages"][-1].content`.
  Set `recursion_limit` to prevent infinite tool loops.
- Tools: decorate plain functions with `@tool`, give a docstring the model can act on,
  and return a string.
- Pass the Langfuse handler through run config, never as a global:
  `config={"callbacks": [langfuse_handler]}`.

When to use **agent** vs **chain**:
- Agent (`create_agent`): the model must choose tools and loop (search, RAG, SQL, actions).
- Chain (LCEL): a single deterministic transformation (extract JSON, write Markdown).

---

## 4. LangGraph style

Define an explicit, typed state contract with `TypedDict`:

```python
class ResearchState(TypedDict):
    company_name:  str
    clean_input:   Optional[str]
    research_raw:  Optional[str]
    analysis_data: Optional[dict]
    final_report:  Optional[str]
    error:         Optional[str]
    trace_id:      Optional[str]
```

Rules:
- Each node receives the full state and returns **only the keys it changed**
  (`dict` partial update); LangGraph merges it.
- Use an `error` field + `if state.get("error"): return {}` for skip semantics.
  Prefer conditional edges for real branching when the graph grows.
- Wire nodes in `build_graph(handler)`; inject the handler with a lambda only where needed.
- `graph.set_entry_point(...)`, `graph.add_edge(...)`, `graph.add_edge(..., END)`,
  then `graph.compile()` and `graph.invoke(initial_state)`.
- Read fallbacks with `or`, not `dict.get` defaults (a present-but-`None` key wins).

---

## 5. Langfuse SDK v4 style

Use the SDK v4 API shown in `sample/`:

```python
from langfuse import get_client, propagate_attributes
from langfuse.langchain import CallbackHandler
```

Pipeline pattern:
1. `langfuse = get_client()` and one `CallbackHandler()` per run.
2. Wrap the whole pipeline in a **root span**:
   `with langfuse.start_as_current_observation(as_type="span", name=..., input=...) as root_span:`
3. Inside, `with propagate_attributes(session_id=..., user_id=..., tags=[...], version=APP_VERSION, trace_name=...):`
   so every child span inherits trace-level attributes.
4. Pass the handler into every agent/chain — `CallbackHandler` auto-creates generations
   for each LLM call and spans for tools. Do not hand-instrument inside agents.
5. Emit `langfuse.create_event(name=..., metadata={...})` at decision points
   (guardrail check/pass/block, agent start/complete).
6. After the span closes, read the trace id (`getattr(root_span, "trace_id", None)`)
   and call `attach_scores(...)`.
7. Always `langfuse.flush()` in scripts so buffered events are sent.

Concept → code mapping to preserve:
Session · Trace · Span · Generation · Event · User · Tags · Version · Score · Guardrail.

---

## 6. Guardrails style

- `GuardrailError(Exception)` is raised to block; no exception means continue.
- Input guardrails run before any tokens are spent: non-empty, max length, content policy.
- Output guardrails run after the agent: non-empty check, PII masking (never raises,
  always returns).
- Provide `run_input_guardrails()` and `run_output_guardrails()` convenience runners.
- Keep them deterministic and dependency-free (regex/plain Python), not model-based.

---

## 7. Evaluators style

- Evaluation is **post-hoc** and attaches scores by `trace_id`; it is not part of generation.
- Support the score types from the sample: `NUMERIC`, `CATEGORICAL`, `BOOLEAN`.
- Use `langfuse.create_score(trace_id=..., name=..., value=..., data_type=..., comment=...)`
  then `langfuse.flush()`.
- Be explicit that heuristic scores are not an LLM judge; add LLM-as-judge via the
  Langfuse UI or a separate evaluator when needed.

---

## 8. Safety, cost, and free-tier discipline

- Use only free-tier friendly defaults and keep them in `config.py` (verify model names
  at the provider console — names and limits change).
- Cap search results, tool iterations (`recursion_limit`), and input length.
- Treat all free hosted LLMs as data-logging services: only send sample/public data.
- Never hard-code API keys; the app reads them from the environment via `.env`.
- Mark uncertain library APIs, model names, or limits with a `VERIFY` comment and check
  current docs before relying on them.

### Never read `.env` — it holds the maintainer's real secrets

`.env` is private. **No agent may read it, or read from it indirectly.** That means:

- Do not open, `cat`, `head`, `tail`, `less`, `grep`, `diff`, `od`, `xxd`, or otherwise
  display `.env` — with the editor, the shell, a subagent, an MCP tool, or a script.
- Do not copy it, move it, stage it, or paste its contents into a chat, a commit, a
  log, an issue, or a Langfuse trace.
- Do not read it "just to check which keys exist" and do not write it either. Creation
  and editing of `.env` is the maintainer's job, done by hand.
- **Read `.env.example` instead.** It is the documented contract: every variable with a
  fake value, safe to print. If a variable is missing from `.env.example`, say so and
  ask — never go looking for the real value in `.env`.
- If a task appears to need a real secret, **stop and ask** the maintainer to run the
  command or export the variable.
- `opencode.json` machine-enforces this for OpenCode (deny `read`/`edit` on `.env*`,
  deny any `shell` command whose text contains `.env`). Do not weaken or delete those
  rules; every other agent honors this section.

### Ollama is the last option — do not install it

The maintainer will not install Ollama. It is a documented fallback in the roadmap, not a
default, and never a prerequisite.

- **Never install it for the user** — no `brew install ollama`, no `ollama pull`, no
  `docker run ollama`, no model weights downloaded into the repo or the machine.
- **Never add it as a dependency.** No `ollama`/`langchain-ollama` entry in
  `requirements.txt`, and never make setup, tests, or `main.py` require a running local
  server.
- **Never make it the default.** Hosted free-tier providers (Gemini, then Groq/OpenRouter)
  are the primary path, selected through `LLM_PROVIDER`. Ollama may appear only as the final
  entry in a fallback chain or as an optional adapter that is off by default.
- If a task appears to need a local model, **stop and ask first**; propose a hosted
  free-tier equivalent instead.
- Any Ollama code that does exist must stay optional and lazily imported, so the project
  runs with it completely absent.

---

## 9. When implementing a new feature

1. Re-read the matching `sample/` file and copy its shape (header comment, sections, naming).
2. Add/extend `config.py` constants instead of literals.
3. Put tools in `tools.py` and export them via `ALL_TOOLS`.
4. Add a `agents/<name>_agent.py` exposing `run_<name>(..., langfuse_handler)`.
5. Extend the `TypedDict` state and add `node_<step>` functions in `orchestrator.py`.
6. Instrument with the root span + `propagate_attributes`, events, and post-run scores.
7. Update `main.py` with a runnable test case and run it end-to-end.
8. If a pattern deviates from `sample/`, note why in a comment or in `docs/`.
9. **Stop before committing.** Propose a Conventional Commit message and wait for approval
   (see §10) — never `git commit` or `git push` on your own.

### Anti-patterns (avoid)
- A single mega-prompt doing search + extraction + prose in one call.
- Provider/model names scattered across modules.
- Manual span code inside agents instead of the `CallbackHandler`.
- Langfuse handler passed as a global or module-level singleton.
- Hard-coded `dict.get(key, default)` where the key may exist as `None` (use `or`).
- Swallowing agent/parse errors without emitting an event.
- Legacy `AgentExecutor` in new LangChain 1.x code.

---

## 10. Git: commit and push discipline

### Never commit or push automatically

Committing and pushing are **human-approved actions**, not part of finishing a task.

- Do **not** run `git commit`, `git push`, `git commit --amend`, `git rebase`, `git tag`, or
  open/merge a pull request unless the maintainer explicitly asks **in that same turn**.
- Editing files is fine. Leaving changes uncommitted and unstaged is the default end state.
- When the work is done, **stop and report**: list the changed files and propose a commit
  message. Wait for approval.
- A previous approval never carries forward. "Commit the last one" does not authorize
  committing the next change; ask again.
- Never bypass this with `--no-verify`, never force-push a shared branch
  (`main`, `release/*`), and never rewrite published history without written approval.
- If a push is requested and auth is missing, report the blocker; do not attempt credential
  workarounds or store tokens in files.

### Commit message format — Conventional Commits (mandatory)

Every commit message, and every git/PR/code-change description, MUST be:

```
<type>(<scope>): <short imperative description>
```

Example: `feat(agents): add sql_agent with read-only query guard`

**1. Allowed types** — pick exactly one:

| type | use for |
| --- | --- |
| `feat` | a new feature or capability |
| `fix` | a bug fix |
| `refactor` | restructuring code without changing behaviour |
| `perf` | performance improvements |
| `docs` | documentation only |
| `chore` | config, build, tooling, or dependency updates |

**2. Allowed scopes** — map directly to the modules shipped in this repository:

| scope | covers |
| --- | --- |
| `agents` | `agents/*_agent.py` — one scope for the agent layer |
| `orchestrator` | LangGraph wiring, state contract, graph nodes |
| `tools` | `tools.py` and `ALL_TOOLS` |
| `guardrails` | `guardrails.py` input/output safety |
| `evaluators` | `evaluators.py` scoring |
| `config` | `config.py`, `.env.example`, model/limit constants |
| `main` | `main.py` CLI entry point |
| `sample` | the `sample/` reference implementation |
| `docs` | `docs/` and top-level Markdown (`AGENTS.md`, `README.md`) |
| `deps` | `requirements.txt`, dependency bumps |
| `ci` | `.github/`, agent pointer files, lint/format config |
| `repo` | repo-wide chores that fit nothing above (`.gitignore`, layout) |

Rules for the message itself:

- Description is **imperative, lowercase, no trailing period**, ≤ 72 characters:
  `fix(tools): cap tavily results at five` — not `Fixed the tavily tool.`
- One logical change per commit; do not mix a `feat` and a `chore` in one message.
- Add a scope whenever the change is confined to one module above. Omit the scope
  (`chore: ...`) only when the change genuinely spans the whole repo.
- Use the body (separated by a blank line) for *why*, not *what*; wrap at 72 columns.
- Mark breaking changes with `!` after the type/scope and a `BREAKING CHANGE:` footer:
  `refactor(orchestrator)!: make state keys required`.
- Reference issues in the footer: `Refs: #12` / `Closes: #34`.

### Proposed commit message is part of the hand-off

When reporting completed work, always include a ready-to-run suggestion:

```
git add -A
git commit -m "feat(guardrails): block prompts longer than the configured cap"
```

Do not execute it until the maintainer says so.
