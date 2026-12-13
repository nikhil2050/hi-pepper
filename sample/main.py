# Run from terminal: python main.py
# Tests the full pipeline end-to-end with two companies.

from dotenv import load_dotenv
load_dotenv()   # loads .env BEFORE any langfuse or langchain imports

from orchestrator import run_research_pipeline


def main():
    test_cases = [
        {
            "company":    "NKS atotech",           # normal input — should succeed
            "user_id":    "user-nikhil-001",
            "session_id": "company-research-006",
        },
        # {
        #     "company":    "exploit malware",   # blocked by content filter guardrail
        #     "user_id":    "user-nikhil-001",
        #     "session_id": "company-research-002",
        # },
    ]

    for tc in test_cases:
        print(f"\n{'='*60}")
        print(f"Researching: {tc['company']}")
        print('='*60)

        result = run_research_pipeline(
            company_name=tc["company"],
            user_id=tc["user_id"],
            session_id=tc["session_id"],
        )

        print(result[:1000] if len(result) > 1000 else result)
        print(f"\n[Done. Check Langfuse UI → Traces for session: {tc['session_id']}]")


if __name__ == "__main__":
    main()
