# Research Agent: takes a company name, calls search tools, returns raw facts.
# This is a LangChain ReAct agent using Gemini + Tavily tools.
# Langfuse traces this via the CallbackHandler — no manual span code needed here.

from langchain_google_genai import ChatGoogleGenerativeAI

# OLD — broken in LangChain 1.x
# from langchain.agents import create_react_agent, AgentExecutor
# from langchain_core.prompts import PromptTemplate

# NEW — LangChain 1.x / LangGraph 1.x correct
from langchain.agents import create_agent     # LangChain 1.0 canonical entry point
from langchain_google_genai import ChatGoogleGenerativeAI
from langfuse.langchain import CallbackHandler
from tools import ALL_TOOLS
from config import GEMINI_MODEL

from langfuse.langchain import CallbackHandler       # SDK v4 LangChain integration
from tools import ALL_TOOLS
from config import GEMINI_MODEL


def run_research(company_name: str, langfuse_handler: CallbackHandler) -> str:
    """
    Runs the Research Agent using LangChain 1.x create_agent.
    create_agent replaces create_react_agent + AgentExecutor — no separate executor needed.
    It internally builds a LangGraph StateGraph, so it integrates cleanly with our graph.
    """
    llm = ChatGoogleGenerativeAI(
        model=GEMINI_MODEL,
        temperature=0.3,
        max_retries=2,
    )

    # create_agent = LangChain 1.0 replacement for create_react_agent + AgentExecutor
    # - handles the ReAct loop internally
    # - max_iterations equivalent is handled via recursion_limit in config
    agent = create_agent(
        model=llm,
        tools=ALL_TOOLS,
        system_prompt=(
            "You are a professional company researcher. "
            "Search for recent news, main products/services, funding, and market position. "
            "Be concise and factual."
        ),
    )

    result = agent.invoke(
        {"messages": [("user", f"Research this company: {company_name}")]},
        config={
            "callbacks": [langfuse_handler],
            "recursion_limit": 10,     # prevents infinite tool-call loops
        }
    )

    # create_agent returns {"messages": [...]} — extract last AI message content
    messages = result.get("messages", [])
    if messages:
        last_msg = messages[-1]
        # LangChain messages have a .content attribute
        return last_msg.content if hasattr(last_msg, "content") else str(last_msg)
    return "No research output generated."
