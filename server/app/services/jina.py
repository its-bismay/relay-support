"""Small Jina embeddings client with sequential, rate-limited requests."""
from collections import deque
from email.utils import parsedate_to_datetime
import math
import time

import httpx

from app.core.config import settings
from app.models.support_example import EMBEDDING_DIMENSION

MODEL = "jina-embeddings-v3"
ENDPOINT = "https://api.jina.ai/v1/embeddings"
# Comfortable headroom below the free tier (100 RPM / 100,000 TPM).
REQUESTS_PER_MINUTE = 30
TOKENS_PER_MINUTE = 60_000
WINDOW_SECONDS = 60
MIN_DELAY_SECONDS = 2.0
MAX_ATTEMPTS = 5


def format_customer_context(customer_text: str, prior_context: list[dict]) -> str:
    """Use only the conversation visible when the customer's message arrives."""
    turns = [
        f"{'Customer' if turn['role'] == 'customer' else 'Support'}: {turn['text']}"
        for turn in prior_context
    ]
    turns.append(f"Customer: {customer_text}")
    return "\n".join(turns)


def estimated_tokens(texts: list[str]) -> int:
    # UTF-8 bytes plus overhead deliberately overestimates most text token counts.
    return sum(len(text.encode("utf-8")) + 16 for text in texts)


class RateLimiter:
    def __init__(self, delay: float = MIN_DELAY_SECONDS):
        self.delay = max(delay, MIN_DELAY_SECONDS)
        self.requests: deque[tuple[float, int]] = deque()
        self.last_request: float | None = None

    def wait(self, estimate: int) -> None:
        if estimate > TOKENS_PER_MINUTE:
            raise ValueError("Embedding batch exceeds the local token budget")
        while True:
            now = time.monotonic()
            while self.requests and now - self.requests[0][0] >= WINDOW_SECONDS:
                self.requests.popleft()
            pause = 0.0
            if self.last_request is not None:
                pause = max(pause, self.delay - (now - self.last_request))
            if (
                len(self.requests) >= REQUESTS_PER_MINUTE
                or sum(tokens for _, tokens in self.requests) + estimate > TOKENS_PER_MINUTE
            ):
                pause = max(pause, WINDOW_SECONDS - (now - self.requests[0][0]))
            if pause <= 0:
                self.last_request = now
                return
            time.sleep(pause + 0.05)

    def record(self, tokens: int) -> None:
        self.requests.append((time.monotonic(), tokens))


class JinaEmbeddings:
    def __init__(self, delay: float = MIN_DELAY_SECONDS):
        api_key = settings.jina_api_key.get_secret_value()
        if not api_key:
            raise RuntimeError("Set JINA_API_KEY in the root .env file first.")
        self.client = httpx.Client(
            headers={"Authorization": f"Bearer {api_key}"},
            timeout=60.0,
        )
        self.limiter = RateLimiter(delay)
        self.total_tokens = 0
        self.rate_limit_retries = 0

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.client.close()

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return self._embed(texts, "retrieval.passage")

    def embed_query(self, text: str) -> list[float]:
        return self._embed([text], "retrieval.query")[0]

    def _embed(self, texts: list[str], task: str) -> list[list[float]]:
        if not texts or any(not text.strip() for text in texts):
            raise ValueError("Embedding inputs must be nonempty")
        estimate = estimated_tokens(texts)
        payload = {
            "model": MODEL,
            "task": task,
            "dimensions": EMBEDDING_DIMENSION,
            "normalized": True,
            "embedding_type": "float",
            "truncate": False,
            "input": texts,
        }
        for attempt in range(MAX_ATTEMPTS):
            self.limiter.wait(estimate)
            try:
                response = self.client.post(ENDPOINT, json=payload)
            except httpx.TransportError as error:
                # Authentication errors and certificate errors are not retried.
                self.limiter.record(estimate)
                if isinstance(error, httpx.ConnectError) or attempt == MAX_ATTEMPTS - 1:
                    raise RuntimeError(f"Jina connection failed: {type(error).__name__}") from error
                time.sleep(2 ** (attempt + 1))
                continue

            if response.status_code == 200:
                body = response.json()
                tokens = int(body.get("usage", {}).get("total_tokens", estimate))
                self.limiter.record(tokens)
                self.total_tokens += tokens
                return self._validate(body.get("data", []), len(texts))

            self.limiter.record(estimate)
            status = response.status_code
            if status == 429:
                self.rate_limit_retries += 1
            if status not in (429, 500, 502, 503, 504) or attempt == MAX_ATTEMPTS - 1:
                # Don't log request headers, response body or customer input.
                raise RuntimeError(f"Jina embeddings request failed with HTTP {status}.")
            retry_after = response.headers.get("Retry-After")
            wait = 60.0 if status == 429 else 2.0 ** (attempt + 1)
            if retry_after:
                try:
                    wait = max(wait, float(retry_after))
                except ValueError:
                    try:
                        wait = max(wait, parsedate_to_datetime(retry_after).timestamp() - time.time())
                    except (ValueError, TypeError):
                        pass
            print(f"Jina returned HTTP {status}; retrying after {wait:.0f}s.", flush=True)
            time.sleep(wait)

        raise RuntimeError("Jina retry limit exceeded")

    @staticmethod
    def _validate(items: list[dict], count: int) -> list[list[float]]:
        if len(items) != count:
            raise ValueError("Jina response has an unexpected number of embeddings")
        vectors = {}
        for item in items:
            index = item["index"]
            vector = item["embedding"]
            if (
                index in vectors
                or not isinstance(index, int)
                or not 0 <= index < count
                or len(vector) != EMBEDDING_DIMENSION
                or any(not isinstance(x, (float, int)) or not math.isfinite(x) for x in vector)
                or not math.isclose(math.sqrt(sum(x * x for x in vector)), 1.0, abs_tol=0.01)
            ):
                raise ValueError("Jina returned an invalid embedding")
            vectors[index] = vector
        return [vectors[i] for i in range(count)]
