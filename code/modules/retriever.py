"""TF-IDF retrieval over the local support corpus."""

from __future__ import annotations

from typing import Any

from sklearn.feature_extraction.text import TfidfVectorizer


TOP_K = 3
PATH_BOOST = 0.15


def _normalize(value: str) -> str:
    """Normalize text for matching."""
    return value.lower().strip().replace("_", "-").replace(" ", "-")


def _filter_docs_by_company(docs: list[dict[str, str]], company: str | None) -> list[dict[str, str]]:
    """Prefer company-matched documents when a company is provided."""
    if not company:
        return docs

    normalized_company = company.strip().lower()
    if not normalized_company:
        return docs

    filtered_docs = [doc for doc in docs if doc.get("company", "").strip().lower() == normalized_company]
    return filtered_docs or docs


def _normalize_scores(scores: list[float]) -> list[float]:
    """Normalize scores into the 0 to 1 range."""
    if not scores:
        return []

    minimum = min(scores)
    maximum = max(scores)
    if maximum == minimum:
        if maximum <= 0:
            return [0.0 for _ in scores]
        return [1.0 for _ in scores]

    return [(score - minimum) / (maximum - minimum) for score in scores]


def retrieve(query: str, docs: list[dict[str, str]], company: str | None = None) -> dict[str, Any]:
    """Return the top matching documents and retrieval confidence for a query."""
    candidate_docs = _filter_docs_by_company(docs, company)

    if not candidate_docs:
        return {"docs": [], "confidence": 0.0}

    corpus = [doc["content"] for doc in candidate_docs]
    vectorizer = TfidfVectorizer()
    document_matrix = vectorizer.fit_transform(corpus)
    query_vector = vectorizer.transform([query])

    scores = (document_matrix @ query_vector.T).toarray().ravel()
    normalized_query = _normalize(query)
    adjusted_scores: list[float] = []

    ranked_docs: list[dict[str, Any]] = []
    for index, doc in enumerate(candidate_docs):
        score = float(scores[index])
        normalized_area = _normalize(doc["product_area"])
        normalized_path = _normalize(doc["path"])

        if normalized_area and normalized_area in normalized_query and normalized_area in normalized_path:
            score += PATH_BOOST

        adjusted_scores.append(score)
        ranked_docs.append({**doc, "score": score})

    normalized_scores = _normalize_scores(adjusted_scores)
    for index, normalized_score in enumerate(normalized_scores):
        ranked_docs[index]["score"] = normalized_score

    # Tie-break equal scores by ascending path for deterministic output.
    ranked_docs.sort(key=lambda item: (-item["score"], item["path"]))
    top_docs = ranked_docs[:TOP_K]
    confidence = top_docs[0]["score"] if top_docs else 0.0
    return {"docs": top_docs, "confidence": float(confidence)}
