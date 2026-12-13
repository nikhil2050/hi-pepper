# GitHub Copilot instructions

Read and follow `AGENTS.md` at the repository root. It is the single source of truth for
this project's architecture, conventions, and LangChain / LangGraph / Langfuse usage.

Key expectations when suggesting code:
- Mirror the structure and style of `sample/`.
- Keep config centralized, tools in `tools.py`, guardrails in plain Python.
- Use LangChain LCEL chains or `create_agent`, LangGraph `StateGraph`, and Langfuse v4 tracing.
- Never hard-code provider/model names or API keys.

If guidance changes, edit `AGENTS.md`, not this file.
