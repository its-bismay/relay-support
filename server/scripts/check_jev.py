"""Run a bounded synthetic Jev trial; never read the historical or evaluation CSVs."""
import argparse
import json
from pathlib import Path

from app.services.jev import JevClient, build_payload, parse_response
from app.services.triage_policy import MODEL, QUESTIONS

FIXTURES = Path(__file__).resolve().parents[1] / "tests" / "fixtures"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", choices=("initial", "followup"), default="followup")
    parser.add_argument("--limit", type=int, choices=range(1, 13), metavar="1-12")
    args = parser.parse_args()
    filename = "jev_smoke_cases.json" if args.suite == "initial" else "jev_followup_cases.json"
    cases = json.loads((FIXTURES / filename).read_text(encoding="utf-8"))[:args.limit]
    records = []
    with JevClient() as client:
        for case in cases:
            payload = build_payload(case["message"], case.get("context"))
            response = client.request(payload)
            result = parse_response(response)
            actual = {field: getattr(result, field) for field in ("intent", "urgency", "action")}
            record = {
                "case": case["name"], "state": payload["state"], "expected": case["expected"],
                "actual": actual, "result": result.model_dump(), "raw_response": response,
            }
            records.append(record)
            print(f"{case['name']}: {actual} expected {case['expected']}", flush=True)
            print("  " + "; ".join(result.reasons), flush=True)
            # Exact requests are reproducible from the shared model/questions and recorded state.
            (FIXTURES / f"jev_{args.suite}_latest_results.json").write_text(
                json.dumps({"model": MODEL, "questions": QUESTIONS, "cases": records}, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
    for field in ("intent", "urgency", "action"):
        correct = sum(record["actual"][field] == record["expected"][field] for record in records)
        print(f"Synthetic {field} agreement: {correct}/{len(records)}")
    print("Input tokens:", sum(record["result"]["input_tokens"] for record in records))


if __name__ == "__main__":
    main()
