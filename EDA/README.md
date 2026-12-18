# AmazonHelp exploratory data analysis

Source: [Customer Support on Twitter](https://www.kaggle.com/datasets/thoughtvector/customer-support-on-twitter), original `twcs/twcs.csv`. AmazonHelp has the largest outbound reply count. The large source archive and intermediate SQLite index are not retained.

## Results

| Metric | Value |
|---|---:|
| Original tweets | 2,811,774 |
| AmazonHelp replies | 169,840 |
| Customer messages with direct brand reply | 154,976 |
| Eligible unique seed threads | 73,726 |
| Historical threads retained | 1,000 |
| Historical messages | 4,281 |
| Historical retrieval message/reply pairs | 1,753 |
| Historical threads with more than two messages | 600 |
| Longest historical thread | 58 messages |
| Evaluation threads / selected cases | 50 |
| Messages in evaluation threads | 203 |

## Cleaning and thread reconstruction

- Match direct replies via `in_response_to_tweet_id`; select distinct seed threads with a fixed random seed (42).
- Reconstruct all available descendants of each selected root using parent IDs and consistent explicit response IDs, including follow-ups without a support reply. Preserve branches with parent IDs. Scope is the original customer and AmazonHelp; unrelated participants and other brands are excluded.
- Store every available turn in chronological order, without the previous six-turn cap. Flag missing reply references and incompatible/out-of-scope references. Source conversations may still be incomplete; missing tweets cannot be recovered.
- Decode HTML, normalize whitespace, preserve original language and emoji, and mask URLs, handles, emails and long numeric sequences. Masking is best-effort, not guaranteed anonymization.
- Keep all messages, including short acknowledgments, in the thread export. For retrieval pairs, require substantive customer text and a direct chronological support reply; choose the earliest substantive direct reply per eligible customer message.
- Historical threads must end before 2017-11-25 01:30:06 UTC. Evaluation cases occur after the cutoff; their full threads are separate. Exclude evaluation authors from historical sampling and reject historical threads overlapping the held-out threads or their normalized customer messages. Replace rejected historical seeds to maintain 1,000 threads (six rejected during expansion).
- Each retrieval/evaluation pair includes only its actual ancestor messages as input context, not subsequent messages.

## Language detection

Offline Lingua 2.2.0 detects each customer and support message independently, using ISO 639-1 language codes. `und` indicates insufficient text or an uncertain result. Confidence is a heuristic score, not a calibrated probability. Low-accuracy mode keeps resource use modest; short messages, code-switching and rare-language predictions are especially noisy. Do not hard-filter retrieval by these predictions.

Historical customer messages include English (1,663), French (102), Spanish (95), Japanese (92), German (55), Portuguese (31), Italian (18), uncertain (151), and other detected languages. See `language_counts.csv` for full counts. These are detector outputs, not verified linguistic annotations.

## Intent exploration

Keyword matches across 1,753 historical retrieval pairs (nonexclusive):

| Candidate intent | Matches |
|---|---:|
| Delivery | 441 |
| Order | 311 |
| Prime/digital service | 210 |
| Refund/return | 111 |
| Payment | 53 |
| Account | 64 |
| Product issue | 27 |
| No keyword match | 877 |

Eight proposed intents: `delivery`, `order`, `prime_digital`, `refund_return`, `payment`, `account`, `product_issue`, `other`. Keyword counts are exploratory signals, not true labels; multilingual and contextual messages make simple keyword rules insufficient.

## Clean data

| File | Contents |
|---|---|
| `../clean_data/historical_threads.csv` | 4,281 messages in 1,000 historical threads, including tweet and parent IDs, role, timestamp, text and language metadata |
| `../clean_data/historical_conversations.csv` | 1,753 customer-response pairs for retrieval; complete prior ancestor context and customer/reply language metadata |
| `../clean_data/evaluation_threads.csv` | 203 messages in the 50 held-out threads; reference only |
| `../clean_data/evaluation_50.csv` | 50 selected evaluation examples with human-verified intent, urgency and expected action labels |

The initial AI-assisted labels were reviewed by a human; all 50 cases are marked `human_verified`. Seventeen are labeled auto-handle, and 33 escalate. The sample is delivery-heavy and insufficient for reliable metrics on rare intents. Do not index either evaluation file or expose historical replies, labels or future messages to the evaluated agent. Its inference inputs are only the selected customer text and prior context.

Escalate account/order-specific actions, monetary disputes, unavailable essential evidence, repeated failures or unverified current information. Auto-handle safe acknowledgments, clarification and generic guidance without claiming account access or completed actions.

## Limitations

This is a deliberately small portfolio sample of historical 2017 Twitter data. Replies are references, not verified resolution or current policy. Very short messages are excluded from retrieval pairs, not from full threads. Missing tweets, unavailable attachments, imperfect masking, language misclassification, duplicated paraphrases and sampling bias remain possible.

## Reproduce

From the project root, with Python and uv installed:

```sh
curl -fL 'https://www.kaggle.com/api/v1/datasets/download/thoughtvector/customer-support-on-twitter' -o /tmp/twcs.zip
uv run --no-project --with-requirements EDA/requirements.txt python EDA/prepare_data.py /tmp/twcs.zip
```

The script recreates the four cleaned CSVs and the EDA summaries. Existing evaluation annotations are preserved when the sample IDs match; changed context marks affected annotations for review. Without the existing evaluation CSV, the same candidate examples are produced with blank labels for review. No embedding or external AI API is used.
