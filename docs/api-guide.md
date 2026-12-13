# HTTP API Guide

How to start the backbone server and call the chat endpoints with `curl`.

The server is `src/backbone/main.py`. It exposes:

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/healthz` | Liveness check; never calls an LLM |
| `POST` | `/v1/chat` | One complete assistant reply |
| `POST` | `/v1/chat/stream` | The same reply as Server-Sent Events (SSE) |

Provider credentials are read by the app from the environment or a local `.env` at
runtime. Create that file by hand; never commit it or paste its contents into a chat.

---

## 1. Start the server

From the repository root:

```bash
source .venv/bin/activate
uvicorn backbone.main:app --app-dir src --port 8000
```

Use a different port if `8000` is busy:

```bash
uvicorn backbone.main:app --app-dir src --port 8001
```

`get_llm()` is lazy, so the server starts and `/healthz` works before any provider key is
needed. The first chat request builds the provider client and loads the settings.

Health check:

```bash
curl -s http://localhost:8000/healthz
```

Expected:

```json
{"status":"ok"}
```

Interactive docs are at <http://localhost:8000/docs>.

---

## 2. Non-streaming chat

```bash
curl -s -X POST http://localhost:8000/v1/chat \
  -H "Content-Type: application/json" \
  -d '{"messages":[{"role":"user","content":"Say hello in one sentence."}]}'
```

Expected response shape:

```json
{"message":{"role":"assistant","content":"Hello! How can I help you today?"}}
```

Show the HTTP status as well:

```bash
curl -s -w "\nHTTP %{http_code}\n" -X POST http://localhost:8000/v1/chat \
  -H "Content-Type: application/json" \
  -d '{"messages":[{"role":"user","content":"Say hello in one sentence."}]}'
```

---

## 3. Streaming chat

`-N` disables curl's output buffering so each event is printed as it arrives:

```bash
curl -N -X POST http://localhost:8000/v1/chat/stream \
  -H "Content-Type: application/json" \
  -d '{"messages":[{"role":"user","content":"Count to five."}]}'
```

Expected output shape:

```text
data: {"token": "One"}

data: {"token": ", two"}

data: {"token": ", three"}

data: {"token": ", four"}

data: {"token": ", five"}

data: {"token": "."}

data: [DONE]

```

Each token is one SSE event. The blank line after each `data:` line marks the end of that
event. `data: [DONE]` is the application's end marker, not JSON.

If you see everything at once instead of token by token, check that you used `-N`. If the
reply is empty, check the provider key and model in the troubleshooting section of
[`testing-guide.md`](testing-guide.md#live-provider-failures-401-403-404-429).

---

## 4. Validation examples

Unsupported role:

```bash
curl -s -o /dev/null -w "%{http_code}\n" -X POST http://localhost:8000/v1/chat \
  -H "Content-Type: application/json" \
  -d '{"messages":[{"role":"robot","content":"hi"}]}'
```

Missing `messages`:

```bash
curl -s -o /dev/null -w "%{http_code}\n" -X POST http://localhost:8000/v1/chat \
  -H "Content-Type: application/json" \
  -d '{}'
```

Both should return `422`. Run them with a valid provider configured: FastAPI may build the
`get_llm` dependency before returning the validation response, so a missing key can surface
as a server error instead of `422`.

---

## 5. What the server does with the request

1. FastAPI parses the JSON body into `ChatRequest`.
2. Pydantic validates every message role against `Literal["system", "user", "assistant"]`.
3. `Depends(get_llm)` supplies the configured provider client.
4. `/v1/chat` awaits `llm.generate(...)` and returns one `ChatResponse`.
5. `/v1/chat/stream` iterates over `llm.stream(...)` and wraps each token as an SSE event.

See [`python-concept-guide.md`](python-concept-guide.md#server-sent-events-sse-and-data-lines)
for what the `data:` prefix and blank lines mean.
