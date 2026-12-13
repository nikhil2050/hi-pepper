# Analysis Agent: takes raw research text, structures it into a JSON-like dict.
# Uses Gemini with structured output via a simple chain (no tools needed here).
# This is a chain, not a full agent — cleaner for structured extraction tasks.

from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_core.prompts import ChatPromptTemplate

# VERIFY this import works with langchain-core 1.8.1
from langchain_core.output_parsers import JsonOutputParser

from langfuse.langchain import CallbackHandler
from config import GEMINI_MODEL


# NK: Why ChatPromptTemplate ?
ANALYSIS_PROMPT = ChatPromptTemplate.from_messages([
    ("system", """
You are a business analyst. Extract and structure the following company research into JSON.

Return ONLY valid JSON with these exact keys:
{{
  "company_name": "string",
  "summary": "2-3 sentence overview",
  "products": ["list of main products/services"],
  "recent_news": ["list of 2-3 recent news items with dates(dd-MM-yyyy)"],
  "tech_signals": ["list of technologies or technical signals mentioned"],
  "opportunities": ["list of 2 business opportunities"],
  "risks": ["list of 2 potential risks"]
}}

Do NOT include any text outside the JSON.
"""),
    ("human", "Research data:\n{research_text}")
])


def run_analysis(research_text: str, langfuse_handler: CallbackHandler) -> dict:
    """
    Runs the Analysis Agent.
    Returns a structured dict. Falls back to raw dict if JSON parsing fails.
    """
    llm = ChatGoogleGenerativeAI(
        model=GEMINI_MODEL,
        temperature=0.1,         # near-zero for consistent structured output
        max_retries=2,
    )

    # Chain: prompt | llm | json_parser
    # JsonOutputParser auto-parses the LLM's JSON string into a Python dict
    chain = ANALYSIS_PROMPT | llm | JsonOutputParser()

    try:
        result = chain.invoke(
            {"research_text": research_text},
            config={"callbacks": [langfuse_handler]}
        )
        return result
    except Exception as e:
        # If JSON parsing fails, return a safe fallback dict
        return {
            "company_name": "Unknown",
            "summary": research_text[:300],
            "products": [],
            "recent_news": [],
            "tech_signals": [],
            "opportunities": [],
            "risks": [f"Analysis parsing failed: {str(e)}"]
        }
