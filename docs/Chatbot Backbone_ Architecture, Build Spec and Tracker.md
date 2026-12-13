# Chatbot Backbone: Architecture, Build Spec and Tracker

> Planning stage. Free-tier limits, licences, library APIs, and model names change often. Items marked **VERIFY** must be checked in current docs before you rely on them.

**Changes in this version:** added section 13.8, a 28-point agentic AI principles checklist with stage markers, and extra audit, kill-switch, and reproducibility fields in the data model.

## 1. Decisions

| Area | Decision |
| --- | --- |
| Goal | Reusable, multi-tenant chatbot backbone to learn from and monetise later |
| Monetisation | Undecided, so design for multi-tenancy and usage metering from day 1 |
| Channels | Web widget, WhatsApp, Slack/Teams/API (thin adapters over one core) |
| Philosophy | Build the core by hand, compare with frameworks, extract reusable modules |
| Stack | Python (FastAPI) core, TypeScript widget |
| LLMs | **Free hosted APIs first, chosen by a config flag** (`LLM_PROVIDER`). **Ollama is the local backup.** Paid tiers later by changing the flag. |
| Test data | GitLab public handbook (RAG), Olist e-commerce (SQL). Both for **learning only** |
| Budget | $0, free tiers only |
| Time | 10 to 20 hours per week |
| Language | English only |
| Python learning | Learn concepts as needed, no separate primer |
| Machines | MacBook Pro M3 Pro (18 GB) primary; Acer Swift Air 16 (16 GB, integrated graphics) secondary |

## 2. Architecture

```
Channels: Web widget | WhatsApp | Slack/Teams | REST API
        |  (thin adapters -> one normalized message format)
        v
API Gateway: API-key auth, tenant ID, rate limits, streaming (SSE)
        v
Orchestrator: conversation loop -> route -> tools/RAG -> response
   |            |             |            |
   v            v             v            v
LLM Gateway   RAG pipeline  Tool registry  Memory service
(flag-chosen  (ingest,      (APIs, SQL     (session +
 provider +    chunk, embed, read-only,     long-term)
 fallbacks)    retrieve)     actions)
        v
Guardrails | Observability/evals | Usage metering (per tenant)
        v
Postgres (+pgvector) | Redis
```

### Design rules

- `tenant_id` on every table and every request from day 1
- Log usage (tokens, latency, cost estimate) from day 1; billing is a later add-on
- Channels never call the LLM directly; they only call the core
- All provider-specific code lives behind one `LLMClient` interface; choosing a provider is a config change, never a code change
- SQL access is read-only and goes through a controlled tool, never raw LLM-generated writes
- Human approval for any tool action with side effects (e.g. sending email)
- Free tiers can fail or change at any time, so every deployment has a fallback chain

## 3. Layers and free choices

| Layer | Start with | Upgrade to |
| --- | --- | --- |
| LLM | Free hosted API (default: Gemini), fallbacks Groq/OpenRouter, Ollama as local backup | Paid tier of the same provider, or another, via the flag |
| LLM abstraction | Own interface plus one OpenAI-compatible client, later compare with LiteLLM | Same interface, new providers |
| Orchestration | Hand-written loop, then LangGraph | Same |
| Embeddings | sentence-transformers (local) | Hosted embeddings if quality demands |
| Vector store | pgvector in Postgres | Qdrant at scale |
| Cache and session | Redis | Managed Redis |
| Queue | Redis-based | Kafka or RabbitMQ |
| Observability | Langfuse (self-hosted) | Managed or same |
| Deploy | Docker Compose locally | Free-tier host, then AWS/Azure (**VERIFY** current options) |

## 4. Repository structure

```
chatbot-backbone/
├── pyproject.toml              # pytest config
├── requirements.txt
├── docker-compose.yml          # postgres+pgvector, redis
├── .env                        # secrets and flags (never commit)
├── .env.example
├── alembic/                    # DB migrations (Phase 1, task 8)
├── src/backbone/
│   ├── main.py                 # FastAPI entry
│   ├── config.py               # settings and the LLM_* flags
│   ├── api/
│   │   ├── deps.py             # auth, tenant resolution
│   │   ├── chat.py             # chat routes (moved out of main.py later)
│   │   ├── conversations.py
│   │   └── documents.py        # Phase 3
│   ├── core/
│   │   ├── orchestrator.py     # conversation loop
│   │   ├── schemas.py          # normalized message models
│   │   └── prompts/
│   ├── llm/
│   │   ├── base.py             # LLMClient interface
│   │   ├── openai_compat.py    # one client for many providers
│   │   ├── ollama.py           # local backup
│   │   ├── factory.py          # provider presets plus the flag
│   │   └── fallback.py         # try the next provider on failure
│   ├── memory/                 # Phase 2
│   ├── rag/                    # Phase 3
│   ├── tools/                  # Phases 4-5
│   ├── channels/               # Phase 6 adapters
│   ├── guardrails/             # Phase 8
│   ├── metering/               # usage events
│   └── db/                     # models.py, session.py
├── scripts/                    # manual try-outs
├── widget/                     # TypeScript chat widget
├── tests/
└── docs/
```

## 5. Data model

| Table | Key columns | Phase |
| --- | --- | --- |
| `tenants` | id, name, plan, created_at | 1 |
| `api_keys` | id, tenant_id, key_hash, label, active | 1 |
| `end_users` | id, tenant_id, external_id, created_at | 1 |
| `conversations` | id, tenant_id, end_user_id, channel, created_at | 1 |
| `messages` | id, tenant_id, conversation_id, role, content, created_at | 1 |
| `usage_events` | id, tenant_id, conversation_id, provider, model, input_tokens, output_tokens, latency_ms, created_at | 1 |
| `documents` | id, tenant_id, source, title, status | 3 |
| `chunks` | id, tenant_id, document_id, text, embedding, metadata | 3 |
| `memories` | id, tenant_id, end_user_id, fact, created_at | 2 |
| `tool_calls` | id, tenant_id, message_id, tool, args, result, schema_valid, approved_by | 4 |
| `agents` | id, tenant_id, parent_id (empty until Stage C), name, role, owner_user_id, system_prompt, prompt_version, scope, tool_allowlist, data_sources, escalation_rules, enabled (kill switch), version, active | 4 |
| `agent_runs` | id, tenant_id, agent_id, parent_run_id, conversation_id, input, output, tools_used, model, model_version, temperature, input_tokens, output_tokens, latency_ms, status, grounded, idempotency_key, created_at | 4 |
| `approvals` | id, tenant_id, agent_run_id, requested_action, amount, status, approved_by, decided_at | 4 |

Store only a hash of API keys, never the raw key.

## 6. API design (v1)

| Method and path | Purpose | Phase |
| --- | --- | --- |
| `GET /healthz` | Liveness check | 1 |
| `POST /v1/chat` | Send messages, get the full reply as JSON | 1 |
| `POST /v1/chat/stream` | Same input, reply streamed as server-sent events | 1 |
| `GET /v1/conversations/{id}` | Fetch history | 1 |
| `POST /v1/documents` | Upload a document for RAG | 3 |
| `POST /channels/whatsapp/webhook` | Inbound WhatsApp messages | 6 |
| `POST /channels/slack/events` | Inbound Slack events | 6 |

Auth (API key resolved to a tenant) arrives in task 7. **VERIFY** the FastAPI dependency pattern in the current docs when you get there.

## 7. LLM strategy: free options and the config flag

### 7.1 Free LLM options (researched 2026-12-12)

Sources: provider docs where I could reach them, plus community-maintained lists and blog posts, which are **secondhand**. Numbers conflict between sources and change often. **VERIFY every limit in the provider's own console before depending on it.**

| Rank | Provider | Reported free allowance | OpenAI-compatible base URL | Main catches |
| --- | --- | --- | --- | --- |
| 1 | **Google Gemini** (AI Studio) | Free tier, no card; free models reported include Gemini 3.x Flash and Flash-Lite and Gemma 4; Google no longer publishes one per-model limit table, so read your own quota in AI Studio | `https://generativelanguage.googleapis.com/v1beta/openai` | Free-tier prompts may be used to improve Google products (EEA/UK/CH differ); terms reportedly require paid services when serving end users in EEA/CH/UK; models get retired |
| 2 | **Groq** | Free, no card; chat models such as gpt-oss-120b reported at 30 RPM, 1,000 requests/day, 200K tokens/day | `https://api.groq.com/openai/v1` | Limits per organisation; models get removed (Llama 3.1 8B reportedly left the free tier in 2026); one December 2026 article claims a drop to 100 requests per model per day from 14 December, **VERIFY in the console** |
| 3 | **OpenRouter** | `:free` models: 20 requests/min and 50 requests/day (1,000/day after buying $10 of credits once) | `https://openrouter.ai/api/v1` | Tiny daily cap; failed attempts count; free providers may log prompts for training; a negative balance blocks free models |
| 4 | **OpenCode Zen** | Several free models (e.g. `deepseek-v4-flash-free`, `mimo-v2.5-free`) through a pay-per-use gateway | `https://opencode.ai/zen/v1` | Docs say sign-in includes adding billing details (card may be needed, **VERIFY**); free list rotates; I found no free-tier limits or data terms |
| 5 | **Mistral** ("Experiment" plan) | Reported about 1B tokens/month but only about 2 requests/min | `https://api.mistral.ai/v1` (**VERIFY**, not in presets) | Reported to require opting into data training and phone verification |
| 6 | **NVIDIA NIM** | Free with NVIDIA Developer Program; 100+ models; limits unpublished | `https://integrate.api.nvidia.com/v1` | Prototyping only; usage is logged; production needs an NVIDIA AI Enterprise licence, so **not for a monetised product** |
| 7 | **Cloudflare Workers AI** | 10,000 Neurons/day shared, 60+ models | URL contains your account id (not in presets) | Daily budget small; some models need a paid plan |
| 8 | Others (lower trust) | Kilo gateway free pool (no key, about 200 requests/hour per IP), OVHcloud anonymous (2 requests/min per IP), AxForge (3M tokens/30 days), Runcrate (weekly allowance), Hugging Face monthly credits, Cohere trial | Varies | Rotating lineups; several log prompts; Cohere trial is non-commercial |

**Not free through the API:**

| Provider | What I found |
| --- | --- |
| **OpenAI** | No standing free API tier. Complimentary daily tokens exist only for eligible organisations that opt into data sharing and hold a positive balance. |
| **Anthropic (Claude)** | No ongoing free API tier. The free Claude app plan is chat only. Sources mention a small one-time trial credit for new Console accounts (amount varies, **VERIFY**), and paid plans such as Max include monthly API credits. |
| **Cerebras** | Conflicting reports: older sources say about 1M tokens/day free; an October 2026 source says it is trial credits with a card. **VERIFY** before planning on it. |
| **Ollama (local)** | Free and private; your MacBook is the realistic host. Quality and speed are below the big hosted models. |

**What this means for the plan**

- Default: **Gemini**, with **Groq** and **OpenRouter** as fallbacks, then **Ollama** as the last resort.
- Free tiers often let the provider train on or log your prompts. Use sample data only, and never send customer data through them.
- Caps are small and can change without notice, so the fallback chain is a requirement, not an extra.
- Before monetising, move to a paid tier (or a provider whose terms allow commercial use): the flag makes that a config change.

### 7.2 How the flag works

| Setting | Meaning | Example |
| --- | --- | --- |
| `LLM_PROVIDER` | Main provider | `gemini`, `groq`, `openrouter`, `opencode_zen`, `nvidia_nim`, `ollama`, `custom` |
| `LLM_MODEL` | Model for the main provider (optional) | Leave unset to use the preset default |
| `LLM_FALLBACKS` | Comma list tried in order if the main one fails | `groq,ollama` |
| `<PROVIDER>_API_KEY` | Key for each provider you use | `GEMINI_API_KEY` |
| `LLM_BASE_URL`, `LLM_API_KEY` | For `custom`: any OpenAI-compatible endpoint | Mistral, Cloudflare, a paid provider |

Environment variables override the `.env` file (checked in a test). Restart the server after changing `.env`.

## 8. Phase 1 setup and starter code (tasks 1 to 6)

All code below was run on Python 3.12 in a test sandbox: 10 tests pass, the OpenAI-compatible client worked against a simulated server in both normal and streaming modes, provider selection through the flag worked through the API, and failover from a dead provider to a working one worked. It has **not** been run against a real Gemini, Groq, or Ollama endpoint. The preset base URLs and default model names come from the research above and must be **VERIFIED** with your own keys.

### 8.1 Setup commands (macOS)

```bash
# 1. Free API keys (no code needed)
#    Gemini: Google AI Studio   | Groq: console.groq.com | OpenRouter: openrouter.ai/keys
#    VERIFY signup requirements (phone, region, card) on each site.

# 2. Optional local backup runtime. VERIFY install method on ollama.com
brew install ollama          # or use the installer from ollama.com
ollama serve                 # leave running (the desktop app may already do this)
ollama pull gemma3           # VERIFY name and size in the Ollama library for 18 GB
ollama list                  # confirm the exact model name

# 3. Project
mkdir chatbot-backbone && cd chatbot-backbone && git init
python3 -m venv .venv && source .venv/bin/activate
pip install fastapi "uvicorn[standard]" httpx pydantic-settings pytest
pip freeze > requirements.txt
mkdir -p src/backbone/{api,core,llm,db} scripts tests
touch src/backbone/__init__.py src/backbone/{api,core,llm,db}/__init__.py
```

`.env` (real keys go here; add `.env` to `.gitignore`, and keep a copy named `.env.example` with fake values):

```
LLM_PROVIDER=gemini
# LLM_MODEL=              (leave unset to use the preset default)
LLM_FALLBACKS=groq,ollama
GEMINI_API_KEY=your-gemini-key
GROQ_API_KEY=your-groq-key
OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_MODEL=gemma3
```

`.gitignore`:

```
.venv/
.env
__pycache__/
```

`pyproject.toml`:

```toml
[tool.pytest.ini_options]
pythonpath = ["src"]
```

`docker-compose.yml` (needed from task 8; not tested here, so **VERIFY** image tags; credentials are dev-only):

```yaml
services:
  postgres:
    image: pgvector/pgvector:pg16
    environment:
      POSTGRES_USER: backbone
      POSTGRES_PASSWORD: backbone
      POSTGRES_DB: backbone
    ports: ["5432:5432"]
    volumes: ["pgdata:/var/lib/postgresql/data"]
  redis:
    image: redis:7
    ports: ["6379:6379"]
volumes:
  pgdata:
```

### 8.2 Source files

**`src/backbone/config.py`** (task 2: settings and the LLM flags)

```python
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Reads values from environment variables or a .env file."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # --- Which LLM to use: change these flags, not the code ---
    llm_provider: str = "gemini"  # gemini | groq | openrouter | opencode_zen | nvidia_nim | ollama | custom
    llm_model: str | None = None  # None = the provider's default model (see factory.py)
    llm_fallbacks: str = "ollama"  # comma-separated, tried in order if the main one fails

    # --- API keys (only the ones you use) ---
    gemini_api_key: str | None = None
    groq_api_key: str | None = None
    openrouter_api_key: str | None = None
    opencode_api_key: str | None = None
    nvidia_api_key: str | None = None

    # --- "custom" provider: any OpenAI-compatible endpoint ---
    llm_base_url: str | None = None
    llm_api_key: str | None = None

    # --- Ollama (local backup) ---
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "gemma3"  # VERIFY: use a model you have pulled (ollama list)


settings = Settings()
```

**`src/backbone/core/schemas.py`** (task 3: normalized message models, using Pydantic)

```python
from typing import Literal

from pydantic import BaseModel


class Message(BaseModel):
    role: Literal["system", "user", "assistant"]
    content: str


class ChatRequest(BaseModel):
    messages: list[Message]


class ChatResponse(BaseModel):
    message: Message
```

**`src/backbone/llm/base.py`** (task 4: the provider interface)

```python
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator

from backbone.core.schemas import Message


class LLMClient(ABC):
    """Every provider (Ollama, hosted, fake) implements this interface."""

    @abstractmethod
    async def generate(self, messages: list[Message]) -> str:
        """Return the full reply text."""

    @abstractmethod
    def stream(self, messages: list[Message]) -> AsyncIterator[str]:
        """Yield the reply in small pieces as they arrive."""
```

**`src/backbone/llm/openai_compat.py`** (task 4: one client for every OpenAI-style provider)

```python
import json
from collections.abc import AsyncIterator

import httpx

from backbone.core.schemas import Message
from backbone.llm.base import LLMClient


class OpenAICompatClient(LLMClient):
    """Works with any provider that offers an OpenAI-style /chat/completions endpoint."""

    def __init__(self, base_url: str, api_key: str, model: str):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model

    def _headers(self) -> dict:
        return {"Authorization": f"Bearer {self.api_key}"}

    def _payload(self, messages: list[Message], stream: bool) -> dict:
        return {
            "model": self.model,
            "messages": [m.model_dump() for m in messages],
            "stream": stream,
        }

    async def generate(self, messages: list[Message]) -> str:
        async with httpx.AsyncClient(timeout=120) as client:
            r = await client.post(
                f"{self.base_url}/chat/completions",
                headers=self._headers(),
                json=self._payload(messages, False),
            )
            r.raise_for_status()
            return r.json()["choices"][0]["message"]["content"] or ""

    async def stream(self, messages: list[Message]) -> AsyncIterator[str]:
        async with httpx.AsyncClient(timeout=None) as client:
            async with client.stream(
                "POST",
                f"{self.base_url}/chat/completions",
                headers=self._headers(),
                json=self._payload(messages, True),
            ) as r:
                r.raise_for_status()
                async for line in r.aiter_lines():
                    if not line.startswith("data:"):
                        continue  # skip blank lines and comments
                    data = line[5:].strip()
                    if data == "[DONE]":
                        break
                    choices = json.loads(data).get("choices") or []
                    if choices:
                        text = choices[0].get("delta", {}).get("content")
                        if text:
                            yield text
```

**`src/backbone/llm/ollama.py`** (task 4: local backup, native Ollama API)

```python
import json
from collections.abc import AsyncIterator

import httpx

from backbone.config import settings
from backbone.core.schemas import Message
from backbone.llm.base import LLMClient


class OllamaClient(LLMClient):
    def __init__(self, base_url: str | None = None, model: str | None = None):
        self.base_url = base_url or settings.ollama_base_url
        self.model = model or settings.ollama_model

    def _payload(self, messages: list[Message], stream: bool) -> dict:
        return {
            "model": self.model,
            "messages": [m.model_dump() for m in messages],
            "stream": stream,
        }

    async def generate(self, messages: list[Message]) -> str:
        async with httpx.AsyncClient(timeout=120) as client:
            r = await client.post(
                f"{self.base_url}/api/chat", json=self._payload(messages, False)
            )
            r.raise_for_status()
            return r.json()["message"]["content"]

    async def stream(self, messages: list[Message]) -> AsyncIterator[str]:
        # "async def" + "yield" makes this an async generator:
        # it hands back one piece at a time instead of building the whole reply.
        async with httpx.AsyncClient(timeout=None) as client:
            async with client.stream(
                "POST", f"{self.base_url}/api/chat", json=self._payload(messages, True)
            ) as r:
                r.raise_for_status()
                async for line in r.aiter_lines():  # Ollama sends one JSON object per line
                    if not line:
                        continue
                    chunk = json.loads(line)
                    if chunk.get("done"):
                        break
                    yield chunk["message"]["content"]
```

**`src/backbone/llm/fallback.py`** (task 4: try the next provider on failure)

```python
import logging
from collections.abc import AsyncIterator

from backbone.core.schemas import Message
from backbone.llm.base import LLMClient

log = logging.getLogger(__name__)


class FallbackClient(LLMClient):
    """Tries each client in order; moves on when one fails."""

    def __init__(self, clients: list[LLMClient]):
        self.clients = clients

    async def generate(self, messages: list[Message]) -> str:
        last_error: Exception | None = None
        for client in self.clients:
            try:
                return await client.generate(messages)
            except Exception as e:  # rate limit, outage, bad key...
                log.warning("%s failed: %s", type(client).__name__, e)
                last_error = e
        raise RuntimeError("All LLM providers failed") from last_error

    async def stream(self, messages: list[Message]) -> AsyncIterator[str]:
        last_error: Exception | None = None
        for client in self.clients:
            started = False
            try:
                async for token in client.stream(messages):
                    started = True
                    yield token
                return
            except Exception as e:
                if started:  # already sent text to the user: cannot switch midway
                    raise
                log.warning("%s failed: %s", type(client).__name__, e)
                last_error = e
        raise RuntimeError("All LLM providers failed") from last_error
```

**`src/backbone/llm/factory.py`** (task 4: provider presets and the flag)

```python
import logging

from backbone.config import settings
from backbone.llm.base import LLMClient
from backbone.llm.fallback import FallbackClient
from backbone.llm.ollama import OllamaClient
from backbone.llm.openai_compat import OpenAICompatClient

log = logging.getLogger(__name__)

# name -> (base URL, settings field holding the API key, default model)
# VERIFY: free model names and endpoints change often.
PRESETS: dict[str, tuple[str, str, str]] = {
    "gemini": (
        "https://generativelanguage.googleapis.com/v1beta/openai",
        "gemini_api_key",
        "gemini-3.5-flash-lite",
    ),
    "groq": ("https://api.groq.com/openai/v1", "groq_api_key", "openai/gpt-oss-120b"),
    "openrouter": (
        "https://openrouter.ai/api/v1",
        "openrouter_api_key",
        "google/gemma-4-31b-it:free",
    ),
    "opencode_zen": (
        "https://opencode.ai/zen/v1",
        "opencode_api_key",
        "deepseek-v4-flash-free",
    ),
    "nvidia_nim": (
        "https://integrate.api.nvidia.com/v1",
        "nvidia_api_key",
        "nvidia/nemotron-3-ultra-550b-a55b",
    ),
}
PROVIDER_NAMES = sorted([*PRESETS, "ollama", "custom"])


def build_client(name: str, model: str | None = None) -> LLMClient:
    name = name.strip().lower()
    if name == "ollama":
        return OllamaClient(model=model)
    if name == "custom":
        if not (settings.llm_base_url and settings.llm_api_key and model):
            raise ValueError("custom needs LLM_BASE_URL, LLM_API_KEY and LLM_MODEL")
        return OpenAICompatClient(settings.llm_base_url, settings.llm_api_key, model)
    if name not in PRESETS:
        raise ValueError(
            f"Unknown provider '{name}'. Choose one of: {', '.join(PROVIDER_NAMES)}"
        )
    base_url, key_field, default_model = PRESETS[name]
    api_key = getattr(settings, key_field)
    if not api_key:
        raise ValueError(f"Set {key_field.upper()} to use provider '{name}'")
    return OpenAICompatClient(base_url, api_key, model or default_model)


def build_llm() -> LLMClient:
    """Main provider from LLM_PROVIDER, then the LLM_FALLBACKS list in order."""
    clients = [build_client(settings.llm_provider, settings.llm_model)]
    for name in (n.strip() for n in settings.llm_fallbacks.split(",")):
        if not name:
            continue
        try:
            clients.append(build_client(name))
        except ValueError as e:
            log.warning("Skipping fallback '%s': %s", name, e)
    return clients[0] if len(clients) == 1 else FallbackClient(clients)
```

**`src/backbone/main.py`** (tasks 2, 5, 6: health, chat, streaming chat)

```python
import json
from functools import lru_cache

from fastapi import Depends, FastAPI
from fastapi.responses import StreamingResponse

from backbone.core.schemas import ChatRequest, ChatResponse, Message
from backbone.llm.base import LLMClient
from backbone.llm.factory import build_llm

app = FastAPI(title="Chatbot Backbone")


@lru_cache
def get_llm() -> LLMClient:
    """Built once, on first use, from the LLM_* settings."""
    return build_llm()


@app.get("/healthz")
async def healthz():
    return {"status": "ok"}


@app.post("/v1/chat", response_model=ChatResponse)
async def chat(req: ChatRequest, llm: LLMClient = Depends(get_llm)):
    text = await llm.generate(req.messages)
    return ChatResponse(message=Message(role="assistant", content=text))


@app.post("/v1/chat/stream")
async def chat_stream(req: ChatRequest, llm: LLMClient = Depends(get_llm)):
    async def event_stream():
        async for token in llm.stream(req.messages):
            yield f"data: {json.dumps({'token': token})}\n\n"
        yield "data: [DONE]\n\n"

    return StreamingResponse(event_stream(), media_type="text/event-stream")
```

**`scripts/try_llm.py`** (task 4: try the chosen model without the API)

```python
import asyncio

from backbone.core.schemas import Message
from backbone.llm.factory import build_llm


async def main():
    llm = build_llm()  # provider chosen by LLM_PROVIDER in .env
    print(await llm.generate([Message(role="user", content="Say hello in one sentence.")]))
    async for token in llm.stream([Message(role="user", content="Count to five.")]):
        print(token, end="", flush=True)
    print()


asyncio.run(main())
```

**`tests/test_chat.py`** (task 10 preview: a fake LLM, so tests need no key or model)

```python
from collections.abc import AsyncIterator

from fastapi.testclient import TestClient

from backbone import main
from backbone.core.schemas import Message
from backbone.llm.base import LLMClient


class FakeLLM(LLMClient):
    async def generate(self, messages: list[Message]) -> str:
        return "hello from fake"

    async def stream(self, messages: list[Message]) -> AsyncIterator[str]:
        for piece in ["hel", "lo"]:
            yield piece


# Replace the real LLM with the fake one for every request in these tests.
main.app.dependency_overrides[main.get_llm] = lambda: FakeLLM()
client = TestClient(main.app)
BODY = {"messages": [{"role": "user", "content": "hi"}]}


def test_healthz():
    assert client.get("/healthz").json() == {"status": "ok"}


def test_chat():
    r = client.post("/v1/chat", json=BODY)
    assert r.status_code == 200
    assert r.json()["message"]["content"] == "hello from fake"


def test_stream():
    r = client.post("/v1/chat/stream", json=BODY)
    assert r.status_code == 200
    assert '"token": "hel"' in r.text and "[DONE]" in r.text
```

**`tests/test_llm_selection.py`** (task 10 preview: flag selection and fallback)

```python
import asyncio
from collections.abc import AsyncIterator

import pytest

from backbone.config import settings
from backbone.core.schemas import Message
from backbone.llm import factory
from backbone.llm.base import LLMClient
from backbone.llm.fallback import FallbackClient
from backbone.llm.ollama import OllamaClient
from backbone.llm.openai_compat import OpenAICompatClient

MSGS = [Message(role="user", content="hi")]


class Down(LLMClient):
    async def generate(self, messages: list[Message]) -> str:
        raise RuntimeError("down")

    async def stream(self, messages: list[Message]) -> AsyncIterator[str]:
        raise RuntimeError("down")
        yield  # makes this an async generator


class Up(LLMClient):
    async def generate(self, messages: list[Message]) -> str:
        return "ok"

    async def stream(self, messages: list[Message]) -> AsyncIterator[str]:
        yield "o"
        yield "k"


async def collect(client: LLMClient) -> str:
    return "".join([t async for t in client.stream(MSGS)])


def test_unknown_provider():
    with pytest.raises(ValueError):
        factory.build_client("nope")


def test_missing_key(monkeypatch):
    monkeypatch.setattr(settings, "groq_api_key", None)
    with pytest.raises(ValueError):
        factory.build_client("groq")


def test_flag_selects_provider(monkeypatch):
    monkeypatch.setattr(settings, "llm_provider", "groq")
    monkeypatch.setattr(settings, "groq_api_key", "test-key")
    monkeypatch.setattr(settings, "llm_fallbacks", "")
    client = factory.build_llm()
    assert isinstance(client, OpenAICompatClient)
    assert client.base_url == "https://api.groq.com/openai/v1"


def test_ollama_added_as_fallback(monkeypatch):
    monkeypatch.setattr(settings, "llm_provider", "gemini")
    monkeypatch.setattr(settings, "gemini_api_key", "test-key")
    monkeypatch.setattr(settings, "llm_fallbacks", "ollama")
    client = factory.build_llm()
    assert isinstance(client, FallbackClient)
    assert isinstance(client.clients[1], OllamaClient)


def test_fallback_generate():
    assert asyncio.run(FallbackClient([Down(), Up()]).generate(MSGS)) == "ok"


def test_fallback_stream():
    assert asyncio.run(collect(FallbackClient([Down(), Up()]))) == "ok"


def test_all_down():
    with pytest.raises(RuntimeError):
        asyncio.run(FallbackClient([Down(), Down()]).generate(MSGS))
```

### 8.3 Run and check

```bash
PYTHONPATH=src python scripts/try_llm.py                 # chosen model answers from the command line
uvicorn backbone.main:app --reload --app-dir src         # start the API on port 8000
curl localhost:8000/healthz
curl -X POST localhost:8000/v1/chat -H "Content-Type: application/json" \
  -d '{"messages":[{"role":"user","content":"Hi"}]}'
curl -N -X POST localhost:8000/v1/chat/stream -H "Content-Type: application/json" \
  -d '{"messages":[{"role":"user","content":"Count to five"}]}'
pytest                                                   # runs without any key or model

# Switch the model by changing the flag (no code change), then restart the server:
LLM_PROVIDER=groq uvicorn backbone.main:app --app-dir src
LLM_PROVIDER=ollama LLM_FALLBACKS="" uvicorn backbone.main:app --app-dir src
```

If a provider returns an error such as 401, 403, 404, or 429, check in this order: key set, model name still available, endpoint URL, daily limit reached. The fallback chain writes a warning to the log for each provider that fails.

If `pytest` prints a deprecation warning about `httpx` and Starlette's test client, it is a warning from the libraries, not a failure. **VERIFY** the recommended fix in the current FastAPI/Starlette docs.

### 8.4 Python concepts in this code

| Concept | Where | One-line idea |
| --- | --- | --- |
| Type hints | Everywhere | Declare what each value is; FastAPI and Pydantic use them |
| Pydantic models and settings | `schemas.py`, `config.py` | Validate JSON and read environment variables |
| Abstract base class | `base.py` | Defines methods every provider must have |
| Factory function | `factory.py` | Picks the right class from a config value |
| `async` / `await` | `openai_compat.py`, `main.py` | Wait for the network without blocking the server |
| Async generator (`yield`) | `stream` methods | Produce the reply piece by piece |
| Server-sent events | `openai_compat.py`, `main.py` | Lines starting `data:` pushed to the browser |
| Dependency injection | `main.py` `Depends(get_llm)` | The route receives the LLM instead of building it, so tests can swap it |
| Caching with `lru_cache` | `get_llm` | Build the client once, on first use |
| Test double | `test_chat.py` | A fake LLM replaces the real one |

## 9. Phase 1 task tracker

Status key: ☐ not started, ◐ in progress, ☑ done. Hours are **APPROXIMATE** (about 20 to 30 in total).

| # | Task | Output | Status |
| --- | --- | --- | --- |
| 1 | Setup: virtual env, git, Docker Compose, free API keys (Gemini, plus Groq/OpenRouter as backups), Ollama as optional backup | Services running, keys in `.env` | ☐ |
| 2 | Hello FastAPI with `/healthz` and env config | Working server | ☐ |
| 3 | Normalized message schema | `schemas.py` | ☐ |
| 4 | `LLMClient` interface, OpenAI-compatible client, Ollama backup, factory with the `LLM_PROVIDER` flag, fallback chain, try-out script | First reply from a free hosted model; switch provider by flag | ☐ |
| 5 | Non-streaming `/v1/chat` | End-to-end reply | ☐ |
| 6 | Streaming `/v1/chat/stream` | Token-by-token reply | ☐ |
| 7 | API-key auth and tenant resolution | Tenant-aware requests | ☐ |
| 8 | Persist conversations, messages, usage events (migrations) | Postgres tables | ☐ |
| 9 | Minimal web widget consuming the stream | Browser chat | ☐ |
| 10 | Tests with the fake provider, extended to auth and storage | Passing suite | ☐ |

Tasks 1 to 6 have starter code above; tasks 7 to 10 get their code when you reach them.

## 10. Phase tracker and definitions of done

| Phase | Build | Done when | Status |
| --- | --- | --- | --- |
| 1 | Chat core, streaming, provider flag, tenant auth, storage, widget | Browser widget streams a reply from a free hosted model chosen by `LLM_PROVIDER`, falls back to another provider when the first fails, is authenticated by a tenant API key, and stores messages and usage per tenant | ☐ |
| 2 | Session and long-term memory | Bot uses earlier turns in a conversation, and recalls saved facts across conversations for the same end user | ☐ |
| 3 | RAG over the GitLab handbook | Answers handbook questions with the source chunks shown; retrieval is limited to the caller's tenant | ☐ |
| 4 | Single agent with tools and logged runs (Stage A), then flat department agents with a router (Stage B) | Stage A: at least 2 tools, every call in `agent_runs`. Stage B: router picks the correct agent on the test question set. Hierarchy (Stage C) waits until B is stable | ☐ |
| 5 | Text-to-SQL on Olist | Answers sample questions via a read-only database role; unsafe queries are rejected | ☐ |
| 6 | Slack/Teams and WhatsApp adapters | One question works through the widget, Slack, and WhatsApp (sandbox) | ☐ |
| 7 | Multi-tenancy hardening, metering, plans | Two tenants are isolated; per-tenant usage report works | ☐ |
| 8 | Guardrails, evals, tracing, CI/CD | Automated eval set runs in CI; traces visible; injection test cases blocked | ☐ |

Rough total at 10 to 20 hours per week: about 10 to 16 weeks (**APPROXIMATE**).

## 11. Working agreement (how we stay on the roadmap)

| Rule | Detail |
| --- | --- |
| One phase at a time | No starting phase N+1 until phase N meets its "done when" |
| Parking lot | New ideas go to the Parking Lot (section 12); they do not enter the current phase |
| No new framework early | LangGraph, LiteLLM and similar come only in the phase that names them |
| Build by hand first | Write the core piece yourself, then compare with the framework version |
| Session start | State the task number, the goal for this session, and the hours available |
| Session end | Update the tracker status, add a Session Log row, and write the next task |
| Weekly check | Compare hours spent with the 10 to 20 hour target; if a phase runs over by about 50 percent, cut scope rather than add hours |
| Provider gate | Never hard-code a provider or model name outside `factory.py`; re-check free limits before each phase |
| Data gate | Only sample or public data goes through free hosted LLMs |
| Licence gate | Before any public demo or sale, swap test data, move to a paid or commercially licensed LLM tier, and re-check licences (section 15) |
| Verify gate | Before relying on a library, free tier, or model, check its current docs |

## 12. Logs

**Session log**

| Date | Hours | Task(s) | Outcome | Next |
| --- | --- | --- | --- | --- |
|  |  |  |  | Task 1 |

**Decision log**

| Date | Decision | Reason |
| --- | --- | --- |
| 2026-12-12 | Python (FastAPI) core, $0 budget, test data GitLab handbook plus Olist | Free, fast to learn, covers RAG and SQL |
| 2026-12-12 | Separate `/v1/chat` and `/v1/chat/stream` | Easier to test and learn streaming separately |
| 2026-12-12 | Free hosted LLMs primary (default Gemini), Ollama as local backup, provider chosen by `LLM_PROVIDER` flag | Stronger models than local ones on this hardware; switching later is a config change |
| 2026-12-12 | One OpenAI-compatible client plus presets instead of one class per provider | Most free providers offer that endpoint style |
| 2026-12-13 | Multi-agent built in stages: single agent, flat department agents, then two-level hierarchy, then deeper only where needed | Lower LLM cost per question and easier testing; each stage must pass its check first |
| 2026-12-13 | Clients choose templates and simple rules; provider creates agents and approves any write-access tool | A badly configured agent can leak data or take wrong actions |

**Parking lot** (ideas for later, not for the current phase)

| Idea | Phase it might fit |
| --- | --- |
| Compare with LiteLLM or the `freelm` package for failover design | After Phase 1 |
| Per-tenant provider choice stored in the database | Phase 7 |

## 13. Multi-agent system (staged)

### 13.1 Stages

| Stage | Agent structure | When |
| --- | --- | --- |
| **A: Single agent** | One agent per tenant, with system prompt, tools, and data access. `parent_id` stays empty | Phases 1 to 5 (tools in Phase 4) |
| **B: Flat set** | Department agents side by side (Finance, Policy/HR, Project Manager per project, Sales/Support), with a router choosing one | Phase 4, after Stage A works |
| **C: Two levels** | Executive orchestrator, then department agents | After Stage B is stable |
| **D: Deeper levels** | Head agents with sub-agents, only where a department needs them | Phase 7 or later |

Each stage must pass its own check before the next starts. Stages C and D are config changes (data in `agents.parent_id`), not rewrites.

### 13.2 Example department agents

| Department agent | Does | Uses |
| --- | --- | --- |
| Finance | Answers spend and revenue questions, flags budget overruns, drafts expense summaries | Text-to-SQL on finance data, RAG over finance policy |
| Policy/HR | Answers policy questions, routes exceptions to a human | RAG over handbook and policy documents |
| Project Manager (one per project) | Tracks status, blockers, deadlines; drafts updates | Tool calls to project tools (e.g. Jira, Trello), memory per project |
| Sales/Support | Answers order and customer questions | SQL on Olist (test), RAG, tools |
| Router | Picks the department agent (or up to 2) for each question | Structured output from one LLM call |

### 13.3 Routing

1. One LLM call returns a department ID as structured output.
2. If the router is unsure, the bot asks the user a clarifying question.
3. A question may call at most 2 agents, followed by one merge call.
4. Limits: maximum 3 hops, a timeout per call, one retry, then a plain "cannot answer" message.

### 13.4 Permissions, escalation and audit

- **Permissions are enforced in code**, never only in the prompt: each agent's `tool_allowlist` and `data_sources` are checked before every call. Tenant isolation is enforced by `tenant_id` on every query.
- **Escalation:** actions above a threshold (set in config) create a row in `approvals` and wait for a human. The agent reports that it is waiting.
- **Audit trail:** every run is saved in `agent_runs` with agent, input, output, tools used, tokens, and latency. The same rows feed usage metering in Phase 7.

### 13.5 Client access model

| Who | Can do |
| --- | --- |
| Provider (you) | Create agents, write system prompts, approve tools with write access, set escalation thresholds |
| CEO / client | Pick from approved agent templates, connect their own data, set simple rules (e.g. "Finance agent cannot send emails"), view the agent tree and audit log |
| CEO / client | Cannot edit raw system prompts or add new write-access tools in Stage A to C |

Client self-service creation of agents is a later feature, after permissions and approvals are proven.

### 13.6 Memory

Memory is shared per conversation to start. Per-project and per-user memory come later, in Phase 2 and Phase 7.

### 13.7 Hierarchy (Stage C and later)

```
CEO (human)
 └─ Executive Orchestrator Agent
     ├─ Finance Head Agent
     │   ├─ Accounts Payable Agent
     │   └─ Budget Tracking Agent
     ├─ Policy/HR Head Agent
     │   └─ Leave & Policy Q&A Agent
     └─ Projects Head Agent
         ├─ Project Manager Agent: Project A
         └─ Project Manager Agent: Project B
```

Each node has an owner (accountable human), a scope, data access, a parent, and an escalation rule.

### 13.8 Agentic AI principles checklist

Design-level coverage. Each item is a requirement to build and test, not a guarantee. Items marked **Stage** are needed before that stage goes live.

| # | Principle | How the design meets it | Stage |
| --- | --- | --- | --- |
| 1 | Least privilege | Each agent has a tool allowlist and data scope, checked in code | A |
| 2 | Read-only by default | Agents start read-only; write tools are off until approved for that tenant | A |
| 3 | Human approval for risky actions | Actions above a config threshold create an `approvals` row and wait | A |
| 4 | Reversibility | Writes go through a draft or dry-run step first; a compensating action is defined for each write tool | A |
| 5 | Bounded autonomy | Limits per run: max hops, max tool calls, max tokens, timeout, one retry | A |
| 6 | Kill switch | Three levels: per agent, per tenant, and global, checked before every call | A |
| 7 | Deterministic control | Known requests use fixed rules before any LLM call; tool arguments and outputs are validated against a schema | A |
| 8 | Untrusted content | Retrieved documents, emails, and tool outputs are data, never instructions; the agent cannot change its own permissions | A |
| 9 | Egress control | Agents may call only allowlisted domains and tools; no arbitrary URLs | A |
| 10 | Secrets handling | Tool credentials are encrypted, scoped per tenant, and never placed in prompts or logs | A |
| 11 | Idempotency | Every write carries an idempotency key, so a retry cannot duplicate a payment or email | A |
| 12 | Grounded answers | Answers must cite retrieved sources; if retrieval is empty, the agent says it does not know | A |
| 13 | Transparency | The user sees which agent answered and the sources used | A |
| 14 | Graceful failure | On error or limit breach, the run stops with a clear message and no partial writes | A |
| 15 | Typed agent contract | Agent-to-agent messages follow a fixed JSON schema | C |
| 16 | Permission-aware merge | The merge step can only use content the end user is allowed to see from each source agent | B |
| 17 | Deterministic routing check | Router output is validated; unknown department IDs are rejected and trigger a clarifying question | B |
| 18 | Evaluation before trust | Router and answer test sets with pass thresholds; a stage cannot start until the previous one meets them | B |
| 19 | Regression testing | Test sets re-run after every prompt, model, or tool change | B |
| 20 | Observability | Trace for each run; failed run defined as error, limit breach, or ungrounded answer | A |
| 21 | Reproducibility | `agent_runs` stores model, model version, prompt version, temperature, and tool versions | A |
| 22 | Cost control | Per-tenant monthly budget, per-run token cap, and a stop rule when the free quota is exhausted | A |
| 23 | Privacy | PII redacted in logs; retention period set per tenant; client data never sent to a provider that trains on it | A |
| 24 | Ownership and accountability | Every agent has a named human owner who receives its escalations | A |
| 25 | Model fallback safety | A fallback model must pass the same tests before it can take over | B |
| 26 | Human oversight review | Owners review a sample of runs each week; the review is logged | 7 |
| 27 | Incident response | Runbook for a bad agent: disable it, review its `agent_runs`, notify the owner | 7 |
| 28 | Compliance review | Legal and data-protection review before real customer data (see section 15) | Before sale |

**Known limits of this design:** no proof of safety, prompt injection is reduced but not eliminated, and LLM output is never fully predictable. Items 7, 8, and 18 need the most testing.

## 14. Test questions for the CEO scenario

| Question | Tests |
| --- | --- |
| "What is our remote work policy?" | RAG |
| "Which product categories have the lowest review scores?" | Text-to-SQL |
| "Which sellers have late deliveries, and what does policy say about penalties?" | Routing: SQL plus RAG |
| "Email the top 5 late sellers a warning" | Tool action with approval |
| "Remember I only care about the Southeast region" | User memory |

## 15. Risks and VERIFY list

| Item | Why |
| --- | --- |
| Free-tier data use | Several free tiers may log or train on prompts; use sample data only |
| Free-tier commercial terms | Some tiers are non-commercial or trial-only (e.g. Cohere trial, NVIDIA NIM); confirm before selling anything |
| Free-tier volatility | Limits, models, and even free access change without notice; keep fallbacks and re-check often |
| Agent cost per question | Each routed question costs at least 2 LLM calls (route, answer), 3 or more with a merge; small free daily caps run out fast |
| Routing accuracy | Unvalidated; test the router on real mistakes before trusting it |
| Agent test data | GitLab covers the Policy agent and Olist covers Sales/Orders; Finance and Project Manager agents need synthetic data or mock tools |
| Preset model names and URLs | Taken from community lists and docs; confirm each with your own key |
| Gemini regional terms | Terms reportedly require paid services when serving end users in EEA/CH/UK |
| Groq limit change | One source claims a cap drop on 14 December 2026; check your console |
| GitLab handbook licence | A 2016 post says it is under a Creative Commons licence; confirm current terms before commercial use |
| Olist licence | Kaggle lists CC BY-NC-SA 4.0 (non-commercial); do not ship it in a monetised product |
| Local model sizes on 18 GB | Confirm memory needs in the Ollama model library |
| Docker image tags | `pgvector/pgvector:pg16` and `redis:7` were not tested here |
| Library versions | Pinned by `pip freeze`; recheck docs when upgrading |
| Before monetising | Swap test data for synthetic or permissively licensed data, and move to a paid or commercially licensed LLM tier |