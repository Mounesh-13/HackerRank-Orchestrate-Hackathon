"""Grounded response generation from retrieved documents."""

from __future__ import annotations

import re


MAX_SENTENCES = 2
MAX_RESPONSE_CHARS = 600
STOPWORDS = {
    "a",
    "an",
    "and",
    "are",
    "as",
    "at",
    "be",
    "but",
    "by",
    "for",
    "from",
    "how",
    "i",
    "if",
    "in",
    "is",
    "it",
    "my",
    "of",
    "on",
    "or",
    "please",
    "the",
    "this",
    "to",
    "was",
    "what",
    "when",
    "where",
    "why",
    "with",
}


def _split_sentences(text: str) -> list[str]:
    """Split text into simple sentence-like chunks."""
    parts = re.split(r"(?<=[.!?])\s+", text.strip())
    return [part.strip() for part in parts if part.strip()]


def _select_sentences(docs: list[dict[str, str]], query: str) -> list[str]:
    """Select the two most relevant sentences using natural keyword overlap."""
    query_keywords = set(_extract_keywords(query, limit=15))
    
    all_scored_sentences: list[tuple[float, int, int, str]] = []
    seen_text = set()

    for doc_idx, doc in enumerate(docs):
        sentences = _split_sentences(doc.get("content", ""))
        for sent_idx, sentence in enumerate(sentences):
            clean_s = sentence.strip()
            if not clean_s or clean_s.lower() in seen_text:
                continue
            seen_text.add(clean_s.lower())

            # Quality constraint: ignore very short fragments
            if len(clean_s.split()) < 6:
                continue

            sentence_words = set(re.findall(r"\b[a-z0-9]+\b", clean_s.lower()))
            overlap_count = len(query_keywords & sentence_words)
            
            # Store (overlap_count, doc_idx, sent_idx, text)
            # Higher overlap wins. If equal, higher doc rank (lower index) wins.
            all_scored_sentences.append((float(overlap_count), doc_idx, sent_idx, clean_s))

    # Deterministic sort: overlap DESC, doc rank ASC, sentence pos ASC
    all_scored_sentences.sort(key=lambda x: (-x[0], x[1], x[2]))

    # Select top 2 unique sentences
    return [s for _, _, _, s in all_scored_sentences[:2]]


def _extract_keywords(query: str, limit: int = 5) -> list[str]:
    """Extract up to 3-5 stable keywords from the query."""
    words = re.findall(r"\b[a-z0-9][a-z0-9._/%-]*\b", query.lower())
    keywords: list[str] = []

    for word in words:
        if word in STOPWORDS or len(word) < 3:
            continue
        if word not in keywords:
            keywords.append(word)
        if len(keywords) >= limit:
            break

    return keywords


def _validated_response(response: str, docs: list[dict[str, str]]) -> dict[str, str] | None:
    """Validate that a response is short, non-empty, and grounded in docs."""
    cleaned_response = response.strip()
    if not cleaned_response:
        return {
            "response": "I could not produce a sufficiently grounded response from the provided support corpus, so this request should be escalated.",
            "justification": "Response validation failed because no grounded response text was available.",
        }

    if len(cleaned_response) > MAX_RESPONSE_CHARS:
        return {
            "response": "I could not produce a sufficiently grounded response from the provided support corpus, so this request should be escalated.",
            "justification": "Response validation failed because the extracted response was too long.",
        }

    doc_contents = [doc.get("content", "") for doc in docs]
    for sentence in _split_sentences(cleaned_response):
        if sentence not in doc_contents and not any(sentence in content for content in doc_contents):
            return {
                "response": "I could not produce a sufficiently grounded response from the provided support corpus, so this request should be escalated.",
                "justification": "Response validation failed because the response text could not be verified against retrieved documents.",
            }

    return None


def _trim_response_sentences(response: str, limit: int = MAX_SENTENCES) -> str:
    """Trim the final response to at most the configured number of sentences."""
    sentences = _split_sentences(response)
    return " ".join(sentences[:limit]).strip()


def _detect_issue_type(query: str) -> str:
    """Detect the specific category of user issue from the query text."""
    normalized = query.lower()
    if "login" in normalized or "password" in normalized or "access" in normalized:
        return "account access issue"
    if "payment" in normalized or "billing" in normalized or "charge" in normalized:
        return "billing issue"
    if "assessment" in normalized or "test" in normalized or "candidate" in normalized:
        return "test/assessment issue"
    if "privacy" in normalized or "data" in normalized or "personal" in normalized:
        return "privacy concern"
    return "user request"


def generate_response(
    docs: list[dict[str, str]],
    query: str,
    request_type: str = "product_issue",
) -> dict[str, str]:
    """Generate an extractive response and intent-based justification from retrieved docs."""
    if request_type == "invalid":
        return {
            "response": "This request does not relate to supported services. Please provide a valid support issue.",
            "justification": "Classified as invalid due to lack of support-related keywords.",
        }

    if not docs:
        return {
            "response": "I could not find supporting documentation in the provided corpus for this request.",
            "justification": "No supporting documents were retrieved from the local corpus.",
        }

    sentences = _select_sentences(docs, query)
    if not sentences:
        response = "I found related documents, but I could not extract a reliable answer from them."
    else:
        response = " ".join(sentences)

    response = _trim_response_sentences(response)

    validation_failure = _validated_response(response, docs)
    if validation_failure is not None:
        return validation_failure

    # Task: Simplify justification to a generic but relevant message
    justification = "Answer based on relevant support documentation for this issue."

    return {"response": response, "justification": justification}
