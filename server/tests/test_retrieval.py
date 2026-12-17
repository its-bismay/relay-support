"""Database integration tests using existing vectors; no external API calls."""
import unittest
from unittest.mock import patch

from sqlalchemy import select

from app.database.session import SessionLocal, engine
from app.models import SupportExample
from app.services.jina import JinaEmbeddings
from app.services.retrieval import SupportRetriever, similarity_search


class RetrievalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.addClassCleanup(engine.dispose)
        with SessionLocal() as session:
            row = session.execute(
                select(SupportExample.customer_message_id, SupportExample.embedding)
                .where(SupportExample.embedding.is_not(None))
                .order_by(SupportExample.customer_message_id)
                .limit(1)
            ).one()
        cls.example_id = row.customer_message_id
        cls.vector = list(row.embedding)

    def test_exact_vector_matches_itself(self):
        results = similarity_search(self.vector, top_k=5)
        self.assertEqual(len(results), 5)
        self.assertIn(self.example_id, [item.metadata["customer_message_id"] for item in results])
        self.assertAlmostEqual(results[0].metadata["cosine_similarity"], 1.0, places=5)
        scores = [item.metadata["cosine_similarity"] for item in results]
        self.assertEqual(scores, sorted(scores, reverse=True))
        self.assertTrue(all("Historical support reply:" in item.page_content for item in results))

    def test_langchain_invoke_with_context(self):
        context = [
            {"role": "customer", "text": "My package is missing."},
            {"role": "support", "text": "What does tracking show?"},
        ]
        # Construct an uninitialized client: this test never opens a network connection.
        embeddings = object.__new__(JinaEmbeddings)
        with patch.object(embeddings, "embed_query", return_value=self.vector) as embed:
            retriever = SupportRetriever(embeddings=embeddings, top_k=3)
            results = retriever.retrieve("It says delivered.", context)
            embed.assert_called_once_with(
                "Customer: My package is missing.\nSupport: What does tracking show?\nCustomer: It says delivered."
            )
            self.assertEqual(len(results), 3)
            self.assertEqual([item.metadata["brand"] for item in results], ["AmazonHelp"] * 3)
            with self.assertRaises(ValueError):
                retriever.retrieve(" ")
            with self.assertRaises(ValueError):
                retriever.retrieve("Hello", [{"role": "system", "text": "invalid"}])
            self.assertEqual(embed.call_count, 1)

    def test_invalid_vector_and_top_k(self):
        for vector in ([1.0], [0.0] * 1024, [float("nan")] * 1024):
            with self.assertRaises(ValueError):
                similarity_search(vector)
        with self.assertRaises(ValueError):
            similarity_search(self.vector, top_k=0)


if __name__ == "__main__":
    unittest.main()
