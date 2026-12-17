"""Stream original Twitter support data and export a small, reproducible sample."""
import argparse
import csv
import html
import io
import json
import random
import re
import statistics
import zipfile
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BRAND = "AmazonHelp"
SEED = 42
FIELD_NAMES = ["thread_id", "customer_tweet_id", "support_tweet_id",
               "created_at", "customer_text", "prior_context", "historical_reply",
               "context_truncated", "attachment_or_link"]
INTENTS = {
    "delivery": r"\b(?:deliver\w*|shipping|shipped|courier|tracking|shipment|package|parcel|late|arriv\w*)\b",
    "refund_return": r"\b(?:refund\w*|return\w*|replacement|exchange|reimburse\w*)\b",
    "order": r"\b(?:order\w*|cancel\w*|purchase\w*|checkout)\b",
    "payment": r"\b(?:charg\w*|payment\w*|credit card|debit|billing|invoice|gift card|balance)\b",
    "account": r"\b(?:account|password|sign in|log ?in|locked|verification)\b",
    "prime_digital": r"\b(?:prime|kindle|alexa|fire stick|fire tv|video|music|subscription|app)\b",
    "product_issue": r"\b(?:damag\w*|broken|defective|wrong item|faulty|quality|missing item)\b",
}

def rows(archive):
    with zipfile.ZipFile(archive) as z, z.open("twcs/twcs.csv") as f:
        yield from csv.DictReader(io.TextIOWrapper(f, encoding="utf-8-sig", newline=""))

def clean(text):
    text = html.unescape(text or "")
    text = re.sub(r"https?://\S+|www\.\S+", "[URL]", text, flags=re.I)
    text = re.sub(r"\b[^\s@]+@[^\s@]+\.[A-Za-z]{2,}\b|__email__", "[EMAIL]", text, flags=re.I)
    text = re.sub(r"__phone__|(?<!\w)\+?\d(?:[ .()-]*\d){9,14}(?!\w)", "[NUMBER]", text, flags=re.I)
    text = re.sub(r"(?<!\w)@(?!AmazonHelp\b)\w+", "[USER]", text, flags=re.I)
    text = re.sub(r"\s+", " ", text).strip()
    return text

def key(text):
    t = re.sub(r"\[USER\]|\[URL\]|@AmazonHelp", "", text, flags=re.I)
    return " ".join(re.findall(r"\w+", t.casefold()))

def timestamp(row):
    return datetime.strptime(row["created_at"], "%a %b %d %H:%M:%S %z %Y")

def write_csv(path, records, fields):
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(records)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("archive", type=Path)
    args = parser.parse_args()
    brands, missing, totals, drops = Counter(), Counter(), Counter(), Counter()
    support = {}
    for row in rows(args.archive):
        totals["raw_rows"] += 1
        for k, v in row.items():
            if not v:
                missing[k] += 1
        if row["inbound"] == "False":
            brands[row["author_id"]] += 1
            if row["author_id"] == BRAND:
                support[row["tweet_id"]] = row
        elif row["inbound"] == "True":
            totals["inbound_rows"] += 1
    print(f"Raw rows: {totals['raw_rows']:,}; {BRAND} replies: {len(support):,}", flush=True)
    parent_ids = {r["in_response_to_tweet_id"] for r in support.values() if r["in_response_to_tweet_id"]}
    customers = {}
    for row in rows(args.archive):
        if row["inbound"] == "True" and (row["tweet_id"] in parent_ids or row["in_response_to_tweet_id"] in support):
            customers[row["tweet_id"]] = row
    nodes = support | customers
    replies = defaultdict(list)
    for row in support.values():
        parent = row["in_response_to_tweet_id"]
        if parent in customers:
            replies[parent].append(row)
    totals["brand_support_rows"] = len(support)
    totals["linked_customer_rows"] = len(customers)
    totals["customer_rows_with_brand_reply"] = len(replies)
    print(f"Linked customer rows: {len(customers):,}; with direct reply: {len(replies):,}", flush=True)
    candidates = []
    for customer_id, responses in replies.items():
        customer = customers[customer_id]
        message = clean(customer["text"])
        fingerprint = key(message)
        if len(fingerprint.split()) < 3:
            drops["empty_or_fewer_than_three_words"] += 1
            continue
        try:
            when = timestamp(customer)
            valid = [(timestamp(r), r) for r in responses if key(clean(r["text"])) and timestamp(r) >= when]
        except ValueError:
            drops["invalid_timestamp"] += 1
            continue
        if not valid:
            drops["no_nonempty_chronological_reply"] += 1
            continue
        _, reply = min(valid, key=lambda p: (p[0], p[1]["tweet_id"]))
        context, seen = [], {customer_id}
        ancestor = customer["in_response_to_tweet_id"]
        truncated = False
        while ancestor:
            if ancestor in seen or ancestor not in nodes:
                truncated = True
                break
            prev = nodes[ancestor]
            if prev["inbound"] == "True" and prev["author_id"] != customer["author_id"]:
                truncated = True
                break
            try:
                if timestamp(prev) > when:
                    truncated = True
                    break
            except ValueError:
                truncated = True
                break
            seen.add(ancestor)
            context.append(prev)
            ancestor = prev["in_response_to_tweet_id"]
        if truncated:
            # Keep only complete visible chains, to avoid ambiguous roots and leakage.
            drops["incomplete_or_inconsistent_thread"] += 1
            continue
        root = context[-1]["tweet_id"] if context else customer_id
        prior = [{"role": "customer" if r["inbound"] == "True" else "support", "text": clean(r["text"])}
                 for r in reversed(context[:6])]
        prior = [p for p in prior if p["text"]]
        candidates.append({
            "thread_id": root, "customer_tweet_id": customer_id, "support_tweet_id": reply["tweet_id"],
            "created_at": when.isoformat(), "customer_text": message,
            "prior_context": json.dumps(prior, ensure_ascii=False), "historical_reply": clean(reply["text"]),
            "context_truncated": str(len(context) > 6).lower(),
            "attachment_or_link": str(bool(re.search(r"\[URL\]|\b(?:screenshot|attached|attachment|photo|picture)\b", message, re.I))).lower(),
            "_author": customer["author_id"], "_key": fingerprint,
            "_prior_count": len(prior), "_reply_at": timestamp(reply).isoformat(),
        })
    rng = random.Random(SEED)
    candidates.sort(key=lambda r: r["customer_tweet_id"])
    rng.shuffle(candidates)
    unique = []
    seen_threads, seen_messages = set(), set()
    for r in candidates:
        if r["thread_id"] in seen_threads:
            drops["extra_examples_from_same_thread"] += 1
            continue
        if r["_key"] in seen_messages:
            drops["duplicate_normalized_customer_message"] += 1
            continue
        unique.append(r)
        seen_threads.add(r["thread_id"])
        seen_messages.add(r["_key"])
    unique.sort(key=lambda r: r["created_at"])
    boundary = unique[int(len(unique)*.8)]["created_at"]
    later = [r for r in unique if r["created_at"] >= boundary]
    evaluation = rng.sample(later, 50)
    eval_authors = {r["_author"] for r in evaluation}
    earlier = [r for r in unique if r["created_at"] < boundary and r["_reply_at"] < boundary and r["_author"] not in eval_authors]
    history = rng.sample(earlier, 1000)
    for sample in (history, evaluation):
        sample.sort(key=lambda r: r["created_at"])
    assert not ({r["thread_id"] for r in history} & {r["thread_id"] for r in evaluation})
    assert not ({r["_key"] for r in history} & {r["_key"] for r in evaluation})
    assert not ({r["_author"] for r in history} & eval_authors)
    assert max(r["_reply_at"] for r in history) < min(r["created_at"] for r in evaluation)
    clean_dir, eda_dir = ROOT / "clean_data", ROOT / "EDA"
    for r in evaluation:
        r["label_status"] = "pending_review"
    eval_path = clean_dir / "evaluation_50.csv"
    # Never overwrite reviewed labels on reruns unless explicitly removed.
    if eval_path.exists():
        with eval_path.open(newline="", encoding="utf-8") as f:
            existing = list(csv.DictReader(f))
        if any(r.get("label_status") != "pending_review" for r in existing):
            assert [r["customer_tweet_id"] for r in existing] == [r["customer_tweet_id"] for r in evaluation], "Existing labels differ from regenerated sample"
            evaluation = existing
    write_csv(eda_dir / "brand_counts.csv", [{"brand": b,"outbound_tweets": n} for b,n in brands.most_common()], ["brand","outbound_tweets"])
    signals = {name: sum(bool(re.search(pattern,r["customer_text"], re.I)) for r in history) for name,pattern in INTENTS.items()}
    signals["no_keyword_match"] = sum(not any(re.search(p,r["customer_text"],re.I) for p in INTENTS.values()) for r in history)
    def describe(records):
        counts = [len(r["customer_text"].split()) for r in records]
        return {"rows":len(records), "first_message_at":min(r["created_at"] for r in records),
                "last_message_at":max(r["created_at"] for r in records),
                "median_customer_words":statistics.median(counts),
                "multi_turn_with_prior_context":sum(r["prior_context"]!="[]" for r in records),
                "attachment_or_link":sum(r["attachment_or_link"]=="true" for r in records),
                "context_truncated":sum(r["context_truncated"]=="true" for r in records)}
    stats = {"source":"https://www.kaggle.com/datasets/thoughtvector/customer-support-on-twitter",
             "seed":SEED,"brand":BRAND,"raw_counts":dict(totals),"raw_empty_fields":dict(missing),
             "top_brands":dict(brands.most_common(10)),"excluded":dict(drops),"eligible_unique_threads":len(unique),
             "temporal_split":boundary,"history":describe(history),"evaluation":describe(evaluation),
             "keyword_signals_nonexclusive":signals}
    print(json.dumps(stats,indent=2),flush=True)
    from enrich_threads import run
    run(args.archive, history, evaluation, earlier, boundary, clean_dir, eda_dir, stats)

if __name__ == "__main__":
    main()
