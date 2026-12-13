# LangGraph StateGraph
# The orchestrator wires all three agents into a LangGraph StateGraph.
#
# Flow:
#   START → input_guardrails → research → analysis → report → output_guardrails → END
#
# LangGraph StateGraph:
#   - State: shared dict passed between all nodes
#   - Nodes: functions that read state, do work, return updated state
#   - Edges: define the execution order
#
# Langfuse SDK v4 tracing:
#   - Root span wraps the entire graph execution
#   - propagate_attributes sets session_id, user_id, tags, version on ALL child spans
#   - CallbackHandler auto-traces every LangChain agent/chain call inside nodes
#   - Events mark key decision points (guardrail pass, agent complete)
#   - Scores are attached after the graph finishes

from typing import TypedDict, Optional
from langgraph.graph import StateGraph, END
from langfuse import get_client, propagate_attributes
from langfuse.langchain import CallbackHandler

from agents.research_agent  import run_research
from agents.analysis_agent  import run_analysis
from agents.report_agent    import run_report
from guardrails             import run_input_guardrails, run_output_guardrails, GuardrailError
from evaluators             import attach_scores
from config                 import APP_VERSION


# ── 1. STATE DEFINITION ─────────────────────────────────────────────────────
# TypedDict defines the shape of state passed between all nodes.
# Every node receives the full state and returns a partial update dict.
# Flow reference:
#   START → input_guardrails → research → analysis → report → output_guardrails → END

class ResearchState(TypedDict):
    company_name:   str                # original user input
    clean_input:    Optional[str]      # after input guardrails
    research_raw:   Optional[str]      # output of Research Agent
    analysis_data:  Optional[dict]     # output of Analysis Agent (structured JSON)
    final_report:   Optional[str]      # output of Report Agent (Markdown)
    error:          Optional[str]      # set if any guardrail or agent fails
    trace_id:       Optional[str]      # Langfuse trace_id — for attaching scores later


# ── 2. NODE FUNCTIONS ────────────────────────────────────────────────────────
# Each node is a function: (state) → dict of updated state keys.
# Nodes do NOT return the full state — only the keys they changed.
# LangGraph merges the returned dict into the existing state automatically.

# Flow reference:
#   START → input_guardrails → research → analysis → report → output_guardrails → END

def node_input_guardrails(state: ResearchState) -> dict:
    """
    Node 1: Input Guardrails
    Validates and cleans user input before the agents run.
    If blocked, sets state["error"] so downstream nodes can skip.
    """
    langfuse = get_client()

    # Event: marks the guardrail check as a point-in-time marker in the trace
    langfuse.create_event(
        name="input-guardrail-check",
        metadata={"input": state["company_name"]}
    )

    try:
        clean = run_input_guardrails(state["company_name"])
        langfuse.create_event(
            name="input-guardrail-passed",
            metadata={"clean_input": clean}
        )
        return {"clean_input": clean, "error": None}
    except GuardrailError as e:
        langfuse.create_event(
            name="input-guardrail-blocked",
            metadata={"reason": str(e)}
        )
        return {"clean_input": None, "error": str(e)}


# Flow reference:
#   START → input_guardrails → research → analysis → report → output_guardrails → END
def node_research(state: ResearchState, langfuse_handler: CallbackHandler) -> dict:
    """
    Node 2: Research Agent
    Skips if a previous node set an error.
    """
    if state.get("error"):
        return {}   # skip — error already set

    langfuse = get_client()
    langfuse.create_event(name="research-agent-start")

    # run_research passes langfuse_handler so LangChain traces are nested
    # under the same root span that the orchestrator started
    raw = run_research(state["clean_input"], langfuse_handler)

    langfuse.create_event(
        name="research-agent-complete",
        metadata={"output_length": len(raw)}
    )
    return {"research_raw": raw}


# Flow reference:
#   START → input_guardrails → research → analysis → report → output_guardrails → END
def node_analysis(state: ResearchState, langfuse_handler: CallbackHandler) -> dict:
    """
    Node 3: Analysis Agent
    """
    if state.get("error") or not state.get("research_raw"):
        return {}

    langfuse = get_client()
    langfuse.create_event(name="analysis-agent-start")
    data = run_analysis(state["research_raw"], langfuse_handler)
    langfuse.create_event(
        name="analysis-agent-complete",
        metadata={"keys_extracted": list(data.keys())}
    )
    return {"analysis_data": data}

# Flow reference:
#   START → input_guardrails → research → analysis → report → output_guardrails → END
def node_report(state: ResearchState, langfuse_handler: CallbackHandler) -> dict:
    """
    Node 4: Report Agent
    """
    if state.get("error") or not state.get("analysis_data"):
        return {}

    langfuse = get_client()
    langfuse.create_event(name="report-agent-start")
    report = run_report(state["analysis_data"], langfuse_handler)
    langfuse.create_event(
        name="report-agent-complete",
        metadata={"report_length": len(report)}
    )
    return {"final_report": report}


# Flow reference:
#   START → input_guardrails → research → analysis → report → output_guardrails → END
def node_output_guardrails(state: ResearchState) -> dict:
    """
    Node 5: Output Guardrails
    Masks PII and validates the final report before returning to user.
    """
    if state.get("error") or not state.get("final_report"):
        return {}

    langfuse = get_client()
    langfuse.create_event(name="output-guardrail-check")

    try:
        safe_report = run_output_guardrails(state["final_report"])
        langfuse.create_event(name="output-guardrail-passed")
        return {"final_report": safe_report}
    except GuardrailError as e:
        langfuse.create_event(
            name="output-guardrail-blocked",
            metadata={"reason": str(e)}
        )
        return {"error": str(e), "final_report": None}


# ── 3. BUILD THE GRAPH ────────────────────────────────────────────────────────

def build_graph(langfuse_handler: CallbackHandler) -> StateGraph:
    """
    Builds and compiles the LangGraph StateGraph.
    langfuse_handler is passed in so all nodes share the same trace context.

    Graph edges (all sequential here — extend with conditional edges for branching):
    START → input_guardrails → research → analysis → report → output_guardrails → END
    """
    graph = StateGraph(ResearchState)

    # Flow reference:
    #   START → input_guardrails → research → analysis → report → output_guardrails → END

    # Add nodes
    # For nodes that need langfuse_handler, wrap them in a lambda to inject it
    graph.add_node("input_guardrails",   node_input_guardrails)
    graph.add_node("research",           lambda s: node_research(s, langfuse_handler))
    graph.add_node("analysis",           lambda s: node_analysis(s, langfuse_handler))
    graph.add_node("report",             lambda s: node_report(s, langfuse_handler))
    graph.add_node("output_guardrails",  node_output_guardrails)

    # Add edges (execution order)
    graph.set_entry_point("input_guardrails")
    graph.add_edge("input_guardrails",  "research")
    graph.add_edge("research",          "analysis")
    graph.add_edge("analysis",          "report")
    graph.add_edge("report",            "output_guardrails")
    graph.add_edge("output_guardrails", END)

    return graph.compile()


# ── 4. MAIN ORCHESTRATION FUNCTION ──────────────────────────────────────────

def run_research_pipeline(
    company_name:   str,
    user_id:        str = "anonymous",
    session_id:     str = "default-session",
) -> str:
    """
    Runs the full research pipeline for a given company name.
    Returns the final Markdown report or an error message.

    Langfuse instrumentation:
    - Root span: wraps the entire graph execution
    - propagate_attributes: stamps ALL child spans with session_id, user_id, tags, version
    - CallbackHandler: auto-traces every LangChain call inside the graph nodes
    - Events: key milestones captured by node functions above
    - Scores: attached after graph completes using trace_id
    """
    langfuse = get_client()
    langfuse_handler = CallbackHandler()   # one handler per pipeline run

    # Root Span: wraps the entire pipeline
    # as_type="span" because this is orchestration work, not an LLM call directly
    with langfuse.start_as_current_observation(
        as_type="span",
        name="company-research-pipeline",
        input={"company_name": company_name},
    ) as root_span:

        # propagate_attributes: ALL spans created inside this block — by any agent
        # or chain — automatically inherit these trace-level attributes
        with propagate_attributes(
            user_id=user_id,             # User concept: who triggered this run
            session_id=session_id,       # Session concept: groups related runs
            tags=["research", "agent", "demo"],   # Tags: for filtering in UI
            version=APP_VERSION,         # Version: track which app version ran
            trace_name="company-research-pipeline",
        ):
            # Build and run the LangGraph pipeline
            graph = build_graph(langfuse_handler)

            initial_state: ResearchState = {
                "company_name":  company_name,
                "clean_input":   None,
                "research_raw":  None,
                "analysis_data": None,
                "final_report":  None,
                "error":         None,
                "trace_id":      None,
            }

            final_state = graph.invoke(initial_state)

            # Determine output
            if final_state.get("error"):
                output = f"ERROR: {final_state['error']}"
                root_span.update(output={"error": final_state["error"]})
            else:
                output = final_state.get("final_report", "No report generated.")
                root_span.update(output={"report_preview": output[:200]})

            # Capture trace_id for attaching scores
            # In SDK v4, root_span.trace_id gives the Langfuse trace ID
            # VERIFY: check langfuse.com/docs if attribute name differs in your version
            trace_id = getattr(root_span, "trace_id", None)

    # Attach evaluation scores AFTER the span closes
    if trace_id and not final_state.get("error"):
        attach_scores(trace_id, company_name, output)

    langfuse.flush()   # always flush in scripts so buffered events are sent
    return output
