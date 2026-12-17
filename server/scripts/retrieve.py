"""Run a historical support search without an LLM or FastAPI."""

import argparse
import json
from pathlib import Path

from app.services.jina import JinaEmbeddings
from app.services.retrieval import SupportRetriever


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("query", help="New customer message")
    parser.add_argument("--top-k", type=int, default=5, choices=range(1, 51), metavar="1-50")
    parser.add_argument("--context", type=Path, help="Optional JSON file with earlier customer/support turns")
    args = parser.parse_args()
    context = json.loads(args.context.read_text(encoding="utf-8")) if args.context else []
    with JinaEmbeddings() as embeddings:
        retriever = SupportRetriever(embeddings=embeddings, top_k=args.top_k)
        documents = retriever.retrieve(args.query, context)
        for rank, document in enumerate(documents, 1):
            metadata = document.metadata
            print(f"{rank}. Similarity: {metadata['cosine_similarity']:.4f} | "
                  f"Thread: {metadata['conversation_id']} | "
                  f"Language: {metadata['customer_language']}")
            print(document.page_content)
            print()
        print(f"Returned {len(documents)} results; Jina tokens: {embeddings.total_tokens}; "
              f"rate-limit retries: {embeddings.rate_limit_retries}")


if __name__ == "__main__":
    main()
