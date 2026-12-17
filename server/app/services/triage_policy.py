"""Auditable ticket taxonomy, Jev question definitions and routing rules."""
from typing import Literal

from pydantic import BaseModel, Field

MODEL = "jev-1.16.0"
INTENT_PROBABILITY_THRESHOLD = 0.60
YES_THRESHOLD = 0.70
NO_THRESHOLD = 0.30
Intent = Literal["delivery", "order", "prime_digital", "refund_return", "payment", "account", "product_issue", "other"]
Urgency = Literal["low", "normal", "high"]
Action = Literal["auto_handle", "escalate"]

INTENT_CRITERIA = {
    "delivery": "Shipping, tracking, missed delivery, lost parcels, courier handling or delivery location.",
    "order": "Placing an order, checkout, cancellation, pickup, or order availability before shipment.",
    "prime_digital": "Prime membership benefits or content, Kindle software, streaming, app or website functionality.",
    "refund_return": "Return, exchange, replacement, or refund process for an ordinary purchase, excluding disputed charges.",
    "payment": "Billing, duplicate or unrecognized charges, payment methods, or disputed financial transactions.",
    "account": "Login, password, account access, personal account settings or account-related callbacks.",
    "product_issue": "Physical product damage, defects, condition, compatibility, or questions about an authorized seller.",
}
URGENCY_LEVELS = {
    "low": "Acknowledgement, resolved issue, suggestion or general information without time pressure.",
    "normal": "An unresolved ordinary support issue that needs attention but has no significant immediate consequence.",
    "high": "An active disputed charge, security concern, repeated/prolonged failed delivery, urgent deadline or other material time-sensitive unresolved issue.",
}

QUESTIONS = {
    "intent": {
        "type": "choice",
        "instructions": "What is the customer's primary support topic in `customer_message`, interpreted using the earlier `prior_context` when needed?",
        "criteria": INTENT_CRITERIA,
    },
    "intent_fits": {
        "type": "noul",
        "instructions": "Does the current customer message, interpreted using earlier context, concern any of these support topics: shipping/delivery, ordering, Prime/digital services, returns/refunds, payment, account access/settings, physical product condition or compatibility, or seller information?",
    },
    "urgency": {
        "type": "score",
        "instructions": "How time-sensitive is the unresolved issue or request in `customer_message`, considering `prior_context`?",
        "criteria": list(URGENCY_LEVELS.values()),
    },
    "account_access_needed": {
        "type": "noul",
        "instructions": "Does satisfying the current customer's request require inspecting or changing that customer's private account, order, shipment, subscription, or transaction records?",
    },
    "payment_dispute": {
        "type": "noul",
        "instructions": "Is the customer reporting an active disputed or unauthorized payment, such as an unexpected or duplicate charge?",
    },
    "human_requested": {
        "type": "noul",
        "instructions": "Does the customer explicitly request to speak to a human support agent, supervisor, or manager?",
    },
    "repeated_failure": {
        "type": "noul",
        "instructions": "Does the current issue remain unresolved after repeated or failed support attempts, as indicated by the conversation?",
    },
    "missing_essential_evidence": {
        "type": "noul",
        "instructions": "Does the customer refer to a specific image, attachment, document or linked material whose missing contents are essential to understanding the current request?",
        "criteria": {
            "true": "The customer refers to evidence that must be inspected to understand the issue, but its contents are not supplied.",
            "false": "The message is understandable from its text and earlier context; general guidance or clarification is possible.",
        },
    },
    "current_fact_required": {
        "type": "noul",
        "instructions": "Is the customer asking to verify a specific present-day external fact about the service, a seller, or a product?",
        "criteria": {
            "true": "The customer asks whether a specific seller is currently authorized, whether a service is currently down, or requests confirmation of another concrete external fact that changes over time.",
            "false": "The customer requests general instructions, general information, an explanation, clarification, or an action on their own account or order.",
        },
    },
}
RISK_REASONS = {
    "account_access_needed": "Private account/order lookup or action is needed",
    "payment_dispute": "Active payment dispute needs investigation",
    "human_requested": "Customer explicitly requested human support",
    "repeated_failure": "Previous support attempts have failed",
    "missing_essential_evidence": "Essential referenced evidence is unavailable",
    "current_fact_required": "Current external fact needs verification",
}


class TriageJudgments(BaseModel):
    candidate_intent: Literal["delivery", "order", "prime_digital", "refund_return", "payment", "account", "product_issue"]
    intent_probabilities: dict[str, float]
    intent_fits_probability: float = Field(ge=0, le=1)
    urgency_probabilities: dict[str, float]
    risk_probabilities: dict[str, float]


class TriageResult(BaseModel):
    model: str
    intent: Intent
    urgency: Urgency
    action: Action
    reasons: list[str]
    judgments: TriageJudgments
    input_tokens: int
    output_tokens: int


def decide(judgments: TriageJudgments, model: str, input_tokens: int, output_tokens: int) -> TriageResult:
    """Use Jev's observable judgments; the application alone chooses the route."""
    reasons = []
    fit = judgments.intent_fits_probability
    primary_probability = judgments.intent_probabilities[judgments.candidate_intent]
    if fit >= YES_THRESHOLD and primary_probability >= INTENT_PROBABILITY_THRESHOLD:
        intent = judgments.candidate_intent
    else:
        intent = "other"
        if NO_THRESHOLD < fit < YES_THRESHOLD or (fit >= YES_THRESHOLD and primary_probability < INTENT_PROBABILITY_THRESHOLD):
            reasons.append("Intent is uncertain")

    # Choose the most likely rubric level, preferring higher urgency on ties.
    urgency = max(URGENCY_LEVELS, key=lambda level: (judgments.urgency_probabilities[level],
                                                    list(URGENCY_LEVELS).index(level)))
    if urgency == "high":
        reasons.append("High urgency")
    elif judgments.urgency_probabilities["high"] >= NO_THRESHOLD:
        reasons.append("Potential high urgency needs review")

    for signal, description in RISK_REASONS.items():
        probability = judgments.risk_probabilities[signal]
        if probability >= YES_THRESHOLD:
            reasons.append(description)
        elif probability > NO_THRESHOLD:
            reasons.append(f"Uncertain: {description}")

    return TriageResult(
        model=model,
        intent=intent,
        urgency=urgency,
        action="escalate" if reasons else "auto_handle",
        reasons=reasons or ["No escalation trigger detected; safe draft/clarification only"],
        judgments=judgments,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
    )
