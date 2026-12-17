"""Expand selected roots into all available AmazonHelp/customer messages.

The temporary SQLite index is deleted automatically. No external model API calls.
"""
import json
import random
import re
import sqlite3
import tempfile
from collections import Counter, defaultdict, deque
from pathlib import Path
from functools import lru_cache

from lingua import LanguageDetectorBuilder
from prepare_data import BRAND, SEED, FIELD_NAMES, INTENTS, clean, key, rows, timestamp, write_csv

LANG_FIELDS = ["language", "language_confidence", "reply_language", "reply_language_confidence"]
PAIR_FIELDS = FIELD_NAMES + LANG_FIELDS
THREAD_FIELDS = ["thread_id", "tweet_id", "parent_tweet_id", "role", "created_at",
                 "text", "language", "language_confidence", "unavailable_reply_ids",
                 "out_of_scope_reply_ids"]
LABEL_FIELDS = ["intent", "urgency", "expected_action", "escalation_reason", "label_status"]


def build_index(db, archive):
    db.row_factory = sqlite3.Row
    db.executescript("""
        PRAGMA journal_mode=OFF;
        PRAGMA synchronous=OFF;
        CREATE TABLE tweets (
            tweet_id TEXT PRIMARY KEY, author TEXT, inbound TEXT,
            created_at TEXT, text TEXT, parent TEXT, responses TEXT
        ) WITHOUT ROWID;
    """)
    batch = []
    for r in rows(archive):
        batch.append(tuple(r[k] for k in ("tweet_id","author_id","inbound","created_at","text",
                                          "in_response_to_tweet_id","response_tweet_id")))
        if len(batch) == 10000:
            db.executemany("INSERT OR IGNORE INTO tweets VALUES (?,?,?,?,?,?,?)", batch)
            batch.clear()
    db.executemany("INSERT OR IGNORE INTO tweets VALUES (?,?,?,?,?,?,?)", batch)
    db.execute("CREATE INDEX parent_idx ON tweets(parent)")
    db.commit()


def expand(db, root, author):
    """Follow parent edges and explicit response IDs, keeping only the selected participants."""
    first = db.execute("SELECT * FROM tweets WHERE tweet_id=?", (root,)).fetchone()
    if first is None:
        raise ValueError(f"Missing root {root}")
    queue, seen, collected = deque([(first, "")]), set(), []
    while queue:
        r, inferred_parent = queue.popleft()
        if r["tweet_id"] in seen:
            continue
        seen.add(r["tweet_id"])
        if not ((r["inbound"] == "True" and r["author"] == author)
                or (r["inbound"] == "False" and r["author"] == BRAND)):
            continue
        current = dict(r)
        current["parent"] = r["parent"] or inferred_parent
        current["time"] = timestamp(r).isoformat()
        current["clean"] = clean(r["text"])
        current["missing"], current["external"] = [], []
        collected.append(current)
        children = db.execute("SELECT * FROM tweets WHERE parent=?", (r["tweet_id"],)).fetchall()
        queue.extend((c, "") for c in children)
        for response_id in filter(None, (r["responses"] or "").split(",")):
            child = db.execute("SELECT * FROM tweets WHERE tweet_id=?", (response_id,)).fetchone()
            if child is None:
                current["missing"].append(response_id)
            elif ((child["inbound"] == "True" and child["author"] == author)
                  or (child["inbound"] == "False" and child["author"] == BRAND)) and child["parent"] in ("", r["tweet_id"]) and response_id != root:
                queue.append((child, r["tweet_id"]))
            else:
                current["external"].append(response_id)
    return sorted(collected, key=lambda r: (r["time"], int(r["tweet_id"])))


def make_detector():
    # Offline compact models. Confidence is a heuristic, not a calibrated probability.
    detector = LanguageDetectorBuilder.from_all_languages().with_low_accuracy_mode().build()
    @lru_cache(maxsize=16000)
    def detect(text):
        value = re.sub(r"\[(?:USER|URL|EMAIL|NUMBER)\]|@AmazonHelp", " ", text, flags=re.I)
        if sum(c.isalpha() for c in value) < 5:
            return "und", ""
        scores = detector.compute_language_confidence_values(value)
        if not scores:
            return "und", ""
        best = scores[0]
        margin = best.value - (scores[1].value if len(scores) > 1 else 0)
        code = best.language.iso_code_639_1.name.lower()
        return (code if best.value >= .55 and margin >= .15 else "und"), f"{best.value:.4f}"
    return detect


def export_messages(thread_id, messages, detect):
    result = []
    for r in messages:
        lang, score = detect(r["clean"])
        result.append({"thread_id": thread_id, "tweet_id": r["tweet_id"],
                       "parent_tweet_id": r["parent"], "role": "customer" if r["inbound"] == "True" else "support",
                       "created_at": r["time"], "text": r["clean"], "language": lang,
                       "language_confidence": score, "unavailable_reply_ids": ",".join(r["missing"]),
                       "out_of_scope_reply_ids": ",".join(r["external"])})
    return result


def pair(thread_id, messages, customer_id, support_id):
    by_id = {r["tweet_id"]: r for r in messages}
    customer, support = by_id[customer_id], by_id[support_id]
    ancestor, seen, prior = customer["parent_tweet_id"], {customer_id}, []
    while ancestor and ancestor in by_id and ancestor not in seen:
        r = by_id[ancestor]
        if r["created_at"] > customer["created_at"]:
            break
        prior.append({k:r[k] for k in ("tweet_id","role","text","language")})
        seen.add(ancestor)
        ancestor = r["parent_tweet_id"]
    return {"thread_id":thread_id, "customer_tweet_id":customer_id, "support_tweet_id":support_id,
            "created_at":customer["created_at"], "customer_text":customer["text"],
            "prior_context":json.dumps(list(reversed(prior)),ensure_ascii=False),
            "historical_reply":support["text"], "context_truncated":str(bool(ancestor)).lower(),
            "attachment_or_link":str(bool(re.search(r"\[URL\]|\b(?:screenshot|attached|attachment|photo|picture)\b",customer["text"],re.I))).lower(),
            "language":customer["language"], "language_confidence":customer["language_confidence"],
            "reply_language":support["language"], "reply_language_confidence":support["language_confidence"]}


def run(archive, history, evaluation, earlier, boundary, clean_dir, eda_dir, stats):
    print("Building temporary thread index...", flush=True)
    with tempfile.TemporaryDirectory(prefix="support-agent-threads-") as temp, sqlite3.connect(Path(temp)/"tweets.sqlite") as db:
        build_index(db, archive)
        print("Reconstructing complete available threads...", flush=True)
        detect = make_detector()
        eval_full, eval_pairs = [], []
        eval_fingerprints = set()
        for seed in evaluation:
            actual = db.execute("SELECT author FROM tweets WHERE tweet_id=?", (seed["customer_tweet_id"],)).fetchone()
            full = expand(db, seed["thread_id"], actual["author"])
            exported = export_messages(seed["thread_id"], full, detect)
            eval_full.extend(exported)
            eval_fingerprints.update(key(r["text"]) for r in exported if r["role"]=="customer" and key(r["text"]))
            new = pair(seed["thread_id"], exported, seed["customer_tweet_id"], seed["support_tweet_id"])
            new.update({k:seed.get(k,"") for k in LABEL_FIELDS})
            def context_content(value):
                return [(r["role"], r["text"]) for r in json.loads(value)]
            if context_content(seed["prior_context"]) != context_content(new["prior_context"]):
                # Changed context may invalidate an existing annotation.
                if seed.get("label_status") != "pending_review":
                    new["label_status"] = "ai_draft_needs_human_review"
            eval_pairs.append(new)
        reserves = sorted(earlier, key=lambda r:r["customer_tweet_id"])
        random.Random(SEED+1).shuffle(reserves)
        candidates = history + reserves
        historical_full, historical_pairs, accepted = [], [], set()
        rejected = Counter()
        eval_tweet_ids = {r["tweet_id"] for r in eval_full}
        for seed in candidates:
            root = seed["thread_id"]
            if root in accepted:
                continue
            full = expand(db, root, seed["_author"])
            if any(r["time"] >= boundary for r in full):
                rejected["thread_crosses_temporal_split"] += 1
                continue
            if any(r["tweet_id"] in eval_tweet_ids or
                   (r["inbound"]=="True" and key(r["clean"]) in eval_fingerprints) for r in full):
                rejected["overlaps_evaluation"] += 1
                continue
            exported = export_messages(root, full, detect)
            by_id = {r["tweet_id"]:r for r in exported}
            support_by_customer = defaultdict(list)
            for r in exported:
                customer = by_id.get(r["parent_tweet_id"])
                if r["role"]=="support" and customer and customer["role"]=="customer" and r["created_at"]>=customer["created_at"] and key(r["text"]):
                    support_by_customer[customer["tweet_id"]].append(r)
            for customer_id, replies in support_by_customer.items():
                if len(key(by_id[customer_id]["text"]).split()) < 3:
                    continue
                # One pair per customer message, earliest substantive direct response.
                r = min(replies,key=lambda r:(r["created_at"],int(r["tweet_id"])))
                historical_pairs.append(pair(root, exported, customer_id, r["tweet_id"]))
            historical_full.extend(exported)
            accepted.add(root)
            if len(accepted)%250==0:
                print(f"Expanded {len(accepted)} historical threads",flush=True)
            if len(accepted)==1000:
                break
        assert len(accepted)==1000 and len(eval_pairs)==50
        assert not ({r["thread_id"] for r in historical_full}&{r["thread_id"] for r in eval_full})
        assert not ({r["tweet_id"] for r in historical_full}&eval_tweet_ids)
        assert max(r["created_at"] for r in historical_full)<boundary<=min(r["created_at"] for r in eval_pairs)
        assert len({r["tweet_id"] for r in historical_full})==len(historical_full)
        assert len({r["tweet_id"] for r in eval_full})==len(eval_full)
        historical_pairs.sort(key=lambda r:(r["created_at"],r["customer_tweet_id"]))
        for records in (historical_full,eval_full):
            records.sort(key=lambda r:(int(r["thread_id"]),r["created_at"],int(r["tweet_id"])))
        write_csv(clean_dir/"historical_conversations.csv",historical_pairs,PAIR_FIELDS)
        write_csv(clean_dir/"historical_threads.csv",historical_full,THREAD_FIELDS)
        write_csv(clean_dir/"evaluation_50.csv",eval_pairs,PAIR_FIELDS+LABEL_FIELDS)
        write_csv(clean_dir/"evaluation_threads.csv",eval_full,THREAD_FIELDS)
        def describe(full,pairs):
            sizes = Counter(r["thread_id"] for r in full)
            customer_langs = Counter(r["language"] for r in full if r["role"]=="customer")
            return {"threads":len(sizes),"messages":len(full),"pairs":len(pairs),
                    "threads_with_more_than_two_messages":sum(n>2 for n in sizes.values()),
                    "longest_thread":max(sizes.values()),"customer_languages":dict(customer_langs),
                    "messages_with_unavailable_reply_refs":sum(bool(r["unavailable_reply_ids"]) for r in full)}
        stats["expanded_history"]=describe(historical_full,historical_pairs)
        stats["expanded_evaluation"]=describe(eval_full,eval_pairs)
        stats["expansion_rejected"]=dict(rejected)
        counts = Counter((split,r["language"]) for split, records in (("history",historical_full),("evaluation",eval_full)) for r in records if r["role"]=="customer")
        write_csv(eda_dir/"language_counts.csv",[{"split":s,"language":l,"customer_messages":n} for (s,l),n in sorted(counts.items())],["split","language","customer_messages"])
        signals = {name:sum(bool(re.search(pattern,r["customer_text"],re.I)) for r in historical_pairs) for name,pattern in INTENTS.items()}
        signals["no_keyword_match"]=sum(not any(re.search(p,r["customer_text"],re.I) for p in INTENTS.values()) for r in historical_pairs)
        stats["expanded_keyword_signals_nonexclusive"]=signals
        write_csv(eda_dir/"intent_signals.csv",[{"candidate_intent":name,"keyword_matches":n} for name,n in signals.items()],["candidate_intent","keyword_matches"])
        (eda_dir/"summary.json").write_text(json.dumps(stats,indent=2),encoding="utf-8")
        print(json.dumps({k:stats[k] for k in ("expanded_history","expanded_evaluation","expansion_rejected")},indent=2),flush=True)
