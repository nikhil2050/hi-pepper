# LangChain @tool functions that agents can call.
# Each tool is a plain Python function decorated with @tool.
# LangGraph/LangChain handles tool routing automatically.

from langchain_core.tools import tool
from tavily import TavilyClient
from config import MAX_SEARCH_RESULTS
import os

tavily = TavilyClient(api_key=os.getenv("TAVILY_API_KEY"))


@tool
def search_company(query: str) -> str:
    """
    Search the web for information about a company.
    Use this for recent news, funding, products, and leadership.
    Returns raw text snippets from search results.
    """
    results = tavily.search(
        query=query,
        max_results=MAX_SEARCH_RESULTS,
        search_depth="basic"          # "basic" is free; "advanced" costs more quota
    )
    # Concatenate all result snippets into one string for the LLM to process
    snippets = [r.get("content", "") for r in results.get("results", [])]
    return "\n\n".join(snippets) if snippets else "No results found."


@tool
def get_company_summary(company_name: str) -> str:
    """
    Get a brief factual summary about a company.
    Use this for overview, founding year, headquarters, and industry.
    """
    results = tavily.search(
        query=f"{company_name} company overview founding year headquarters",
        max_results=2,
        search_depth="basic"
    )
    # Concatenate all result snippets into one string for the LLM to process
    snippets = [r.get("content", "") for r in results.get("results", [])]
    return "\n\n".join(snippets) if snippets else "No summary found."


# List of all tools — passed to agents that need them
ALL_TOOLS = [search_company, get_company_summary]
