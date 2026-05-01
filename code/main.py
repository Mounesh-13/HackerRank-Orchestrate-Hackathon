"""Terminal entrypoint for the support triage agent."""

from __future__ import annotations

import argparse
import csv
from collections import Counter
from pathlib import Path

from modules.classifier import classify
from modules.decision import decide
from modules.loader import load_documents
from modules.preprocess import clean_text
from modules.responder import generate_response
from modules.retriever import retrieve
from modules.risk import assess_risk
from modules.writer import write_output


DOMAIN_KEYWORDS: dict[str, tuple[str, ...]] = {
    "visa": ("card", "payment", "transaction", "fraud"),
    "claude": ("api", "model", "claude", "prompt"),
    "hackerrank": ("test", "assessment", "interview", "coding"),
}


def _repo_root() -> Path:
    """Return the repository root path."""
    return Path(__file__).resolve().parents[1]


def _tickets_path() -> Path:
    """Return the input support tickets CSV path."""
    return _repo_root() / "support_tickets" / "support_tickets.csv"


def _sample_tickets_path() -> Path:
    """Return the sample support tickets CSV path."""
    return _repo_root() / "support_tickets" / "sample_support_tickets.csv"


def _output_path() -> Path:
    """Return the output predictions CSV path."""
    return _repo_root() / "support_tickets" / "output.csv"


def _load_tickets(path: Path) -> list[dict[str, str]]:
    """Load input tickets from CSV."""
    with path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        return [dict(row) for row in reader]


def _infer_company(text: str) -> str | None:
    """Infer company from ticket text when company is missing."""
    matches: list[tuple[str, int]] = []

    for company, keywords in DOMAIN_KEYWORDS.items():
        count = sum(1 for keyword in keywords if keyword in text)
        if count > 0:
            matches.append((company, count))

    if not matches:
        return None

    matches.sort(key=lambda item: (-item[1], item[0]))
    return matches[0][0]


def _escalation_payload(risk_result: dict[str, str], docs: list[dict[str, str]]) -> dict[str, str]:
    """Build a deterministic escalation response."""
    if risk_result["risk"] == "high":
        return {
            "response": "This request should be escalated to a human support team for safe handling.",
            "justification": f"Escalated due to risk detection: {risk_result['reason']}",
        }

    if not docs:
        return {
            "response": "I could not find supporting documentation in the provided corpus, so this request should be escalated.",
            "justification": "Escalated because no supporting documents were retrieved from the local corpus.",
        }

    return {
        "response": "This request should be escalated to a human support team.",
        "justification": "Escalated by decision policy.",
    }


# Known set of product areas to ensure generalization
KNOWN_PRODUCT_AREAS = {
    "screen",
    "billing",
    "account_management",
    "fraud",
    "general_support",
    "travel_support",
    "api_console",
    "conversation_management",
    "privacy",
    "interviews",
    "community",
}


def _resolve_product_area(
    classified_area: str,
    docs: list[dict[str, str]],
    request_type: str = "product_issue",
    status: str = "replied",
    confidence: float = 0.0,
) -> str:
    """Resolve product area using retrieval with classifier guidance and generalization guards."""
    # Mapping of classifier labels or folder names to expected area labels
    mapping = {
        "hackerrank_community": "community",
        "privacy-and-legal": "privacy",
        "conversation-management": "conversation_management",
        "pro-and-max-plans": "billing",
        "cards-payments": "cards",
        "claude-api-and-console": "api_console",
        "general-help": "general_support",
        "travel-support": "travel_support",
        "support": "general_support",
        "assessments": "screen",
        "interviews": "interviews",
        "account-management": "account_management",
        "api-console": "api_console",
        "travelers-cheques.md": "travel_support",
        "fraud-protection.md": "general_support",
    }

    if status == "escalated" and classified_area == "unknown":
        return ""

    if request_type == "invalid":
        if classified_area != "unknown":
            area = mapping.get(classified_area, classified_area.lower().replace("-", "_"))
            if area not in KNOWN_PRODUCT_AREAS and area != "":
                print(f"  - Generalization: Fallback for invalid area '{area}' to empty")
                return ""
            return area
        return ""

    # Generalization Rule: If no strong keyword match, rely more on retrieval
    # (In this implementation, retrieval is already the primary source)

    retrieved_areas = [doc["product_area"] for doc in docs if doc.get("product_area")]
    final_area = ""

    if retrieved_areas:
        area_counts = Counter(retrieved_areas)
        top_area = sorted(area_counts.items(), key=lambda item: (-item[1], item[0]))[0][0]

        # Generalization Rule: Filename-based rules only apply if confidence is high
        if top_area.endswith(".md"):
            if confidence < 0.4:
                print(f"  - Generalization: Low confidence ({confidence:.2f}) for filename rule '{top_area}'. Falling back to classified area.")
                final_area = mapping.get(classified_area, classified_area.lower().replace("-", "_"))
            else:
                final_area = mapping.get(top_area, top_area.lower().replace("-", "_"))
        elif classified_area in {"privacy", "conversation_management"}:
            final_area = classified_area
        else:
            final_area = mapping.get(top_area, top_area.lower().replace("-", "_"))
    else:
        final_area = mapping.get(classified_area, classified_area.lower().replace("-", "_"))

    # Generalization Rule: Fallback if mapped area not in known set
    if final_area not in KNOWN_PRODUCT_AREAS and final_area != "":
        # Fallback to broader category if possible, or majority from retrieval
        if retrieved_areas:
            # majority fallback
            area_counts = Counter(retrieved_areas)
            top_retrieved = sorted(area_counts.items(), key=lambda item: (-item[1], item[0]))[0][0]
            majority_area = mapping.get(top_retrieved, top_retrieved.lower().replace("-", "_"))
            if majority_area in KNOWN_PRODUCT_AREAS:
                print(f"  - Generalization: Unknown area '{final_area}' fallback to majority '{majority_area}'")
                return majority_area

        print(f"  - Generalization: Unknown area '{final_area}' fallback to 'general_support'")
        return "general_support"

    return final_area


def _parse_args() -> argparse.Namespace:
    """Parse command line arguments."""
    parser = argparse.ArgumentParser(description="Run the support triage pipeline.")
    parser.add_argument(
        "--input",
        dest="input_path",
        default=str(_tickets_path()),
        help="Path to the input tickets CSV.",
    )
    parser.add_argument(
        "--output",
        dest="output_path",
        default=str(_output_path()),
        help="Path to the output predictions CSV.",
    )
    parser.add_argument(
        "--sample",
        action="store_true",
        help="Use sample_support_tickets.csv as input.",
    )
    return parser.parse_args()


def main() -> None:
    """Run the full support triage pipeline."""
    args = _parse_args()

    print("[1/6] Loading support corpus...")
    docs = load_documents()
    print(f"Loaded {len(docs)} documents.")

    tickets_path = Path(args.input_path)
    if args.sample:
        tickets_path = _sample_tickets_path()
    output_path = Path(args.output_path)

    print("[2/6] Loading support tickets...")
    tickets = _load_tickets(tickets_path)
    print(f"Loaded {len(tickets)} tickets from {tickets_path}.")

    rows: list[dict[str, str]] = []

    print("[3/6] Processing tickets...")
    for index, ticket in enumerate(tickets, start=1):
        try:
            subject = ticket.get("Subject", "")
            issue = ticket.get("Issue", "")
            raw_issue = issue
            company = (ticket.get("Company", "") or "").strip().lower()

            print(f"  - Ticket {index}: preprocessing")
            text = clean_text(subject, issue)

            if company in {"", "none"}:
                print(f"  - Ticket {index}: inferring company")
                company = _infer_company(text) or ""

            print(f"  - Ticket {index}: classifying")
            classification = classify(text)

            print(f"  - Ticket {index}: assessing risk")
            risk_result = assess_risk(text)

            print(f"  - Ticket {index}: retrieving documents")
            retrieval_query = text
            if classification["product_area"] != "unknown":
                retrieval_query = f"{classification['product_area']} {text}"

            retrieval_company = company if company in {"hackerrank", "claude", "visa"} else None
            retrieval_result = retrieve(retrieval_query, docs, retrieval_company)
            top_docs = retrieval_result["docs"]
            confidence = retrieval_result["confidence"]

            print(f"  - Ticket {index}: deciding status")
            status = decide(
                classification["request_type"],
                classification["multi_intent"],
                risk_result["risk"],
                top_docs,
                confidence,
            )

            if classification["request_type"] == "invalid":
                print(f"  - Ticket {index}: building invalid reply")
                response_payload = generate_response([], text, request_type="invalid")
            elif status == "replied":
                print(f"  - Ticket {index}: generating response")
                response_payload = generate_response(top_docs, retrieval_query, classification["request_type"])
            else:
                print(f"  - Ticket {index}: building escalation response")
                response_payload = _escalation_payload(risk_result, top_docs)

            product_area = _resolve_product_area(
                classification["product_area"], top_docs, classification["request_type"], status, confidence
            )

            row = {
                "Issue": raw_issue,
                "Status": status,
                "Product Area": product_area,
                "Response": response_payload["response"],
                "Justification": response_payload["justification"],
                "Request Type": classification["request_type"],
            }
            rows.append(row)
            print(f"Processed ticket: {index}")
        except Exception as error:
            print(f"Error processing ticket {index}: {error}")
            continue

    print(f"Total rows generated: {len(rows)}")
    print("[4/6] Writing output CSV...")
    write_output(rows, str(output_path))
    print("Output CSV successfully written")

    print("[5/6] Pipeline complete.")
    print(f"Wrote {len(rows)} rows to {output_path}.")
    print("[6/6] Done.")


if __name__ == "__main__":
    main()
