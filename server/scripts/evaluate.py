"""Evaluate the 50 human-verified held-out cases using the live support graph."""
import argparse
from collections import Counter
import csv
import hashlib
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from math import isfinite

from sqlalchemy import select

from app.core.config import ROOT, settings
from app.database.session import SessionLocal
from app.models import Conversation, SupportExample
from app.schemas.agent import AgentRequest
from app.services.jev import MODEL as JEV_MODEL
from app.services.jina import MODEL as JINA_MODEL
from app.services.runtime import agent_runtime
from app.services.triage_policy import INTENT_CRITERIA, URGENCY_LEVELS

DATA = ROOT / "clean_data"
GOLDEN = DATA / "evaluation_50.csv"
REPORT = ROOT / "server" / "evaluation_results.json"
FRONTEND = ROOT / "client" / "src" / "data" / "evaluation-results.json"
MIN_CASE_DELAY = 7.0
DEFAULT_CASE_DELAY = 8.0
RATE_LIMIT_WINDOW = 60.0


def load_cases(path: Path) -> list[dict]:
    with path.open(encoding="utf-8-sig", newline="") as file:
        rows = list(csv.DictReader(file))
    if len(rows) != 50:
        raise ValueError(f"Expected 50 evaluation rows, found {len(rows)}.")
    cases = []
    pending = 0
    for number, row in enumerate(rows, 2):
        try:
            if row["label_status"].strip().lower() != "human_verified":
                pending += 1
            labels = {field: row[field].strip() for field in ("intent", "urgency", "expected_action")}
            if (labels["intent"] not in {*INTENT_CRITERIA, "other"}
                or labels["urgency"] not in URGENCY_LEVELS
                or labels["expected_action"] not in {"auto_handle", "escalate"}):
                raise ValueError("Invalid intent, urgency or action label")
            context = json.loads(row["prior_context"])
            # Keep only the visible conversation; never send labels or historical replies.
            request = AgentRequest(
                customer_text=row["customer_text"],
                prior_context=[{"role": turn["role"], "text": turn["text"]} for turn in context],
            )
            cases.append({
                "thread_id": int(row["thread_id"]),
                "customer_tweet_id": int(row["customer_tweet_id"]),
                "language": row["language"],
                "expected": labels,
                "input": request.model_dump(),
            })
        except (KeyError, TypeError, ValueError, AttributeError):
            raise ValueError(f"Invalid evaluation data or labels on CSV row {number}.") from None
    if pending:
        raise ValueError(f"{pending}/50 rows are not marked human_verified. Export the reviewed CSV first.")
    if len({case["thread_id"] for case in cases}) != 50 or len({case["customer_tweet_id"] for case in cases}) != 50:
        raise ValueError("Evaluation must contain 50 unique threads and customer messages.")
    return cases


def check_holdout(cases: list[dict]) -> None:
    thread_ids = {case["thread_id"] for case in cases}
    with (DATA / "evaluation_threads.csv").open(encoding="utf-8-sig", newline="") as file:
        heldout_messages = {(int(row["thread_id"]), int(row["tweet_id"])) for row in csv.DictReader(file)}
    if any((case["thread_id"], case["customer_tweet_id"]) not in heldout_messages for case in cases):
        raise ValueError("An evaluation row does not match the held-out threads CSV.")
    with SessionLocal() as session:
        if session.scalar(select(Conversation.id).where(Conversation.id.in_(thread_ids)).limit(1)) is not None:
            raise ValueError("Data leakage: a held-out thread exists in the historical database.")
        if session.scalar(select(SupportExample.customer_message_id).where(SupportExample.embedding.is_not(None)).limit(1)) is None:
            raise ValueError("No indexed historical support examples found.")


def score_case(case: dict, state: dict) -> dict:
    if state.get("error_stage") or not state.get("triage") or not state.get("draft"):
        stage = state.get("error_stage") or "unknown stage"
        detail = state.get("error") or "Missing required workflow output."
        raise RuntimeError(f"Workflow failed at {stage}: {detail} No score recorded.")
    triage = state["triage"]
    draft = state["draft"]
    return {
        "thread_id": str(case["thread_id"]),
        "language": case["language"],
        "expected": case["expected"],
        "predicted": {
            "intent": triage.intent,
            "urgency": triage.urgency,
            "jev_action": triage.action,
            "final_action": state["action"],
        },
        "retrieved_count": len(state.get("documents", [])),
        "draft_kind": draft.kind,
    }


def summarize(results: list[dict], total: int) -> dict:
    summary = {"status": "complete" if len(results) == total else "incomplete",
               "total": total, "completed": len(results)}
    if len(results) != total:
        return summary
    summary["metrics"] = {
        name: sum(row["expected"][label] == row["predicted"][prediction] for row in results)
        for name, label, prediction in (
            ("intent", "intent", "intent"), ("urgency", "urgency", "urgency"),
            ("jev_routing", "expected_action", "jev_action"),
            ("final_routing", "expected_action", "final_action"),
        )
    }
    expected_escalations = [row for row in results if row["expected"]["expected_action"] == "escalate"]
    summary["escalation"] = {
        "expected": len(expected_escalations),
        "caught": sum(row["predicted"]["final_action"] == "escalate" for row in expected_escalations),
    }
    summary["top_five"] = sum(row["retrieved_count"] == 5 for row in results)
    # Counts only: aggregate metrics are safe to publish without conversation IDs or text.
    route_pairs = Counter((row["expected"]["expected_action"], row["predicted"]["final_action"]) for row in results)
    summary["routing_confusion"] = {
        "true_escalations": route_pairs["escalate", "escalate"],
        "missed_escalations": route_pairs["escalate", "auto_handle"],
        "unnecessary_escalations": route_pairs["auto_handle", "escalate"],
        "correct_guidance": route_pairs["auto_handle", "auto_handle"],
    }
    for metric, field in (("intent", "intent"), ("urgency", "urgency")):
        labels = sorted({row["expected"][field] for row in results} | {row["predicted"][field] for row in results})
        summary[f"{metric}_confusion"] = {
            label: {pred: sum(row["expected"][field] == label and row["predicted"][field] == pred for row in results)
                    for pred in labels} for label in labels
        }
    summary["draft_kinds"] = dict(Counter(row["draft_kind"] for row in results))
    summary["languages"] = dict(sorted(Counter(row["language"] for row in results).items()))
    summary["all_labels_correct"] = sum(
        all(row["expected"][field] == row["predicted"][prediction]
            for field, prediction in (("intent", "intent"), ("urgency", "urgency"), ("expected_action", "final_action")))
        for row in results
    )
    return summary


def write_json(path: Path, data: dict) -> None:
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--validate-only", action="store_true")
    parser.add_argument("--resume", action="store_true", help="Resume a matching interrupted evaluation.")
    parser.add_argument("--delay", type=float, default=DEFAULT_CASE_DELAY,
                        help="Pause between cases in seconds (minimum 7; default 8).")
    args = parser.parse_args()
    if not isfinite(args.delay) or args.delay < MIN_CASE_DELAY:
        parser.error(f"--delay must be at least {MIN_CASE_DELAY:g} seconds to stay below 10 requests/minute")
    try:
        cases = load_cases(GOLDEN)
        check_holdout(cases)
    except (OSError, ValueError) as exc:
        parser.exit(1, f"Validation failed: {exc}\n")
    print("Validated 50 human-reviewed holdout cases; no historical DB overlap.", flush=True)
    if args.validate_only:
        return
    fingerprint = hashlib.sha256(GOLDEN.read_bytes()).hexdigest()
    models = {"jev": JEV_MODEL, "jina": JINA_MODEL, "gemini": settings.gemini_model}
    results = []
    resume_cooldown = 0.0
    methodology_note = None
    previous_evaluated_at = None
    if args.resume:
        previous = json.loads(REPORT.read_text())
        if previous["dataset_sha256"] != fingerprint or previous["models"] != models:
            parser.error("Cannot resume: dataset or model changed.")
        results = previous["cases"]
        methodology_note = previous["summary"].get("methodology_note")
        if len(results) == len(cases):
            previous_evaluated_at = previous["summary"].get("evaluated_at")
        # A quick restart must not immediately reuse the previous run's quota.
        resume_cooldown = max(0.0, RATE_LIMIT_WINDOW - (time.time() - REPORT.stat().st_mtime))
        if [row["thread_id"] for row in results] != [str(case["thread_id"]) for case in cases[:len(results)]]:
            parser.error("Cannot resume: checkpoint does not match evaluation order.")

    def publish():
        summary = summarize(results, len(cases))
        summary["models"] = models
        summary["evaluated_at"] = previous_evaluated_at or datetime.now(timezone.utc).isoformat()
        if methodology_note:
            summary["methodology_note"] = methodology_note
        write_json(REPORT, {"dataset_sha256": fingerprint, "models": models, "cases": results, "summary": summary})
        write_json(FRONTEND, summary)
        return summary

    # The summary contains no customer text, replies, or case IDs.
    publish()
    if len(results) < len(cases):
        print(f"Rate limit: at least {args.delay:g}s between completed cases and the next request.", flush=True)
        if resume_cooldown > 0:
            print(f"Cooling down for {resume_cooldown:.0f}s before resuming.", flush=True)
            time.sleep(resume_cooldown)
        try:
            with agent_runtime() as runner:
                for index in range(len(results), len(cases)):
                    result = score_case(cases[index], runner.run(cases[index]["input"]))
                    results.append(result)
                    publish()
                    print(f"Completed {index + 1}/{len(cases)}", flush=True)
                    if index < len(cases) - 1:
                        time.sleep(args.delay)
        except KeyboardInterrupt:
            print(f"Paused after {len(results)}/{len(cases)}. Resume with --resume.", flush=True)
            return
        except (RuntimeError, ImportError) as exc:
            parser.exit(1, f"Stopped at case {len(results) + 1}: {exc}\nFix the provider issue and rerun with --resume.\n")
    print(json.dumps(publish(), indent=2))


if __name__ == "__main__":
    main()
