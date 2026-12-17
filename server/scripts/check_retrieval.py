"""Live retrieval smoke checks on synthetic messages (not evaluation data)."""
from app.services.jina import JinaEmbeddings
from app.services.retrieval import SupportRetriever

CASES = [
    ("English delivery", "My parcel is three days late. Where is it?", []),
    ("English payment", "My credit card was charged twice for the same order.", []),
    ("Spanish delivery", "Mi paquete no ha llegado y la fecha de entrega ya pasó.", []),
    ("Japanese digital service", "Kindleの本をダウンロードできません。どうしたらいいですか？", []),
    ("Follow-up", "It says delivered.", [
        {"role": "customer", "text": "My package never arrived."},
        {"role": "support", "text": "What does the tracking status say?"},
    ]),
]


def main():
    with JinaEmbeddings() as embeddings:
        retriever = SupportRetriever(embeddings=embeddings, top_k=5)
        for name, query, context in CASES:
            documents = retriever.retrieve(query, context)
            scores = [doc.metadata["cosine_similarity"] for doc in documents]
            assert len(documents) == 5 and scores == sorted(scores, reverse=True)
            assert len({doc.id for doc in documents}) == 5
            assert all(doc.metadata["brand"] == "AmazonHelp" for doc in documents)
            print(f"\n{name}: {query}", flush=True)
            for doc in documents:
                meta = doc.metadata
                print(f"  {meta['cosine_similarity']:.4f} [{meta['customer_language']}] "
                      f"{meta['customer_text'][:220]}", flush=True)
            print(f"  Best historical reply: {documents[0].metadata['historical_reply'][:260]}", flush=True)
        print(f"\n{len(CASES)} smoke checks passed; "
              f"Jina tokens: {embeddings.total_tokens}; "
              f"rate-limit retries: {embeddings.rate_limit_retries}", flush=True)


if __name__ == "__main__":
    main()
