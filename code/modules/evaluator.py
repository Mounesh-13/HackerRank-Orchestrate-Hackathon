"""Deterministic evaluation against the sample support tickets."""

from __future__ import annotations

import csv
import re
from pathlib import Path

from modules.loader import load_documents
from modules.preprocess import clean_text
from modules.retriever import retrieve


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
    "has",
    "have",
    "how",
    "i",
    "if",
    "in",
    "is",
    "it",
    "its",
    "my",
    "of",
    "on",
    "or",
    "please",
    "that",
    "the",
    "their",
    "this",
    "to",
    "was",
    "we",
    "what",
    "when",
    "where",
    "which",
    "who",
    "why",
    "with",
    "you",
    "your",
}

FIELD_MAP = {
    "status": ("Status", "status"),
    "product_area": ("Product Area", "product_area"),
    "request_type": ("Request Type", "request_type"),
    "response": ("Response", "response"),
    "justification": ("Justification", "justification"),
}

LOW_CONFIDENCE_THRESHOLD = 0.2
RELEVANCE_THRESHOLD = 0.15
RESPONSE_MATCH_OVERLAP_THRESHOLD = 0.1
RESPONSE_MATCH_RELEVANCE_THRESHOLD = 0.2
VALID_ESCALATION_REASON_KEYWORDS: dict[str, tuple[str, ...]] = {
    "high risk": ("high risk", "risk detection", "fraud", "unauthorized", "hacked", "stolen"),
    "multi-intent": ("multi-intent", "multiple issues", "multiple requests", "distinct support problems"),
    "low confidence": ("low confidence", "too weak", "weak grounding", "could not find supporting documentation", "no supporting documents"),
}


def _repo_root() -> Path:
    """Return the repository root directory."""
    return Path(__file__).resolve().parents[2]


def _sample_path() -> Path:
    """Return the sample support tickets path."""
    return _repo_root() / "support_tickets" / "sample_support_tickets.csv"


def _prediction_path() -> Path:
    """Return the generated predictions path."""
    return _repo_root() / "support_tickets" / "output.csv"


def _report_path() -> Path:
    """Return the evaluation report path."""
    return _repo_root() / "evaluation_report.txt"


def _load_csv(path: Path) -> list[dict[str, str]]:
    """Load a CSV file into a list of rows."""
    with path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        return [dict(row) for row in reader]


def _normalize_text(text: str) -> str:
    """Normalize text for loose comparison."""
    cleaned = re.sub(r"[\r\n\t]+", " ", (text or "").lower())
    cleaned = re.sub(r"[^\w\s./@%-]", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned.strip()


def _tokenize(text: str) -> list[str]:
    """Tokenize normalized text into stable keywords."""
    tokens = re.findall(r"\b[a-z0-9][a-z0-9._/%-]*\b", _normalize_text(text))
    return [token for token in tokens if token not in STOPWORDS and len(token) >= 3]


def _issue_key(text: str) -> str:
    """Build a deterministic normalized key for issue-based row alignment."""
    return " ".join((text or "").lower().split()).strip()


def _overlap_score(left: str, right: str) -> float:
    """Compute deterministic token overlap score."""
    left_tokens = set(_tokenize(left))
    right_tokens = set(_tokenize(right))
    if not left_tokens or not right_tokens:
        return 0.0

    intersection = left_tokens & right_tokens
    union = left_tokens | right_tokens
    return len(intersection) / len(union)


def _field_value(row: dict[str, str], canonical_name: str) -> str:
    """Read a field using both sample and output header variants."""
    preferred, fallback = FIELD_MAP[canonical_name]
    return (row.get(preferred) or row.get(fallback) or "").strip()


def _shorten(text: str, limit: int = 100) -> str:
    """Shorten text for report display."""
    compact = " ".join((text or "").split())
    if len(compact) <= limit:
        return compact
    return compact[: limit - 3].rstrip() + "..."


def _response_relevance(issue: str, response: str) -> float:
    """Measure whether the response appears related to the issue."""
    return _overlap_score(issue, response)


def _grounding_score(response: str, docs: list[dict[str, str]]) -> float:
    """Measure whether predicted response tokens appear in retrieved docs."""
    response_tokens = set(_tokenize(response))
    if not response_tokens or not docs:
        return 0.0

    doc_tokens: set[str] = set()
    for doc in docs:
        doc_tokens.update(_tokenize(doc.get("content", "")))

    if not doc_tokens:
        return 0.0

    grounded_tokens = response_tokens & doc_tokens
    return len(grounded_tokens) / len(response_tokens)


def _loose_match(expected: str, predicted: str) -> tuple[bool, float]:
    """Compare free-text fields with token overlap instead of exact match."""
    score = _overlap_score(expected, predicted)
    return score >= RESPONSE_MATCH_OVERLAP_THRESHOLD, score


def _evaluate_row(
    index: int,
    expected: dict[str, str],
    predicted: dict[str, str],
    corpus_docs: list[dict[str, str]],
) -> dict[str, object]:
    """Evaluate a single predicted row against the sample row."""
    issue = expected.get("Issue", "")
    subject = expected.get("Subject", "")
    company = (expected.get("Company", "") or "").strip().lower()
    expected_status = _field_value(expected, "status")
    predicted_status = _field_value(predicted, "status")
    expected_area = _field_value(expected, "product_area")
    predicted_area = _field_value(predicted, "product_area")
    expected_type = _field_value(expected, "request_type")
    predicted_type = _field_value(predicted, "request_type")
    expected_response = _field_value(expected, "response")
    predicted_response = _field_value(predicted, "response")
    expected_justification = _field_value(expected, "justification")
    predicted_justification = _field_value(predicted, "justification")
    escalation_reason_text = _normalize_text(f"{predicted_response} {predicted_justification}")

    status_match = expected_status.lower() == predicted_status.lower()
    product_area_match = expected_area.lower().replace("-", "_") == predicted_area.lower().replace("-", "_")
    request_type_match = expected_type.lower() == predicted_type.lower()
    response_match, response_score = _loose_match(expected_response, predicted_response)
    justification_match, justification_score = _loose_match(expected_justification, predicted_justification)
    relevance_score = _response_relevance(issue, predicted_response)
    justification_relevance_score = _response_relevance(issue, predicted_justification)
    response_match = response_match or relevance_score >= RESPONSE_MATCH_RELEVANCE_THRESHOLD
    justification_match = justification_match or justification_relevance_score >= RESPONSE_MATCH_RELEVANCE_THRESHOLD
    low_confidence = max(response_score, justification_score, relevance_score) < LOW_CONFIDENCE_THRESHOLD
    retrieval_query = clean_text(subject, issue)
    retrieval_company = None if company in {"", "none"} else company
    grounding_docs = retrieve(retrieval_query, corpus_docs, retrieval_company)["docs"]
    grounding_score = _grounding_score(predicted_response, grounding_docs)
    grounded_response = grounding_score >= RESPONSE_MATCH_OVERLAP_THRESHOLD
    escalation_reason_valid = True

    if expected_status == "escalated" and predicted_status == "escalated":
        escalation_reason_valid = any(
            any(keyword in escalation_reason_text for keyword in keywords)
            for keywords in VALID_ESCALATION_REASON_KEYWORDS.values()
        )

    notes: list[str] = []
    error_categories: list[str] = []
    if not status_match:
        notes.append("wrong escalation")
        error_categories.append("escalation error")
    if not product_area_match or not request_type_match:
        notes.append("wrong classification")
        error_categories.append("classification error")
    if relevance_score < RELEVANCE_THRESHOLD:
        notes.append("weak grounding")
        error_categories.append("grounding error")
    if predicted_response and not grounded_response:
        notes.append("ungrounded response")
        error_categories.append("grounding error")
    if expected_status == "escalated" and predicted_status == "escalated" and not escalation_reason_valid:
        notes.append("bad escalation reasoning")
        error_categories.append("escalation error")

    row_score = sum(
        [
            int(status_match),
            int(product_area_match),
            int(request_type_match),
            int(response_match),
            int(justification_match),
        ]
    )

    return {
        "row_number": index,
        "issue": issue,
        "expected_status": expected_status,
        "predicted_status": predicted_status,
        "expected_product_area": expected_area,
        "predicted_product_area": predicted_area,
        "expected_request_type": expected_type,
        "predicted_request_type": predicted_type,
        "status_match": status_match,
        "product_area_match": product_area_match,
        "request_type_match": request_type_match,
        "response_match": response_match,
        "justification_match": justification_match,
        "response_score": response_score,
        "justification_score": justification_score,
        "relevance_score": relevance_score,
        "justification_relevance_score": justification_relevance_score,
        "grounding_score": grounding_score,
        "grounded_response": grounded_response,
        "low_confidence": low_confidence,
        "escalation_mistake": not status_match,
        "escalation_reason_valid": escalation_reason_valid,
        "error_categories": error_categories,
        "notes": notes,
        "row_score": row_score,
        "row_correct": all(
            [
                status_match,
                product_area_match,
                request_type_match,
                response_match,
                justification_match,
            ]
        ),
    }


def _missing_prediction_result(index: int, expected: dict[str, str]) -> dict[str, object]:
    """Create an evaluation result when no prediction row matches the issue."""
    issue = expected.get("Issue", "")
    expected_status = _field_value(expected, "status")
    expected_area = _field_value(expected, "product_area")
    expected_type = _field_value(expected, "request_type")

    return {
        "row_number": index,
        "issue": issue,
        "expected_status": expected_status,
        "predicted_status": "",
        "expected_product_area": expected_area,
        "predicted_product_area": "",
        "expected_request_type": expected_type,
        "predicted_request_type": "",
        "status_match": False,
        "product_area_match": False,
        "request_type_match": False,
        "response_match": False,
        "justification_match": False,
        "response_score": 0.0,
        "justification_score": 0.0,
        "relevance_score": 0.0,
        "justification_relevance_score": 0.0,
        "grounding_score": 0.0,
        "grounded_response": False,
        "low_confidence": True,
        "escalation_mistake": True,
        "escalation_reason_valid": False,
        "error_categories": ["escalation error", "classification error", "grounding error"],
        "notes": ["missing prediction"],
        "row_score": 0,
        "row_correct": False,
    }


def _accuracy(results: list[dict[str, object]], field: str) -> float:
    """Compute accuracy for a boolean match field."""
    if not results:
        return 0.0
    matches = sum(1 for result in results if result[field])
    return matches / len(results)


def _render_row_report(result: dict[str, object]) -> list[str]:
    """Render a row-level report section."""
    notes = ", ".join(result["notes"]) if result["notes"] else "none"
    return [
        f"Row {result['row_number']}",
        f"Issue: {_shorten(result['issue'])}",
        f"Score: {result['row_score']}/5",
        f"Status: expected={result['expected_status']} | predicted={result['predicted_status']} | {'MATCH' if result['status_match'] else 'MISMATCH'}",
        f"Product Area: expected={result['expected_product_area']} | predicted={result['predicted_product_area']} | {'MATCH' if result['product_area_match'] else 'MISMATCH'}",
        f"Request Type: expected={result['expected_request_type']} | predicted={result['predicted_request_type']} | {'MATCH' if result['request_type_match'] else 'MISMATCH'}",
        f"Response: {'MATCH' if result['response_match'] else 'MISMATCH'} | overlap={result['response_score']:.2f} | relevance={result['relevance_score']:.2f}",
        f"Grounding: {'GROUNDED' if result['grounded_response'] else 'UNGROUNDED'} | token_overlap={result['grounding_score']:.2f}",
        f"Justification: {'MATCH' if result['justification_match'] else 'MISMATCH'} | overlap={result['justification_score']:.2f} | relevance={result['justification_relevance_score']:.2f}",
        f"Escalation Reasoning: {'VALID' if result['escalation_reason_valid'] else 'INVALID'}",
        f"Notes: {notes}",
        f"Error Categories: {', '.join(result['error_categories']) if result['error_categories'] else 'none'}",
        "",
    ]


def evaluate_predictions(
    sample_path: Path | None = None,
    prediction_path: Path | None = None,
    report_path: Path | None = None,
) -> str:
    """Evaluate predictions against the sample data and save a text report."""
    sample_rows = _load_csv(sample_path or _sample_path())
    prediction_rows = _load_csv(prediction_path or _prediction_path())
    corpus_docs = load_documents()
    prediction_map = {
        _issue_key(row.get("issue", "") or row.get("Issue", "")): row
        for row in prediction_rows
        if _issue_key(row.get("issue", "") or row.get("Issue", ""))
    }

    results: list[dict[str, object]] = []
    for index, expected_row in enumerate(sample_rows, start=1):
        issue_key = _issue_key(expected_row.get("Issue", ""))
        matched_prediction = prediction_map.get(issue_key)
        if matched_prediction is None:
            print(f"Unmatched issue: {expected_row.get('Issue', '')}")
            results.append(_missing_prediction_result(index, expected_row))
        else:
            results.append(_evaluate_row(index, expected_row, matched_prediction, corpus_docs))

    total_rows = len(sample_rows)

    status_accuracy = _accuracy(results, "status_match")
    product_area_accuracy = _accuracy(results, "product_area_match")
    request_type_accuracy = _accuracy(results, "request_type_match")
    total_correct_rows = sum(1 for result in results if result["row_correct"])
    total_mismatches = total_rows - total_correct_rows
    average_score = (sum(result["row_score"] for result in results) / total_rows) if total_rows else 0.0
    mismatched_rows = [result for result in results if not result["row_correct"]]
    low_confidence_rows = [result for result in results if result["low_confidence"]]
    escalation_mistakes = [result for result in results if result["escalation_mistake"]]
    worst_rows = sorted(results, key=lambda result: (result["row_score"], result["row_number"]))[:5]
    escalation_error_count = sum(
        1 for result in results if "escalation error" in result["error_categories"]
    )
    classification_error_count = sum(
        1 for result in results if "classification error" in result["error_categories"]
    )
    grounding_error_count = sum(
        1 for result in results if "grounding error" in result["error_categories"]
    )

    report_lines: list[str] = [
        "Evaluation Report",
        "",
        f"Sample rows loaded: {len(sample_rows)}",
        f"Prediction rows loaded: {len(prediction_rows)}",
        f"Rows evaluated: {total_rows}",
        "",
        "Summary Metrics",
        f"- Status accuracy: {status_accuracy:.2%}",
        f"- Product area accuracy: {product_area_accuracy:.2%}",
        f"- Request type accuracy: {request_type_accuracy:.2%}",
        f"- Average row score: {average_score:.2f}/5",
        f"- Total correct rows: {total_correct_rows}",
        f"- Total mismatches: {total_mismatches}",
        "",
        "Error Summary",
        f"- Escalation errors: {escalation_error_count}",
        f"- Classification errors: {classification_error_count}",
        f"- Grounding errors: {grounding_error_count}",
        "",
        "Per-Row Results",
        "",
    ]

    for result in results:
        report_lines.extend(_render_row_report(result))

    report_lines.extend(
        [
            "Mismatched Rows",
            "",
        ]
    )
    if mismatched_rows:
        for result in mismatched_rows:
            report_lines.append(f"- Row {result['row_number']}: {_shorten(result['issue'])}")
    else:
        report_lines.append("- None")

    report_lines.extend(
        [
            "",
            "Low Confidence Cases",
            "",
        ]
    )
    if low_confidence_rows:
        for result in low_confidence_rows:
            report_lines.append(
                f"- Row {result['row_number']}: relevance={result['relevance_score']:.2f}, response_overlap={result['response_score']:.2f}, justification_overlap={result['justification_score']:.2f}"
            )
    else:
        report_lines.append("- None")

    report_lines.extend(
        [
            "",
            "Top 5 Worst Rows",
            "",
        ]
    )
    if worst_rows:
        for result in worst_rows:
            report_lines.append(
                f"- Row {result['row_number']}: score={result['row_score']}/5 | issue={_shorten(result['issue'])}"
            )
    else:
        report_lines.append("- None")

    report_lines.extend(
        [
            "",
            "Escalation Mistakes",
            "",
        ]
    )
    if escalation_mistakes:
        for result in escalation_mistakes:
            report_lines.append(
                f"- Row {result['row_number']}: expected={result['expected_status']} predicted={result['predicted_status']}"
            )
    else:
        report_lines.append("- None")

    report_text = "\n".join(report_lines) + "\n"
    destination = report_path or _report_path()
    destination.write_text(report_text, encoding="utf-8")
    return report_text


if __name__ == "__main__":
    import sys
    print("Running evaluation...")
    evaluate_predictions()
    print("Evaluation complete. Report saved to evaluation_report.txt")
