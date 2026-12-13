# Report Agent: takes structured JSON dict → generates a Markdown report.
# Simple LLM chain — no tools needed.

from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser
from langfuse.langchain import CallbackHandler
from config import GEMINI_MODEL
import json


# NK: Why ChatPromptTemplate ?
REPORT_PROMPT = ChatPromptTemplate.from_messages([
    ("system", """
You are a professional business report writer.
Convert the structured company data into a clean, readable Markdown report.

Format:
# Company Research Report: [Company Name]

## Overview
[2-3 sentences]

## Products & Services
- bullet list

## Recent News
- bullet list

## Tech Signals
- bullet list

## Opportunities & Risks
| Opportunities | Risks |
|---|---|
| opp 1 | risk 1 |
| opp 2 | risk 2 |

## Summary
[1 paragraph closing summary]
"""),
    ("human", "Company data:\n{analysis_json}")
])


def run_report(analysis_data: dict, langfuse_handler: CallbackHandler) -> str:
    """
    Generates a Markdown report from structured analysis data.
    """
    llm = ChatGoogleGenerativeAI(
        model=GEMINI_MODEL,
        temperature=0.5,         # moderate creativity for readable prose
        max_retries=2,
    )

    chain = REPORT_PROMPT | llm | StrOutputParser()

    report = chain.invoke(
        {"analysis_json": json.dumps(analysis_data, indent=2)},
        config={"callbacks": [langfuse_handler]}
    )
    return report
