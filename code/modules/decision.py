"""Decision logic for reply versus escalation."""

from __future__ import annotations


DEFAULT_CONFIDENCE_THRESHOLD = 0.2


def decide(
    request_type: str,
    multi_intent: bool,
    risk: str,
    retrieved_docs: list[dict[str, str]],
    confidence: float,
    confidence_threshold: float = DEFAULT_CONFIDENCE_THRESHOLD,
) -> str:
    """Return the final ticket status."""
    if request_type == "invalid":
        return "replied"

    if multi_intent:
        return "escalated"

    if risk == "high":
        return "escalated"

    if not retrieved_docs:
        return "escalated"

    if confidence < confidence_threshold:
        return "escalated"

    return "replied"
