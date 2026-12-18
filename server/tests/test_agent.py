"""Offline graph routing and Gemini structured-output tests."""
import json
import unittest
from unittest.mock import Mock, patch

import httpx
from langchain_core.documents import Document

from app.services.agent import build_support_graph, summarize_result
from app.services.gemini import GeminiAPIError, GeminiGenerator, SupportDraft
from app.services.jev import JevAPIError, parse_response
from test_triage import safe_response


def draft(**changes):
    return SupportDraft.model_validate({
        "reply": "Check your order details for the available options.",
        "kind": "general_guidance",
        "source_ids": ["100"],
        "needs_human_review": False,
        "review_reason": "",
        **changes,
    })


class AgentTests(unittest.TestCase):
    def setUp(self):
        self.jev = Mock()
        self.jev.classify.return_value = parse_response(safe_response())
        self.retriever = Mock()
        self.retriever.retrieve.return_value = [
            Document(id="100", page_content="Synthetic example", metadata={"cosine_similarity": 0.8})
        ]
        self.generator = Mock()
        self.generator.generate.return_value = draft()
        self.graph = build_support_graph(self.jev, self.retriever, self.generator)

    def run_graph(self):
        context = [{"role": "support", "text": "Check the order."}]
        result = self.graph.invoke({"customer_text": "Where?", "prior_context": context})
        self.jev.classify.assert_called_once_with("Where?", context)
        return summarize_result(result)

    def test_safe_draft_and_followup(self):
        result = self.run_graph()
        self.assertEqual(result["action"], "auto_handle")
        self.assertEqual(result["draft"]["source_ids"], ["100"])
        self.retriever.retrieve.assert_called_once_with("Where?", [{"role": "support", "text": "Check the order."}])
        self.generator.generate.assert_called_once_with(
            "Where?", [{"role": "support", "text": "Check the order."}],
            self.jev.classify.return_value, self.retriever.retrieve.return_value,
        )

    def test_jev_escalation_cannot_be_overridden(self):
        response = safe_response()
        response["answers"]["payment_dispute"]["noul"] = 0.9
        self.jev.classify.return_value = parse_response(response)
        self.generator.generate.return_value = draft(kind="acknowledgement", source_ids=[])
        result = self.run_graph()
        self.assertEqual(result["action"], "escalate")
        self.assertIsNotNone(result["draft"])

    def test_gemini_can_request_review(self):
        self.generator.generate.return_value = draft(needs_human_review=True, review_reason="Verify policy")
        self.assertEqual(self.run_graph()["action"], "escalate")

    def test_no_evidence_escalates(self):
        self.retriever.retrieve.return_value = []
        self.generator.generate.return_value = draft(kind="clarification", source_ids=[])
        self.assertEqual(self.run_graph()["action"], "escalate")

    def test_classification_failure_short_circuits(self):
        self.jev.classify.side_effect = JevAPIError("Unavailable")
        result = self.run_graph()
        self.assertEqual((result["action"], result["error_stage"]), ("escalate", "classification"))
        self.retriever.retrieve.assert_not_called()
        self.generator.generate.assert_not_called()

    def test_retrieval_failure_short_circuits(self):
        self.retriever.retrieve.side_effect = RuntimeError("Unavailable")
        result = self.run_graph()
        self.assertEqual((result["action"], result["error_stage"]), ("escalate", "retrieval"))
        self.generator.generate.assert_not_called()

    def test_generation_failure_escalates_without_draft(self):
        self.generator.generate.side_effect = GeminiAPIError("HTTP 429")
        result = self.run_graph()
        self.assertEqual((result["action"], result["error_stage"], result["draft"]),
                         ("escalate", "generation", None))

    def test_invalid_input_no_external_calls(self):
        with self.assertRaises(ValueError):
            self.graph.invoke({"customer_text": "  "})
        self.jev.classify.assert_not_called()


class GeminiTests(unittest.TestCase):
    def generate(self, body, status=200, escalated=False):
        generator = object.__new__(GeminiGenerator)
        generator.endpoint = "https://example.com/generate"
        generator.last_request = None
        triage = parse_response(safe_response())
        if escalated:
            triage = triage.model_copy(update={"action": "escalate"})
        with httpx.Client(transport=httpx.MockTransport(
            lambda request: httpx.Response(status, json=body)
        )) as client, patch("app.services.gemini.time.sleep"):
            generator.client = client
            return generator.generate("Question", [], triage, [Document(id="100", page_content="Example")])

    @staticmethod
    def response(**changes):
        output = draft(source_ids=["S1"]).model_dump()
        output.update(changes)
        return {"candidates": [{"finishReason": "STOP", "content": {
            "parts": [{"text": json.dumps(output)}],
        }}]}

    def test_valid_source_mapping(self):
        self.assertEqual(self.generate(self.response()).source_ids, ["100"])

    def test_invented_source_or_missing_evidence_rejected(self):
        for ids in (["S2"], [], ["S1", "S1"]):
            with self.subTest(ids=ids), self.assertRaises(GeminiAPIError):
                self.generate(self.response(source_ids=ids))

    def test_escalated_general_guidance_rejected(self):
        with self.assertRaises(GeminiAPIError):
            self.generate(self.response(), escalated=True)

    def test_escalation_schema_disallows_guidance_and_excludes_historical_excerpts(self):
        generator = object.__new__(GeminiGenerator)
        generator.endpoint = "https://example.com/generate"
        generator.last_request = None
        requests = []

        def respond(request):
            requests.append(json.loads(request.content))
            return httpx.Response(200, json=self.response(kind="acknowledgement", source_ids=[]))

        triage = parse_response(safe_response()).model_copy(update={"action": "escalate"})
        with httpx.Client(transport=httpx.MockTransport(respond)) as client:
            generator.client = client
            result = generator.generate("Question", [], triage, [Document(id="100", page_content="Example")])
        payload = requests[0]
        self.assertEqual(result.kind, "acknowledgement")
        self.assertEqual(payload["generationConfig"]["responseSchema"]["properties"]["kind"]["enum"],
                         ["acknowledgement", "clarification"])
        self.assertEqual(json.loads(payload["contents"][0]["parts"][0]["text"])["historical_examples"], [])
        self.assertIn("already decided", payload["systemInstruction"]["parts"][0]["text"])
        # Verify the shared schema was not mutated for later non-escalated calls.
        self.assertEqual(self.generate(self.response()).kind, "general_guidance")

    def test_blocked_or_truncated_response_rejected(self):
        with self.assertRaisesRegex(GeminiAPIError, "output token limit.*retry"):
            self.generate({"candidates": [{"finishReason": "MAX_TOKENS"}]})

    def test_truncated_response_retries_once_with_larger_budget(self):
        generator = object.__new__(GeminiGenerator)
        generator.endpoint = "https://example.com/generate"
        generator.last_request = None
        budgets = []

        def respond(request):
            budgets.append(json.loads(request.content)["generationConfig"]["maxOutputTokens"])
            body = {"candidates": [{"finishReason": "MAX_TOKENS"}]} if len(budgets) == 1 else self.response()
            return httpx.Response(200, json=body)

        with httpx.Client(transport=httpx.MockTransport(respond)) as client, patch("app.services.gemini.time.sleep") as sleep:
            generator.client = client
            result = generator.generate("Question", [], parse_response(safe_response()),
                                        [Document(id="100", page_content="Example")])
        self.assertEqual(result.source_ids, ["100"])
        self.assertEqual(budgets, [1024, 4096])
        self.assertGreater(sleep.call_args.args[0], 7)

    def test_rate_limit_fails_closed(self):
        with self.assertRaisesRegex(GeminiAPIError, "429"):
            self.generate({}, status=429)


if __name__ == "__main__":
    unittest.main()
