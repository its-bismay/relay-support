"""HTTP contract tests using the real graph with synthetic provider responses."""
from contextlib import contextmanager
import unittest
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient
from langchain_core.documents import Document
from sqlalchemy import select

from app.database.session import SessionLocal, engine
from app.main import create_app
from app.models import SupportExample
from app.services.agent import build_support_graph
from app.services.gemini import GeminiAPIError
from app.services.jev import JevAPIError, parse_response
from app.services.jina import JinaEmbeddings
from app.services.retrieval import SupportRetriever
from app.services.runtime import AgentRunner
from test_agent import draft
from test_triage import safe_response


def synthetic_documents():
    return [
        Document(
            id=str(100 + i),
            page_content=f"Earlier context and historical support reply {i}",
            metadata={
                "brand": "ExampleShop", "conversation_id": 200 + i,
                "support_message_id": 300 + i, "cosine_similarity": 0.8 - i * 0.05,
                "customer_text": f"Historical question {i}", "historical_reply": f"Historical answer {i}",
                "customer_language": "en", "reply_language": "en",
                "customer_created_at": "2017-10-01T10:00:00+00:00",
                "reply_created_at": "2017-10-01T10:05:00+00:00",
                "context_truncated": False, "attachment_or_link": False,
            },
        )
        for i in range(5)
    ]


class AgentAPITests(unittest.TestCase):
    def setUp(self):
        self.jev = Mock()
        self.jev.classify.return_value = parse_response(safe_response())
        self.retriever = Mock()
        self.retriever.retrieve.return_value = synthetic_documents()
        self.generator = Mock()
        self.generator.generate.return_value = draft()
        self.closed = False

        @contextmanager
        def runtime():
            yield AgentRunner(build_support_graph(self.jev, self.retriever, self.generator))
            self.closed = True

        self.app = create_app(runtime_factory=runtime)
        self.client = self.enterContext(TestClient(self.app))

    def run_request(self, **changes):
        res = self.client.post("/api/agent/run", json={
            "customer_text": "How can I return this item?",
            **changes,
        })
        self.assertEqual(res.status_code, 200, res.text)
        return res.json()

    def test_full_response_has_all_ui_fields(self):
        result = self.run_request()
        self.assertEqual(result["decision"]["action"], "auto_handle")
        self.assertFalse(result["decision"]["requires_human_review"])
        self.assertEqual(result["jev"]["model"], "jev-1.16.0")
        self.assertIn("risk_probabilities", result["jev"]["judgments"])
        self.assertIn("intent_probabilities", result["jev"]["judgments"])
        self.assertIn("urgency_probabilities", result["jev"]["judgments"])
        self.assertEqual(len(result["rag_results"]), 5)
        self.assertEqual([hit["rank"] for hit in result["rag_results"]], list(range(1, 6)))
        first = result["rag_results"][0]
        self.assertEqual(first["source_id"], "100")
        self.assertEqual(first["customer_text"], "Historical question 0")
        self.assertEqual(first["historical_reply"], "Historical answer 0")
        self.assertEqual(first["cosine_similarity"], 0.8)
        self.assertTrue(first["used_in_draft"])
        self.assertFalse(result["rag_results"][1]["used_in_draft"])
        self.assertEqual(result["draft"]["reply"], self.generator.generate.return_value.reply)
        self.assertIsNone(result["error"])

    def test_followup_passes_ordered_context(self):
        turns = [{"role": "customer", "text": "Quiero devolver el producto."},
                 {"role": "support", "text": "Consulta tus pedidos."}]
        self.run_request(customer_text="¿Dónde?", prior_context=turns)
        self.jev.classify.assert_called_once_with("¿Dónde?", turns)
        self.retriever.retrieve.assert_called_once_with("¿Dónde?", turns)

    def test_escalation_is_separate_from_jev_output(self):
        response = safe_response()
        response["answers"]["payment_dispute"]["noul"] = 0.9
        self.jev.classify.return_value = parse_response(response)
        self.generator.generate.return_value = draft(kind="acknowledgement", source_ids=[])
        result = self.run_request()
        self.assertEqual(result["jev"]["action"], "escalate")
        self.assertEqual(result["decision"]["action"], "escalate")
        self.assertTrue(result["decision"]["requires_human_review"])
        self.assertIsNotNone(result["draft"])

    def test_generation_failure_preserves_jev_and_retrieval(self):
        self.generator.generate.side_effect = GeminiAPIError("Gemini returned HTTP 503.")
        result = self.run_request()
        self.assertIsNotNone(result["jev"])
        self.assertEqual(len(result["rag_results"]), 5)
        self.assertEqual(result["decision"]["action"], "escalate")
        self.assertIsNone(result["draft"])
        self.assertEqual(result["error"]["stage"], "generation")

    def test_api_with_real_pgvector_results(self):
        self.addCleanup(engine.dispose)
        with SessionLocal() as session:
            vector = list(session.execute(
                select(SupportExample.embedding)
                .where(SupportExample.embedding.is_not(None)).limit(1)
            ).scalar_one())
        embeddings = object.__new__(JinaEmbeddings)
        retriever = SupportRetriever(embeddings=embeddings, top_k=5)
        self.generator.generate.return_value = draft(kind="clarification", source_ids=[])
        with patch.object(embeddings, "embed_query", return_value=vector):
            self.app.state.agent_runner = AgentRunner(
                build_support_graph(self.jev, retriever, self.generator)
            )
            result = self.run_request()
        hits = result["rag_results"]
        self.assertEqual(len(hits), 5)
        self.assertAlmostEqual(hits[0]["cosine_similarity"], 1.0, places=5)
        self.assertTrue(all(hit["brand"] == "AmazonHelp" for hit in hits))
        self.assertTrue(all(hit["customer_text"] and hit["historical_reply"] for hit in hits))

    def test_retrieval_failure_preserves_jev(self):
        self.retriever.retrieve.side_effect = RuntimeError("Unavailable")
        result = self.run_request()
        self.assertIsNotNone(result["jev"])
        self.assertEqual(result["rag_results"], [])
        self.assertIsNone(result["draft"])
        self.assertEqual(result["error"]["stage"], "retrieval")
        self.assertTrue(result["decision"]["requires_human_review"])

    def test_jev_failure_returns_no_fabricated_results(self):
        self.jev.classify.side_effect = JevAPIError("Unavailable")
        result = self.run_request()
        self.assertIsNone(result["jev"])
        self.assertEqual(result["rag_results"], [])
        self.assertIsNone(result["draft"])
        self.assertEqual(result["error"]["stage"], "classification")
        self.assertTrue(result["decision"]["requires_human_review"])
        self.retriever.retrieve.assert_not_called()

    def test_invalid_requests_are_rejected_before_provider_calls(self):
        for payload in (
            {"customer_text": "  "},
            {"customer_text": "Hi", "prior_context": [{"role": "system", "text": "Hi"}]},
            {"customer_text": "Hi", "prior_context": [{"role": "customer", "text": " "}]},
            {"customer_text": "Hi", "action": "auto_handle"},
            {"customer_text": "x" * 8001},
            {"customer_text": "Hi", "prior_context": [{"role": "customer", "text": "Hi"}] * 51},
            {"customer_text": "😀" * 7000},
        ):
            with self.subTest(payload=str(payload)[:50]):
                self.assertEqual(self.client.post("/api/agent/run", json=payload).status_code, 422)
        self.jev.classify.assert_not_called()

    def test_health_and_openapi_without_provider_calls(self):
        self.assertEqual(self.client.get("/health").json(), {"status": "ok"})
        schema = self.client.get("/openapi.json").json()
        self.assertIn("/api/agent/run", schema["paths"])
        self.assertIn("AgentResponse", schema["components"]["schemas"])
        self.jev.classify.assert_not_called()

    def test_cors_allows_configured_local_origin_only(self):
        headers = {"Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "content-type"}
        allowed = self.client.options("/api/agent/run", headers={**headers, "Origin": "http://localhost:5173"})
        self.assertEqual(allowed.status_code, 200)
        self.assertEqual(allowed.headers["access-control-allow-origin"], "http://localhost:5173")
        denied = self.client.options("/api/agent/run", headers={**headers, "Origin": "https://untrusted.example"})
        self.assertNotIn("access-control-allow-origin", denied.headers)


if __name__ == "__main__":
    unittest.main()
