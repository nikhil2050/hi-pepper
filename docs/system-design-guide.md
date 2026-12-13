# System Design Guide — Concepts Used in This Project

What this is: a map from **system-design concepts** to where they actually appear in the
code, why each one was chosen, and what is still missing.
Why it exists: the architecture doc says *build the core by hand first, then compare with the
framework*, so the vocabulary needs to be traceable to real files, not to a diagram.

Scope: `src/backbone/` (the Phase 1 backbone) as it exists today, plus the design decisions
recorded in `docs/Chatbot Backbone_ Architecture, Build Spec and Tracker.md`. Anything in
`sample/` is labelled as reference material, not shipped code.
Related: `docs/testing-guide.md` covers how to verify each of these claims.

Legend for the **Status** column:

| Mark | Meaning |
| --- | --- |
| **In use** | Implemented and exercised by the running code or tests today |
| **Planned** | Designed and scheduled in a named task/phase, not built yet |
| **Deferred** | Known, deliberately postponed; see the gaps table |
| **Rejected** | Considered and left out on purpose |

---

## 1. The system in one paragraph

A stateless HTTP service receives a normalized chat request, validates it at the edge, hands
it to an LLM client that implements one interface, and returns a JSON reply or a
server-sent-event stream. Which provider answers is decided by configuration, not code, and a
failed provider is replaced by the next one in a chain. Everything provider-specific is
behind an adapter; everything tenant-specific, stateful, or measured is designed but not yet
built.

```
                    ┌──────────────────────────────┐
HTTP JSON ────────▶ │ main.py  (FastAPI routes)    │  validate at boundary (422)
                    │  /healthz /v1/chat /stream   │  inject the client, don't build it
                    └──────────────┬───────────────┘
                                   │ LLMClient interface (base.py)
                    ┌──────────────▼───────────────┐
                    │ factory.py  (provider gate)  │  config decides, code never branches
                    │  presets + LLM_FALLBACKS     │
                    └──────┬──────────────┬────────┘
                 ┌─────────▼──────┐   ┌───▼─────────────┐
                 │ OpenAICompat   │   │ FallbackClient  │ ordered failover
                 │ (5 providers)  │   │ → client[0..n]  │
                 └─────────┬──────┘   └───┬─────────────┘
                           │              │
                 ┌─────────▼──────┐   ┌───▼──────────────┐
                 │ Gemini / Groq  │   │ OllamaClient     │ optional, lazy import
                 │ OpenRouter ... │   │ (never default)  │
                 └────────────────┘   └──────────────────┘
```

---

## 2. Concept catalogue

### 2.1 Structure and modularity

| Concept | Where | Why it was used | Status |
| --- | --- | --- | --- |
| **Layered architecture** | `core/` (models) → `llm/` (providers) → `main.py` (transport) | Each layer only knows the one below it; the HTTP layer has no idea which provider runs | In use |
| **Separation of concerns** | `schemas.py` vs `config.py` vs `factory.py` vs `main.py` | Validation, configuration, selection, and transport change for different reasons | In use |
| **Interface / dependency inversion** | `llm/base.py` `LLMClient` (ABC) | Callers depend on an abstraction, so a new provider never edits route code | In use |
| **Adapter pattern** | `OpenAICompatClient` adapts 5 providers to one interface; `OllamaClient` adapts the native API | One protocol implementation instead of five near-duplicates | In use |
| **Factory + strategy** | `factory.build_client()` / `build_llm()` | Choosing a provider is a lookup, not an `if` ladder in every caller | In use |
| **Single source of provider knowledge** | `PRESETS` dict in `factory.py` | Provider names, URLs, and default models live in exactly one place | In use |
| **Anti-corruption layer (canonical model)** | `Message`, `ChatRequest`, `ChatResponse` | Upstream and downstream formats cannot leak into each other's shape | In use |
| **Encapsulation of optional subsystems** | lazy import inside `build_client("ollama")` | Deleting the Ollama module cannot break the rest of the app | In use |
| **Thin-channel / fat-core** | only `main.py` touches HTTP | Web widget, WhatsApp, Slack later reuse one core (`channels/`) | Planned (Phase 6) |
| **Ports and adapters at scale** | `api/`, `db/`, `core/`, `llm/` packages exist today; `memory/`, `rag/`, `tools/`, `channels/`, `metering/` are planned in the layout | The package boundaries mark where future phases plug in | In use (seams only) |

### 2.2 Configuration and deployment (12-factor)

| Concept | Where | Why it was used | Status |
| --- | --- | --- | --- |
| **Externalized configuration** | `config.py` `Settings` via `pydantic-settings` | The same image runs in dev and prod by changing env, not code | In use |
| **Config-as-flag (provider gate)** | `LLM_PROVIDER`, `LLM_MODEL`, `LLM_FALLBACKS` | Swapping a provider is an operational change, not a release | In use |
| **Secrets out of the repo** | `.env` gitignored, `.env.example` committed, keys only via env | No credential ever lands in git history | In use |
| **Precedence rules** | shell env > `.env` file > defaults | A one-off test never requires editing files; locked in by `tests/test_config.py` | In use |
| **Fail-fast on misconfiguration** | `build_client` raises `Set GROQ_API_KEY…` | A missing key surfaces at startup or first call, with an actionable message | In use |
| **Progressive degradation** | invalid fallback is skipped with a warning | One bad backup does not stop the app from serving | In use |
| **Infrastructure as code** | `docker-compose.yml` (pgvector, Redis, named volume) | Reproducible local infrastructure in one file | In use (defined + running) |
| **Durable state volume** | `pgdata` named volume | Container restarts must not wipe the database | In use (service up) |

### 2.3 Reliability and failure design

| Concept | Where | Why it was used | Status |
| --- | --- | --- | --- |
| **Failover chain (chain of responsibility)** | `fallback.py` `FallbackClient` | Free tiers fail often; a deployment must keep answering | In use |
| **Ordered degradation** | `build_llm` = primary, then `LLM_FALLBACKS` in order | Predictable quality: best model first, cheapest last | In use |
| **Consistency boundary on partial output** | `stream()` fails over only before the first token | Never stitch half a reply from two models | In use |
| **Aggregate error with cause** | `raise RuntimeError(...) from last_error` | Callers get one clear failure, logs keep the originals | In use |
| **Failure isolation by module** | Ollama import + `OllamaClient` optional | A missing local server cannot take down hosted providers | In use |
| **Timeout budget** | `timeout=120` on non-streaming calls | A dead TCP connection must not hang a request forever | In use (partial — see gaps) |
| **Liveness vs readiness** | `/healthz` answers without touching a provider | The process is up even when the model is not; keeps probes cheap | In use (liveness only) |
| **Retry with backoff** | — | Would help on 429/5xx; today failover is the only recovery | Deferred |
| **Circuit breaker** | — | Would stop hammering a provider that is clearly down | Deferred |
| **Bulkhead isolation** | — | One slow provider currently consumes the request's full time budget | Deferred |

### 2.4 Performance and latency

| Concept | Where | Why it was used | Status |
| --- | --- | --- | --- |
| **Asynchronous I/O** | `async def` throughout `llm/`, `httpx.AsyncClient` | Waiting on the network must not block other requests | In use |
| **Streaming (incremental delivery)** | `stream()` + `StreamingResponse` + SSE | Perceived latency: first token in a second beats a full reply in ten | In use |
| **Transport choice by direction** | SSE, not WebSocket | Traffic is one-way server→client; SSE survives proxies and needs no handshake | In use |
| **Lazy initialization** | `get_llm()` builds on first request | Import and startup never touch secrets or the network | In use |
| **Memoization / per-process singleton** | `@lru_cache` on `get_llm`, `get_settings` | One client (connection pool) per process instead of one per request | In use |
| **Stateless request handling** | conversation history arrives in `messages` | Any worker can serve any request; no sticky sessions | In use (today) |
| **Shared cache / session store** | Redis defined in compose | Needed once conversations and rate limits become server-side | Planned (Phase 2) |
| **Backpressure control** | — | A slow client can currently hold a stream open indefinitely | Deferred |
| **Horizontal scaling** | — | Requires the state work above (sessions in Redis, settings not cached per worker) | Planned |

### 2.5 API and data contracts

| Concept | Where | Why it was used | Status |
| --- | --- | --- | --- |
| **Contract-first, generated docs** | FastAPI + `/openapi.json`, `/docs` | The contract is executable and always matches the code | In use |
| **Validation at the boundary** | Pydantic models + `Literal["system","user","assistant"]` | Bad input becomes a 422, not an exception deep in a provider call | In use |
| **Versioned interface** | `/v1/...` prefix | Breaking changes get `/v2`, old clients keep working | In use |
| **Uniform response shape** | `ChatResponse{message:{role,content}}` | Every channel parses one shape; no provider payload leaks out | In use |
| **Canonical errors** | `raise_for_status()` → HTTP status; 422 for validation | Clients branch on status classes, not on prose | In use |
| **Tenant-aware schema from day 1** | `tenant_id` on every planned table | Retrofitting isolation is a rewrite; adding it now is a column | Planned (tasks 7-8) |
| **Hashed credentials at rest** | `api_keys.key_hash` | A database leak must not leak usable keys | Planned (task 7) |
| **Usage metering as an event** | `usage_events` (provider, model, tokens, latency) | Billing and cost control are queries, not guesswork | Planned (task 8) |
| **Audit trail** | `agent_runs`, `approvals`, prompt/model versions | Agent actions must be explainable after the fact | Planned (Phase 4) |

### 2.6 Security and multi-tenancy

| Concept | Where | Why it was used | Status |
| --- | --- | --- | --- |
| **Zero secrets in source** | `.gitignore`, `.env.example`, env lookup | The repo is publishable; the keys are not | In use |
| **Least privilege for tooling** | read-only SQL tool, allowlists, human approval | An LLM must never hold write authority over production data | Planned (Phases 4-5) |
| **Guardrails as deterministic code** | `sample/guardrails.py`: blocklists, length caps, PII masking | Model behaviour cannot be trusted to enforce policy | Reference only |
| **Prompt-injection defence** | guardrails + tool allowlists in the design rules | Untrusted text (RAG, web) must not become instructions | Planned (Phase 8) |
| **Tenant isolation** | `tenant_id` on tables, request-scoped resolution | One customer's data must never appear in another's reply | Planned (tasks 7-8) |
| **Data-logging awareness** | "sample data only" rule for free tiers | Free hosted models may train on prompts | Policy in use |
| **Request authentication** | — | `/v1/chat` is currently open on the network | Deferred (task 7) |
| **Rate limiting / quotas** | — | One client can exhaust the free daily quota | Deferred (task 7) |

### 2.7 Observability and operability

| Concept | Where | Why it was used | Status |
| --- | --- | --- | --- |
| **Structured logging at decision points** | `log.warning("Skipping fallback …")`, `"<client> failed"` | Failover must be explainable from logs alone | In use |
| **Health endpoint** | `GET /healthz` | Cheap liveness signal for Compose, systemd, or a load balancer | In use |
| **Tracing (spans, generations)** | `sample/orchestrator.py` (Langfuse SDK v4) | Per-call latency and prompt history for a multi-step pipeline | Reference only |
| **Evaluation as a separate step** | `sample/evaluators.py` scores attached by trace id | Quality measurement must not sit inside the request path | Reference only |
| **Metrics (latency, tokens, error rate)** | — | Needed before tuning anything | Planned (Phase 8) |
| **Readiness / deep health** | — | `/healthz` does not check provider or database reachability | Deferred |

### 2.8 Testability as a design property

| Concept | Where | Why it was used | Status |
| --- | --- | --- | --- |
| **Dependency injection** | `Depends(get_llm)` + `dependency_overrides` | The route receives its collaborator, so tests substitute a fake | In use |
| **Seams / injection points** | `transport=` parameter on both HTTP clients | Real client code runs against `httpx.MockTransport`; no network | In use |
| **Configuration seams** | `get_settings` monkeypatched in tests | Provider logic is tested without the environment | In use |
| **Offline-by-default suite** | 59 tests, no keys, ~0.3 s | Fast feedback, runnable on any machine, no token spend | In use |
| **Live probe separated from tests** | `scripts/try_llm.py` | "Is my key valid?" is an operational question, not a unit test | In use |

---

## 3. Design decisions worth defending

1. **One interface, many providers.** `LLMClient` has two methods. Everything else is
   provider trivia behind it. That is what makes a provider swap a config change.
2. **Failover is a requirement, not a feature.** Free tiers rotate models, cap requests, and
   log prompts. The chain is the availability plan for a $0 budget.
3. **Never stitch a half reply.** Failing over mid-stream would produce a coherent-looking
   answer from two different models — worse than an honest error.
4. **Consistency at the edge, flexibility in the core.** Pydantic rejects bad input before any
   token is spent; inside, clients are free to speak whatever protocol a provider needs.
5. **Stateless by default, stateful by exception.** Today a request carries its own history,
   which is why no session store exists yet. Redis, Postgres, and tenancy are scoped to the
   phase that needs them.
6. **Build it by hand, then compare.** The provider layer is hand-written on purpose; LiteLLM
   and LangGraph come later as a comparison, so the trade-offs are learned rather than copied.

---

## 4. Deliberately not used

| Concept | Why not (yet) |
| --- | --- |
| **Microservices** | One deployable, one process; the modular layout already gives the seams |
| **Event-driven / message queue** | No async workload exists; Redis-based queue arrives with background jobs |
| **CQRS / event sourcing** | Chat history is read-mostly and small; no audit-driven write model required |
| **Service mesh / API gateway product** | FastAPI + an auth dependency covers Phase 1; the "gateway" is a layer, not a product |
| **Kubernetes** | Docker Compose on one machine; orchestration is a Phase 8+ question |
| **Distributed cache** | Redis is defined in Compose but unused until sessions and rate limits exist |
| **Idempotency keys** | No writes yet; required once `/v1/chat` persists messages and meters usage |
| **Multi-region / disaster recovery** | Free-tier learning project; the fallback chain is the availability story |

---

## 5. Known gaps, ranked

These are design gaps, not bugs, and each has a home in the tracker.

| # | Gap | Consequence today | Fix (task) |
| --- | --- | --- | --- |
| 1 | `/v1/chat` is unauthenticated | Anyone who can reach the port can spend your quota | API-key auth + tenant resolution (task 7) |
| 2 | Streaming has `timeout=None` | A stalled provider can hold a connection open indefinitely | Per-chunk/idle timeout (Phase 1 hardening) |
| 3 | No retries or backoff | A single 429 moves to the next provider, or fails if none work | Retry policy + circuit breaker (Phase 8) |
| 4 | `lru_cache` on `get_llm` is per process | `uvicorn --workers N` builds N clients; env changes need a restart | Documented; move to startup lifespan later |
| 5 | `/healthz` is shallow | A load balancer keeps sending traffic while every provider is down | Readiness probe with a cheap dependency check |
| 6 | Fallback can mask a broken primary | The 401 Groq/OpenRouter keys were invisible until probed directly | Startup validation of configured providers |
| 7 | No metrics or tracing in the backbone | Latency and failure rates are guesses | Langfuse + counters (Phase 8) |
| 8 | No input length cap in the backbone | A huge prompt costs tokens before any guardrail sees it | Port `sample/guardrails.py` limits (Phase 8) |
| 9 | History is client-supplied | A caller can rewrite the past; no server-side transcript yet | Persist messages (task 8) |
| 10 | Single global provider for all tenants | No per-tenant model choice or quota | Tenant config (Phase 7) |

---

## 6. How `sample/` maps to later phases

`sample/` (Company Research Agent) is the reference for the multi-agent stage, not part of the
backbone. It already demonstrates patterns Phase 4 will need:

| Concept | In `sample/` | Backbone equivalent today |
| --- | --- | --- |
| **Pipeline / staged processing** | `orchestrator.py`: research → analysis → report | single LLM call |
| **State machine with typed state** | LangGraph `StateGraph` + `ResearchState` `TypedDict` | none (stateless) |
| **Orchestrator–worker split** | one file per agent, wired by the graph | one provider call |
| **Deterministic guardrails outside the model** | `guardrails.py` (length, blocklist, PII masking) | none yet |
| **Tracing hierarchy** | root span + `propagate_attributes` + events | none yet |
| **Offline evaluation by trace id** | `evaluators.py` | none yet |
| **Bounded tool use** | `recursion_limit`, `MAX_SEARCH_RESULTS` | no tools yet |

The rule from `AGENTS.md` still applies: build the backbone version by hand first, then adopt
these frameworks with the trade-offs understood.

---

## 7. One-screen summary

- **Shape:** layered, stateless HTTP service over a provider-agnostic LLM interface.
- **Extensibility:** factory + adapter; providers are data (`PRESETS`), not branches.
- **Availability:** ordered fallback chain with a consistency boundary on streaming.
- **Latency:** async I/O and SSE streaming; lazy, memoized client construction.
- **Contracts:** Pydantic at the edge, versioned paths, generated OpenAPI.
- **Config:** 12-factor env with explicit precedence; secrets never in the repo.
- **Testability:** dependency injection, transport seams, offline suite.
- **Next:** authentication and tenancy (task 7), persistence and metering (task 8).
