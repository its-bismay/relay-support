"""Run the complete support workflow and print the draft and routing decision."""
import argparse
import json
from pathlib import Path

from app.services.agent import build_support_graph, summarize_result
from app.services.gemini import GeminiGenerator
from app.services.jev import JevClient
from app.services.jina import JinaEmbeddings
from app.services.retrieval import SupportRetriever


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("message")
    parser.add_argument("--context", type=Path, help="JSON array of prior customer/support turns")
    args = parser.parse_args()
    context = json.loads(args.context.read_text(encoding="utf-8")) if args.context else []
    with JevClient() as jev, JinaEmbeddings() as jina, GeminiGenerator() as gemini:
        graph = build_support_graph(jev, SupportRetriever(embeddings=jina), gemini)
        result = graph.invoke({"customer_text": args.message, "prior_context": context})
    print(json.dumps(summarize_result(result), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
