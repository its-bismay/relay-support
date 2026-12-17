"""TypeSafe System One API client, using structured Choice/Score/Noul answers."""
import math
import time

import httpx

from app.core.config import settings
from app.services.triage_policy import (
    INTENT_CRITERIA, MODEL, QUESTIONS, RISK_REASONS, URGENCY_LEVELS,
    TriageJudgments, TriageResult, decide,
)

ENDPOINT = "https://api.typesafe.ai/v1/systemone"
MIN_DELAY = 2.0


class JevAPIError(RuntimeError):
    """No reliable triage decision could be obtained."""


def build_payload(customer_text: str, prior_context: list[dict] | None = None) -> dict:
    if not isinstance(customer_text, str) or not customer_text.strip():
        raise ValueError("Customer message must not be empty")
    if prior_context is not None and (
        not isinstance(prior_context, list)
        or any(
            not isinstance(turn, dict)
            or turn.get("role") not in ("customer", "support")
            or not isinstance(turn.get("text"), str)
            or not turn["text"].strip()
            for turn in prior_context
        )
    ):
        raise ValueError("Prior context must contain ordered customer/support text turns")
    return {
        "model": MODEL,
        "state": {
            "customer_message": customer_text,
            "prior_context": [{"role": turn["role"], "text": turn["text"]} for turn in (prior_context or [])],
        },
        "questions": QUESTIONS,
    }


def probability(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not 0 <= value <= 1:
        raise ValueError("Invalid probability in Jev response")
    return float(value)


def distribution(values, expected_keys):
    if set(values) != set(expected_keys):
        raise ValueError("Unexpected probability labels")
    result = {key: probability(value) for key, value in values.items()}
    if not math.isclose(sum(result.values()), 1.0, abs_tol=0.05):
        raise ValueError("Invalid probability distribution")
    return result


def parse_response(response: dict) -> TriageResult:
    """Validate the response before evaluating routing rules; never invent missing answers."""
    try:
        if response["model"] != MODEL:
            raise ValueError("Unexpected model version")
        answers = response["answers"]
        if set(answers) != set(QUESTIONS):
            raise ValueError("Incomplete or unexpected answers")
        for name, question in QUESTIONS.items():
            if answers[name]["type"] != question["type"]:
                raise ValueError(f"Unexpected answer type for {name}")
        intent = answers["intent"]
        intent_probs = distribution(intent["probabilities"], INTENT_CRITERIA)
        if intent["choice"] not in INTENT_CRITERIA or intent_probs[intent["choice"]] < max(intent_probs.values()) - 1e-6:
            raise ValueError("Invalid selected intent")
        urgency_probs = distribution(answers["urgency"]["probabilities"], {"0", "1", "2"})
        mapped_urgency = {level: urgency_probs[str(i)] for i, level in enumerate(URGENCY_LEVELS)}
        risks = {name: probability(answers[name]["noul"]) for name in RISK_REASONS}
        judgments = TriageJudgments(
            candidate_intent=intent["choice"],
            intent_probabilities=intent_probs,
            intent_fits_probability=probability(answers["intent_fits"]["noul"]),
            urgency_probabilities=mapped_urgency,
            risk_probabilities=risks,
        )
        usage = response["usage"]
        input_tokens, output_tokens = usage["input_tokens"], usage["output_tokens"]
        if any(isinstance(n, bool) or not isinstance(n, int) or n < 0 for n in (input_tokens, output_tokens)):
            raise ValueError("Invalid token usage")
        return decide(judgments, MODEL, input_tokens, output_tokens)
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        raise JevAPIError("Jev returned an invalid triage response; human review is required.") from exc


class JevClient:
    def __init__(self, delay: float = MIN_DELAY):
        key = settings.typesafe_api_key.get_secret_value()
        if not key:
            raise JevAPIError("Set TYPESAFE_API_KEY in the root .env file first.")
        self.client = httpx.Client(
            headers={"Authorization": f"Bearer {key}"},
            timeout=30.0,
        )
        self.delay = max(delay, MIN_DELAY)
        self.last_request: float | None = None

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.client.close()

    def request(self, payload: dict) -> dict:
        # One request for all judgments. No automatic retry: explicit failure
        # avoids exceeding the test budget and never silently permits automation.
        if self.last_request is not None:
            time.sleep(max(0, self.delay - (time.monotonic() - self.last_request)))
        self.last_request = time.monotonic()
        try:
            response = self.client.post(ENDPOINT, json=payload)
        except httpx.TransportError as exc:
            raise JevAPIError(f"TypeSafe connection failed ({type(exc).__name__}); human review is required.") from exc
        if response.status_code != 200:
            raise JevAPIError(f"TypeSafe returned HTTP {response.status_code}; human review is required.")
        try:
            return response.json()
        except ValueError as exc:
            raise JevAPIError("TypeSafe returned invalid JSON; human review is required.") from exc

    def classify(self, customer_text: str, prior_context: list[dict] | None = None) -> TriageResult:
        return parse_response(self.request(build_payload(customer_text, prior_context)))
