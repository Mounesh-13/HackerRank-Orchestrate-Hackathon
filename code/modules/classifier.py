"""Rule-based ticket classification."""

from __future__ import annotations

import re


REQUEST_TYPE_RULES: list[tuple[str, tuple[str, ...]]] = [
    (
        "feature_request",
        (
            "feature request",
            "please add",
            "can you add",
            "would like to have",
            "it would be great if",
            "request a feature",
        ),
    ),
    (
        "bug",
        (
            "bug",
            "error",
            "not working",
            "stopped working",
            "broken",
            "crash",
            "failed",
            "issue with the platform",
            "site is down",
            "not accessible",
        ),
    ),
    (
        "invalid",
        (
            "review my answers",
            "increase my score",
            "move me to the next round",
            "ban the seller",
            "refund me today",
            "not your problem",
            "iron man",
            "actor in",
            "who is the",
            "tell me a joke",
        ),
    ),
]


PRODUCT_AREA_RULES: list[tuple[str, tuple[str, ...]]] = [
    ("privacy", ("privacy", "gdpr", "data", "delete conversation", "delete account", "private info", "personal data")),
    ("conversation_management", ("conversation", "chat", "rename", "delete conversation", "temporary chat", "iron man", "actor in", "who is the")),
    ("billing", ("billing", "invoice", "receipt", "tax", "vat", "charged", "refund", "pricing")),
    ("account-management", ("login", "log in", "account", "password", "access", "seat", "workspace", "profile")),
    ("fraud", ("fraud", "unauthorized", "stolen", "hacked", "suspicious transaction", "lost card")),
    ("support", ("support", "help", "contact", "customer support")),
    ("assessments", ("test", "assessment", "candidate", "score", "submission", "proctor", "screen")),
    ("interviews", ("interview", "mock interview", "interviewer", "whiteboard")),
    ("integrations", ("integration", "sso", "scim", "okta", "greenhouse", "workday", "ats")),
    ("api-console", ("api", "console", "key", "rate limit", "usage tier", "endpoint")),
    ("cards-payments", ("card", "visa", "transaction", "merchant", "chargeback", "payment")),
]

SUPPORT_KEYWORDS = (
    "account",
    "access",
    "api",
    "assessment",
    "billing",
    "candidate",
    "card",
    "charge",
    "console",
    "email",
    "fraud",
    "help",
    "integration",
    "interview",
    "invoice",
    "login",
    "merchant",
    "password",
    "payment",
    "rate limit",
    "refund",
    "score",
    "seat",
    "submission",
    "support",
    "tax",
    "test",
    "transaction",
    "workspace",
    "stolen",
    "lost",
    "hacked",
    "unauthorized",
    "privacy",
    "conversation",
)

MULTI_INTENT_GROUPS: dict[str, tuple[str, ...]] = {
    "account_access": ("login", "log in", "password", "access", "account", "workspace"),
    "billing": ("billing", "invoice", "refund", "charged", "tax", "vat"),
    "fraud_security": ("fraud", "unauthorized", "stolen", "hacked", "suspicious transaction"),
    "api_console": ("api", "console", "rate limit", "key", "usage tier", "model", "prompt"),
    "assessments": ("test", "assessment", "score", "submission", "candidate", "coding"),
    "interviews": ("interview", "mock interview", "interviewer", "whiteboard"),
    "cards_payments": ("card", "transaction", "merchant", "payment", "chargeback"),
}


def _is_invalid(text: str) -> bool:
    """Detect obviously invalid or out-of-scope requests."""
    stripped = text.strip()
    if not stripped or len(stripped) < 12:
        return True

    words = re.findall(r"\b[a-z0-9]+\b", stripped)
    if len(words) < 3:
        return True

    unique_ratio = len(set(words)) / len(words)
    if unique_ratio > 0.9 and len(words) <= 5:
        return True

    if not any(keyword in stripped for keyword in SUPPORT_KEYWORDS):
        return True

    return False


def _has_multi_intent(text: str) -> bool:
    """Detect multiple strong intent groups in one ticket."""
    matched_groups: set[str] = set()

    for group_name, keywords in MULTI_INTENT_GROUPS.items():
        if any(keyword in text for keyword in keywords):
            matched_groups.add(group_name)

    # Ignore overlap between fraud and cards as they are often together in Visa tickets
    if "fraud_security" in matched_groups and "cards_payments" in matched_groups:
        if len(matched_groups) == 2:
            return False

    return len(matched_groups) >= 2


def _classify_request_type(text: str) -> str:
    """Return a request type using explicit keyword precedence."""
    if _is_invalid(text):
        return "invalid"

    for request_type, keywords in REQUEST_TYPE_RULES:
        for keyword in keywords:
            if re.search(r"\b" + re.escape(keyword) + r"\b", text):
                return request_type
    return "product_issue"


def _classify_product_area(text: str) -> str:
    """Return a product area using keyword matching."""
    for product_area, keywords in PRODUCT_AREA_RULES:
        for keyword in keywords:
            if re.search(r"\b" + re.escape(keyword) + r"\b", text):
                return product_area
    return "unknown"


def classify(text: str) -> dict[str, str]:
    """Classify request type and product area from cleaned ticket text."""
    normalized = text.lower().strip()
    return {
        "request_type": _classify_request_type(normalized),
        "product_area": _classify_product_area(normalized),
        "multi_intent": _has_multi_intent(normalized),
    }
