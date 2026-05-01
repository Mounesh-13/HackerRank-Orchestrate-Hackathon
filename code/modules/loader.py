"""Corpus loader for support documents."""

from __future__ import annotations

import re
from pathlib import Path


def _default_data_dir() -> Path:
    """Return the repository data directory."""
    return Path(__file__).resolve().parents[2] / "data"


def _strip_frontmatter(text: str) -> str:
    """Remove leading YAML frontmatter if present."""
    if not text.startswith("---"):
        return text

    lines = text.splitlines()
    for index in range(1, len(lines)):
        if lines[index].strip() == "---":
            return "\n".join(lines[index + 1 :]).lstrip()
    return text


def _extract_title(raw_text: str, path: Path) -> str:
    """Extract a document title from frontmatter, heading, or filename."""
    title_match = re.search(r'^title:\s*"?(.*?)"?\s*$', raw_text, re.MULTILINE)
    if title_match:
        return title_match.group(1).strip()

    content = _strip_frontmatter(raw_text)
    for line in content.splitlines():
        stripped = line.strip()
        if stripped.startswith("# "):
            return stripped[2:].strip()

    return path.stem.replace("-", " ").replace("_", " ").strip()


def _clean_content(raw_text: str) -> str:
    """Convert markdown into plain, compact text."""
    text = _strip_frontmatter(raw_text)
    text = re.sub(r"!\[[^\]]*\]\([^)]+\)", " ", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"^#{1,6}\s*", "", text, flags=re.MULTILINE)
    text = text.replace("`", "")
    text = re.sub(r"[*_>]", " ", text)
    text = re.sub(r"\|", " ", text)
    text = re.sub(r"-{2,}", " ", text)
    text = re.sub(r"\n{2,}", "\n\n", text)
    text = re.sub(r"[ \t]+", " ", text)
    return text.strip()


def _derive_product_area(path: Path, data_dir: Path) -> str:
    """Use the first meaningful folder under the company subtree as product area."""
    relative_parts = path.relative_to(data_dir).parts
    if len(relative_parts) > 1:
        company = relative_parts[0]
        area = relative_parts[1]
        
        # Skip company name or generic 'support' folder
        if area.lower() in {company.lower(), "support"} and len(relative_parts) > 2:
            area = relative_parts[2]
            
            # Skip consumer/small-business levels in Visa
            if area.lower() in {"consumer", "small-business"} and len(relative_parts) > 3:
                area = relative_parts[3]
        
        return area

    return path.stem


def load_documents(data_dir: Path | None = None) -> list[dict[str, str]]:
    """Load all markdown documents from the support corpus."""
    root = data_dir or _default_data_dir()
    documents: list[dict[str, str]] = []

    for path in sorted(root.rglob("*.md")):
        raw_text = path.read_text(encoding="utf-8")
        company = path.relative_to(root).parts[0]
        documents.append(
            {
                "title": _extract_title(raw_text, path),
                "content": _clean_content(raw_text),
                "path": str(path),
                "product_area": _derive_product_area(path, root),
                "company": company,
            }
        )

    return documents
