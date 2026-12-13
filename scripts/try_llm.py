"""Try the selected provider from the command line (no API server needed).

Run: PYTHONPATH=src python scripts/try_llm.py
Beginner: requires a key in your environment or local .env, set by you.
"""

import asyncio

from backbone.core.schemas import Message
from backbone.llm.factory import build_llm


async def main():
    # Beginner: `build_llm()` reads LLM_PROVIDER and LLM_FALLBACKS and returns
    # either one client or a FallbackClient wrapping several.
    llm = build_llm()
    print(await llm.generate([Message(role="user", content="In one sentence say hello and say your LLM provider and the selected model.")]))
    print("--- stream ---")
    async for token in llm.stream([Message(role="user", content="Count to five.")]):
        print(token, end="", flush=True)
    print()


# Beginner: `asyncio.run` starts the event loop and runs one async function.
asyncio.run(main())
