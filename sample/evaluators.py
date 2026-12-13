# Custom + LLM-as-Judge Scores
# Evaluators run AFTER the pipeline and attach scores to the Langfuse trace.
# Three types demonstrated:
#   1. Numeric      — keyword relevance (your own Python logic)
#   2. Categorical  — quality classification
#   3. Boolean      — simulated user feedback
#
# LLM-as-Judge is configured in the Langfuse UI (see UI walkthrough in roadmap).
# Here we show how to run a simple LLM judge via Python for educational purposes.

from langfuse import get_client


def evaluate_relevance(company_name: str, report: str) -> float:
    """
    Numeric evaluator (0.0 – 1.0): keyword overlap between company name and report.
    Simple proxy — in production use embedding similarity instead.
    """
    keywords = set(company_name.lower().split())
    report_lower = report.lower()
    hits = sum(1 for w in keywords if w in report_lower)
    return round(hits / len(keywords), 2) if keywords else 0.0


def evaluate_report_quality(report: str) -> str:
    """
    Categorical evaluator: classifies report quality by length and section count.
    Returns "High", "Medium", or "Low".
    """
    word_count = len(report.split())
    section_count = report.count("##")       # number of markdown sections

    if word_count >= 200 and section_count >= 4:
        return "High"
    elif word_count >= 100:
        return "Medium"
    else:
        return "Low"


def attach_scores(trace_id: str, company_name: str, report: str):
    """
    Attaches all evaluation scores to a Langfuse trace by trace_id.
    Call this AFTER the pipeline completes and you have the trace_id.
    """
    langfuse = get_client()

    # Score 1: Numeric relevance
    relevance = evaluate_relevance(company_name, report)
    langfuse.create_score(
        trace_id=trace_id,
        name="relevance",
        value=relevance,
        data_type="NUMERIC",
        comment=f"Keyword overlap for '{company_name}'"
    )

    # Score 2: Categorical quality
    quality = evaluate_report_quality(report)
    langfuse.create_score(
        trace_id=trace_id,
        name="report_quality",
        value=quality,
        data_type="CATEGORICAL",
    )

    # Score 3: Boolean — simulated user feedback
    # In a real app: capture a thumbs-up/down from your API endpoint
    langfuse.create_score(
        trace_id=trace_id,
        name="user_feedback",
        value=True,
        data_type="BOOLEAN",
        comment="Simulated positive feedback for demo"
    )

    langfuse.flush()
    print(f"Scores attached — relevance={relevance}, quality={quality}")
