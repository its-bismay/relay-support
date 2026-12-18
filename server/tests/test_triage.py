"""Offline unit tests for Jev response validation and deterministic routing."""

import unittest
from unittest.mock import patch

import httpx

from app.services.jev import JevAPIError, JevClient, build_payload, parse_response
from app.services.triage_policy import (
    INTENT_CRITERIA, MODEL, QUESTIONS, RISK_REASONS,
)


def safe_response():
    return {
        "model": MODEL,
        "answers": {
            "intent": {
                "type": "choice", "choice": "refund_return", "confidence": 0.9,
                "probabilities": {name: 1.0 if name == "refund_return" else 0.0 for name in INTENT_CRITERIA},
            },
            "intent_fits": {"type": "noul", "noul": 0.96},
            "urgency": {
                "type": "score", "score": 0.14, "confidence": 0.9,
                "legend": {str(i): level for i, level in enumerate(QUESTIONS["urgency"]["criteria"])},
                "probabilities": {"0": 0.88, "1": 0.10, "2": 0.02},
            },
            **{name: {"type": "noul", "noul": 0.01} for name in RISK_REASONS},
        },
        "usage": {"input_tokens": 800, "output_tokens": 100},
    }


class TriageTests(unittest.TestCase):
    def test_safe_general_guidance(self):
        result = parse_response(safe_response())
        self.assertEqual((result.intent, result.urgency, result.action),
                         ("refund_return", "low", "auto_handle"))

    def test_high_risk_and_ambiguous_risk_escalate(self):
        for value in (0.5, 0.9):
            with self.subTest(probability=value):
                response = safe_response()
                response["answers"]["payment_dispute"]["noul"] = value
                result = parse_response(response)
                self.assertEqual(result.action, "escalate")
                self.assertIn("payment dispute", " ".join(result.reasons).lower())

    def test_high_urgency_and_ties_escalate(self):
        response = safe_response()
        response["answers"]["urgency"]["probabilities"] = {"0": 0.1, "1": 0.45, "2": 0.45}
        result = parse_response(response)
        self.assertEqual(result.urgency, "high")
        self.assertEqual(result.action, "escalate")

    def test_clear_other_and_uncertain_intent(self):
        response = safe_response()
        response["answers"]["intent_fits"]["noul"] = 0.1
        self.assertEqual((parse_response(response).intent, parse_response(response).action),
                         ("other", "auto_handle"))
        response["answers"]["intent_fits"]["noul"] = 0.55
        self.assertEqual((parse_response(response).intent, parse_response(response).action),
                         ("other", "escalate"))

    def test_low_selected_probability_escalates(self):
        response = safe_response()
        response["answers"]["intent"]["probabilities"] = {
            name: 0.4 if name == "refund_return" else 0.1 for name in INTENT_CRITERIA
        }
        result = parse_response(response)
        self.assertEqual((result.intent, result.action), ("other", "escalate"))

    def test_invalid_or_missing_response_fails_closed(self):
        invalid = []
        missing = safe_response()
        del missing["answers"]["payment_dispute"]
        invalid.append(missing)
        invalid_prob = safe_response()
        invalid_prob["answers"]["human_requested"]["noul"] = 1.5
        invalid.append(invalid_prob)
        bad_model = safe_response()
        bad_model["model"] = "unexpected"
        invalid.append(bad_model)
        for response in invalid:
            with self.assertRaises(JevAPIError):
                parse_response(response)

    def test_payload_only_contains_visible_conversation(self):
        payload = build_payload("It says delivered.", [
            {"role": "support", "text": "What does tracking show?", "author_id": "PRIVATE"}
        ])
        self.assertEqual(payload["state"], {
            "customer_message": "It says delivered.",
            "prior_context": [{"role": "support", "text": "What does tracking show?"}],
        })
        self.assertEqual(set(payload["questions"]), set(QUESTIONS))
        with self.assertRaises(ValueError):
            build_payload("   ")
        with self.assertRaises(ValueError):
            build_payload("Hi", [{"role": "system", "text": "bad"}])

    def test_transient_529_recovers_after_backoff(self):
        client = object.__new__(JevClient)
        client.delay = 8
        client.last_request = None
        statuses = iter([529, 503, 200])

        def respond(request):
            status = next(statuses)
            return httpx.Response(status, json=safe_response(), headers={"Retry-After": "20"})

        with httpx.Client(transport=httpx.MockTransport(respond)) as http, patch("app.services.jev.time.sleep") as sleep:
            client.client = http
            result = client.classify("General support question")
        self.assertEqual(result.intent, "refund_return")
        waits = [call.args[0] for call in sleep.call_args_list]
        self.assertIn(20, waits)
        self.assertIn(30, waits)

    def test_persistent_529_stops_after_two_retries(self):
        client = object.__new__(JevClient)
        client.delay = 8
        client.last_request = None
        attempts = []

        def respond(request):
            attempts.append(request)
            return httpx.Response(529)

        with httpx.Client(transport=httpx.MockTransport(respond)) as http, patch("app.services.jev.time.sleep"):
            client.client = http
            with self.assertRaisesRegex(JevAPIError, "HTTP 529"):
                client.classify("General support question")
        self.assertEqual(len(attempts), 3)

    def test_rate_limit_is_not_a_decision(self):
        client = object.__new__(JevClient)
        client.delay = 2
        client.last_request = None
        with httpx.Client(transport=httpx.MockTransport(
            lambda request: httpx.Response(429, json={"message": "Rate limited"})
        )) as http:
            client.client = http
            with self.assertRaisesRegex(JevAPIError, "HTTP 429"):
                client.classify("General support question")


if __name__ == "__main__":
    unittest.main()
