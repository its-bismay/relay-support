"""Offline evaluator tests; no provider requests."""
import csv
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from scripts.evaluate import load_cases, score_case, summarize


class EvaluationTests(unittest.TestCase):
    def fixture(self, *, pending=False, duplicate=False):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name) / "golden.csv"
        rows = [{
            "thread_id": i if not duplicate else 1,
            "customer_tweet_id": i + 100,
            "customer_text": "Where is my order?",
            "prior_context": json.dumps([{"role": "customer", "text": "I ordered a book.", "tweet_id": "1"}]),
            "historical_reply": "Not an input",
            "language": "en", "intent": "delivery", "urgency": "normal",
            "expected_action": "escalate",
            "label_status": "ai_draft_needs_human_review" if pending and i == 0 else "human_verified",
        } for i in range(50)]
        with path.open("w", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
        return path

    def test_only_visible_conversation_is_passed_to_agent(self):
        cases = load_cases(self.fixture())
        self.assertEqual(len(cases), 50)
        self.assertEqual(cases[0]["input"], {
            "customer_text": "Where is my order?",
            "prior_context": [{"role": "customer", "text": "I ordered a book."}],
        })

    def test_unverified_row_rejected(self):
        with self.assertRaisesRegex(ValueError, "not marked human_verified"):
            load_cases(self.fixture(pending=True))

    def test_duplicate_thread_rejected(self):
        with self.assertRaisesRegex(ValueError, "50 unique threads"):
            load_cases(self.fixture(duplicate=True))

    def test_provider_failure_not_scored_as_escalation(self):
        case = load_cases(self.fixture())[0]
        with self.assertRaisesRegex(RuntimeError, "HTTP 429.*No score recorded"):
            score_case(case, {"error_stage": "generation", "error": "Gemini returned HTTP 429.", "action": "escalate"})

    def test_exact_label_scores_and_no_partial_metrics(self):
        cases = load_cases(self.fixture())[:2]
        state = {
            "triage": SimpleNamespace(intent="delivery", urgency="high", action="auto_handle"),
            "draft": SimpleNamespace(kind="acknowledgement"),
            "action": "escalate", "documents": [object()] * 5,
        }
        result = score_case(cases[0], state)
        self.assertNotIn("metrics", summarize([result], 2))
        summary = summarize([result, score_case(cases[1], {**state, "action": "auto_handle"})], 2)
        self.assertEqual(summary["metrics"], {"intent": 2, "urgency": 0, "jev_routing": 0, "final_routing": 1})
        self.assertEqual(summary["escalation"], {"expected": 2, "caught": 1})
        self.assertEqual(summary["top_five"], 2)
        self.assertEqual(summary["routing_confusion"], {
            "true_escalations": 1, "missed_escalations": 1,
            "unnecessary_escalations": 0, "correct_guidance": 0,
        })
        self.assertEqual(summary["draft_kinds"], {"acknowledgement": 2})
        self.assertEqual(summary["all_labels_correct"], 0)
