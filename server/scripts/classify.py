"""Classify a support message without generating a reply or starting an API server."""
import argparse
import json
from pathlib import Path

from app.services.jev import JevClient


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("message")
    parser.add_argument("--context", type=Path, help="Optional JSON array of prior customer/support turns")
    args = parser.parse_args()
    context = json.loads(args.context.read_text(encoding="utf-8")) if args.context else []
    with JevClient() as client:
        result = client.classify(args.message, context)
    print(result.model_dump_json(indent=2))


if __name__ == "__main__":
    main()
