# Python Concept Guide

Short explanations of Python and library concepts used in `src/backbone/`.
Each entry states what the concept is and why this project uses it.

## Settings

**What:** `Settings` is a Pydantic `BaseSettings` class. Each field's name maps to
an environment variable, so `llm_provider` reads `LLM_PROVIDER` and `gemini_api_key`
reads `GEMINI_API_KEY`.

**Why here:** it turns environment variables and `.env` values into one typed
configuration object, validated once instead of parsed as raw strings throughout
the app. `get_settings()` caches that object so it is built only once.

## Depends

**What:** `Depends` is FastAPI's dependency injection marker. In
`llm: LLMClient = Depends(get_llm)`, FastAPI calls `get_llm()` and passes its
return value into the route.

**Why here:** routes receive the LLM client instead of constructing it, so tests
can override `get_llm` with a fake and run without API keys or network access.

## Pydantic

**What:** Pydantic is a data-validation library. You declare a class with typed
fields, and Pydantic checks and converts the input when the object is created.

**Why here:** FastAPI uses Pydantic models to validate request JSON. A bad
payload raises `ValidationError` before the route runs, so handlers receive
clean, typed objects instead of raw dictionaries.

## Literal

**What:** `Literal` is a type hint that allows only a fixed set of values, for
example `Literal["system", "user", "assistant"]`.

**Why here:** it rejects unsupported roles such as `"robot"` at validation time,
so the rest of the code never has to guard against arbitrary role strings.
