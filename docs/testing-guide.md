# Testing the Backbone — How to Check the Existing Implementation

What this is: every way to verify the Phase 1 backbone in `src/backbone/` actually works,
from the offline unit suite to a live provider and a running HTTP API.
Why it exists: the tracker in `docs/Chatbot Backbone_ Architecture, Build Spec and Tracker.md`
lists "passing suite" as a definition of done, so this page is the concrete checklist behind it.

Scope: `src/backbone/` (FastAPI app, Pydantic schemas, config, provider factory, fallback
chain, OpenAI-compatible client, optional Ollama client) and `scripts/try_llm.py`.
`sample/` is a separate reference implementation — see [section 9](#9-the-sample-reference-implementation).

Last verified: 2026-12-13, Python 3.13, `59 passed, 1 warning` in about 0.3 s.

---

## 1. The short version

| Goal | Command | Needs a key? | Needs network? |
| --- | --- | --- | --- |
| Run the whole test suite | `pytest` | No | No |
| Run one test file | `pytest tests/test_factory.py` | No | No |
| Run one test | `pytest tests/test_factory.py::test_missing_provider_key_raises` | No | No |
| List tests without running | `pytest --collect-only -q` | No | No |
| Try the chosen provider once | `PYTHONPATH=src python scripts/try_llm.py` | Yes | Yes |
| Smoke-test the API | `uvicorn backbone.main:app --app-dir src` then `curl localhost:8000/healthz` | No | No |
| Test a real chat reply | `curl` to `/v1/chat` | Yes | Yes |

Rule of thumb: **if it says "test", it is offline; if it says "try", it is live.**

---

## 2. One-time setup

```bash
cd hi-pepper
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Then create your local `.env` **by hand** from `.env.example` and add your own free-tier keys.
`.env` is private: it is gitignored, and coding agents are instructed (and in OpenCode,
technically blocked) from reading it. `.env.example` is the safe, fake-valued contract —
every variable you need is documented there.

`pytest` needs no `.env` at all. The live checks in sections 5 and 6 do.

Why the tests work without `PYTHONPATH`: `pyproject.toml` sets
`[tool.pytest.ini_options] pythonpath = ["src"]`, so pytest adds `src/` to `sys.path`
automatically. `scripts/try_llm.py` is a plain script, not a test, so it does need
`PYTHONPATH=src`.

---

## 3. Run the offline test suite

```bash
pytest            # or: .venv/bin/python -m pytest
```

Expected tail:

```
59 passed, 1 warning in 0.33s
```

Useful flags while debugging:

```bash
pytest -x                 # stop at the first failure
pytest -v                 # one line per test
pytest -k fallback        # only tests whose name matches "fallback"
pytest -s                 # show print() output
pytest --collect-only -q  # list everything that would run
```

### What each file locks down

| File | Tests | Covers | What would break without it |
| --- | --- | --- | --- |
| `tests/test_schemas.py` | 7 | `Message`, `ChatRequest`, `ChatResponse` | A bad `role` or missing field would reach providers instead of returning 422 |
| `tests/test_config.py` | 6 | `Settings` defaults, env overrides, `.env` fallback, `get_settings()` caching | Provider flag drift; accidental Ollama default; cached settings that cannot be reset |
| `tests/test_factory.py` | 17 | Provider presets, key validation, model override, `custom`, lazy Ollama, fallback assembly | The `LLM_PROVIDER` gate silently picking the wrong client or ignoring a missing key |
| `tests/test_fallback.py` | 6 | Try-in-order, fail over only before the first token, all-down error | A half-streamed reply from two different models |
| `tests/test_openai_compat.py` | 8 | Request shape, bearer auth, SSE parsing, malformed chunks, HTTP errors | Payload/endpoint drift with providers; crashes on keep-alive lines |
| `tests/test_ollama.py` | 8 | Native `/api/chat`, NDJSON streaming, missing content, HTTP errors | The optional client breaking when Ollama is absent or misbehaving |
| `tests/test_chat.py` | 7 | `/healthz`, `/v1/chat`, validation 422s, SSE `/v1/chat/stream`, `get_llm` caching | The HTTP contract the widget and future channels depend on |

### Why the suite never needs a key or a network

Four techniques, all visible in the test files:

1. **Fake settings.** `test_config.py` passes `Settings(_env_file=None)` and deletes `LLM_*`
   variables with `monkeypatch.delenv`, so the maintainer's real `.env` is never read.
2. **Fake LLM.** `test_chat.py` overrides the FastAPI dependency:
   `app.dependency_overrides[main.get_llm] = lambda: FakeLLM()`. The routes get a stub, so
   `Depends(get_llm)` — and therefore `build_llm()` — is never called.
3. **Fake transport.** `test_openai_compat.py` and `test_ollama.py` build clients with
   `transport=httpx.MockTransport(handler)`, a function that returns canned responses. The
   client code runs for real; only the socket is replaced.
4. **Monkeypatched modules.** `test_factory.py` swaps `factory.get_settings` for a
   `SimpleNamespace`, so provider selection is tested without touching the environment.

This is why `pytest` is safe to run on any machine, offline, with no keys, and why it never
spends tokens.

### The one warning

```
StarletteDeprecationWarning: Using `httpx` with `starlette.testclient` is deprecated;
install `httpx2` instead.
```

It comes from Starlette's test client, not from this code, and it is not a failure. **VERIFY**
the current recommendation in the FastAPI/Starlette docs before changing dependencies for it.

---

## 4. Smoke-test the API without a provider key

`/healthz` answers before any provider is built, so this needs no key and no network.

```bash
uvicorn backbone.main:app --app-dir src --port 8000
# in another terminal:
curl -s localhost:8000/healthz
curl -s -o /dev/null -w "%{http_code}\n" localhost:8000/openapi.json
curl -s -o /dev/null -w "%{http_code}\n" localhost:8000/docs
```

Expected:

```
{"status":"ok"}
200
200
```

Interactive API docs: <http://localhost:8000/docs>. Reload while editing:
add `--reload`.

Note: `get_llm()` is built lazily on the first chat request, so starting the server and
hitting `/healthz` never reads `.env`. The first `/v1/chat` call is what loads settings and
builds clients.

---

## 5. Test a live provider from the command line

👉 Start here before blaming the API — this removes FastAPI from the picture.

```bash
source .venv/bin/activate
PYTHONPATH=src python scripts/try_llm.py
```

It prints one full reply, then a streamed reply:

```
Hello! It's nice to meet you.
--- stream ---
One, two, three, four, five.
```

👉 Switch provider without touching code — the flag, not the code:

```bash
LLM_PROVIDER=groq PYTHONPATH=src python scripts/try_llm.py
LLM_PROVIDER=openrouter PYTHONPATH=src python scripts/try_llm.py
```

An environment variable set in the shell wins over the same name in `.env`, so a one-off
test never requires an edit.

---

## 6. Test the HTTP API end to end

See [`api-guide.md`](api-guide.md) for the copy-paste server and `curl` walkthrough, including
SSE output. The short version:

```bash
uvicorn backbone.main:app --app-dir src --port 8000
```

Non-streaming reply:

```bash
curl -s -X POST localhost:8000/v1/chat \
  -H "Content-Type: application/json" \
  -d '{"messages":[{"role":"user","content":"Say hello in one sentence."}]}'
```

Expected shape:

```json
{"message":{"role":"assistant","content":"Hello! How can I help you today?"}}
```

Streaming reply (`-N` disables curl buffering so tokens appear as they arrive):

```bash
curl -N -X POST localhost:8000/v1/chat/stream \
  -H "Content-Type: application/json" \
  -d '{"messages":[{"role":"user","content":"Count to five."}]}'
```

Expected shape, one event per token, then a terminator:

```
data: {"token": "One"}
data: {"token": ", two"}
...
data: [DONE]
```

Validation checks (no key needed for the *shape* of these, but the route still builds the
client first, so run them with a valid `.env`):

```bash
# unknown role -> 422
curl -s -o /dev/null -w "%{http_code}\n" -X POST localhost:8000/v1/chat \
  -H "Content-Type: application/json" -d '{"messages":[{"role":"tool","content":"hi"}]}'

# missing messages -> 422
curl -s -o /dev/null -w "%{http_code}\n" -X POST localhost:8000/v1/chat \
  -H "Content-Type: application/json" -d '{}'
```

Expected: `422` and `422`.

### Manual check matrix

| Check | Expected result |
| --- | --- |
| `GET /healthz` | `{"status":"ok"}` with no key configured |
| `POST /v1/chat` valid body | 200, assistant message |
| `POST /v1/chat` with `role: "tool"` | 422 validation error, no provider call |
| `POST /v1/chat/stream` | `data: {"token": ...}` lines then `data: [DONE]` |
| Stream with a provider that dies mid-reply | stream aborts; **no** silent second provider |
| `LLM_PROVIDER` switched, server restarted | different model answers; no code changed |
| Primary provider key removed | fallback list is tried; warning logged per skip |
| All providers down | 500 with `All LLM providers failed` in the log |

When a provider returns 401, 403, 404, or 429, work through the ordered checklist in
[Live provider failures](#live-provider-failures-401-403-404-429) under section 10. Free
model names change often — see the `VERIFY` comments in `src/backbone/llm/factory.py`.

---

## 7. Optional services (not used by Phase 1 code yet)

`docker-compose.yml` defines Postgres (pgvector) and Redis for the storage work in tasks 8+.
Nothing in `src/backbone/` connects to them yet, and no test needs them.

```bash
docker compose up -d
docker compose ps          # both services "running"
docker compose down        # stop (add -v to drop the pgdata volume)
```

If Docker is not running or not installed, skip this section — it changes nothing about the
test results above.

---

## 8. What these checks do **not** prove

Be explicit about the gap; these are not covered yet:

- **No real provider contract test.** `httpx.MockTransport` proves the code sends the right
  shape, not that a provider still accepts it. Only section 5/6 verify that.
- **Free-tier model names are unverified assumptions.** `gemini-3.5-flash-lite`,
  `openai/gpt-oss-120b`, and `google/gemma-4-31b-it:free` are marked `VERIFY` in
  `factory.py`; re-check each console.
- **No package install.** There is no build backend in `pyproject.toml`; tests rely on
  pytest's `pythonpath`. `pip install -e .` will not work today.
- **No auth, no tenancy, no persistence.** Tasks 7-8 of the tracker are not implemented, so
  there is nothing to test there yet.
- **No load, latency, or concurrency testing.** `uvicorn` defaults only.
- **No linting or type checking** is configured. `pytest` is currently the only gate.

---

## 9. The `sample/` reference implementation

`sample/` is the Company Research Agent that `AGENTS.md` points at for structure and style.
It is a separate app with its own `sample/requirements.txt` (Langfuse, LangChain,
LangGraph, `langchain-google-genai`, Tavily) and **no test suite**.

It is not part of the `pytest` run and is gitignored for new files, so treat it as
read-only reference material. If you want to run it, use a separate environment so its
looser dependency pins do not disturb the backbone's:

```bash
python3 -m venv .venv-sample
source .venv-sample/bin/activate
pip install -r sample/requirements.txt
cd sample && python main.py
```

It needs `GEMINI_API_KEY`, `TAVILY_API_KEY`, and Langfuse credentials. `sample/main.py`
calls `load_dotenv()` with no path, so it reads `.env` from the directory it is launched
from — `sample/.env` when you `cd sample` first. Provide the keys by exporting them in the
shell or by creating that file **by hand**; never by having an agent read the root `.env`.

---

## 10. Troubleshooting

### Live provider failures (401, 403, 404, 429)

Run the live check first:

```bash
LLM_PROVIDER=gemini PYTHONPATH=src python scripts/try_llm.py
```

The script makes **two** calls — one normal reply, then one streamed reply — so a quota error
can appear after the first line succeeds. Check the failure in this order.

#### 1. Is the key set?

This prints only `set` or `missing`, never the key itself:

```bash
PYTHONPATH=src python - <<'PY'
from backbone.config import get_settings

s = get_settings()
print("GEMINI_API_KEY:", "set" if s.gemini_api_key else "missing")
print("provider:", s.llm_provider)
print("model:", s.llm_model or "preset default")
print("fallbacks:", s.llm_fallbacks)
PY
```

- `missing` — add `GEMINI_API_KEY` to `.env` by hand, or export it for one run.
- `set` but still `401` — regenerate the key in AI Studio and replace it. Check for quotes,
  spaces, or a copied newline.
- `provider` must be `gemini`; a different value means `LLM_PROVIDER` is overriding your
  expectation.

#### 2. Is the model name still available?

```bash
PYTHONPATH=src python -c "from backbone.llm.factory import PRESETS; print(PRESETS['gemini'])"
```

This prints the endpoint and default model, still without the key. If the model was retired,
override it with one currently listed in AI Studio:

```bash
LLM_PROVIDER=gemini LLM_MODEL=<current-model-id> PYTHONPATH=src python scripts/try_llm.py
```

#### 3. Is the endpoint correct?

The Gemini preset should use:

```text
https://generativelanguage.googleapis.com/v1beta/openai
```

If the printed value differs, fix the preset in `factory.py` or use the `custom` provider
with `LLM_BASE_URL`.

#### 4. Has the quota been reached?

Check your quota in Google AI Studio's console. Free tiers have per-minute and per-day caps.
Wait for the reset, reduce calls, or switch provider.

#### Status-specific fixes

| Status | Usually means | Fix |
| --- | --- | --- |
| **401 Unauthorized** | Key missing, wrong, revoked, or from a different provider | Recheck `GEMINI_API_KEY`; regenerate it; confirm `LLM_PROVIDER=gemini` |
| **403 Forbidden** | Key is valid but access is blocked: API not enabled, project restriction, region/terms, or billing requirement | Enable the Gemini API in the Google Cloud project tied to the key; check AI Studio terms for your region |
| **404 Not Found** | Model ID retired or renamed, or wrong endpoint/model combination | Set `LLM_MODEL` to a current model from AI Studio; verify the preset URL |
| **429 Too Many Requests** | Free-tier requests-per-minute or requests-per-day quota exhausted | Wait for the reset, reduce calls, or switch provider with `LLM_PROVIDER=groq` / `openrouter` |

#### Does the fallback chain still work?

```bash
LLM_PROVIDER=gemini LLM_FALLBACKS=groq,openrouter PYTHONPATH=src python scripts/try_llm.py
```

The fallback client logs a warning for each provider that fails. Every fallback provider needs
its own key. If all fail, it raises `RuntimeError: All LLM providers failed`.

### Other common errors

| Symptom | Likely cause | Fix |
| --- | --- | --- |
| `ModuleNotFoundError: No module named 'backbone'` | pytest run outside the repo root, or `pyproject.toml` missing | `cd` to the repo root; check `[tool.pytest.ini_options] pythonpath` |
| `ModuleNotFoundError` in `scripts/try_llm.py` | missing `PYTHONPATH=src` | prefix the command with `PYTHONPATH=src` |
| `Set GEMINI_API_KEY to use provider 'gemini'` | key not in env or `.env` | add it to `.env` by hand, or export it for one run |
| `All LLM providers failed` | every provider rejected the request | run section 5 and read the per-provider warnings |
| `405` on `/v1/chat` | plain `GET` against a `POST` route | add `-X POST` |
| Shell command refused because it mentions `.env` | OpenCode deny rule from `opencode.json` | read `.env.example` with the editor/read tool instead; only the maintainer handles `.env` |
| `docker compose` fails | Docker not running | start Docker Desktop, or skip; tests do not need it |
