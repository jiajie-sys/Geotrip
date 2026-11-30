from __future__ import annotations

from datetime import datetime, timezone

from app.config import KNOWLEDGE_DIR


def load_knowledge():
    contents = []

    for file_path in sorted(KNOWLEDGE_DIR.glob("*.md")):
        content = file_path.read_text(encoding="utf-8")
        contents.append(content)

    return "\n\n".join(contents)


def load_knowledge_documents() -> list[dict]:
    """Load section-level documents with metadata suitable for retrieval."""
    documents: list[dict] = []
    for file_path in sorted(KNOWLEDGE_DIR.glob("*.md")):
        content = file_path.read_text(encoding="utf-8")
        destination = file_path.stem.replace("_", " ").title()
        if file_path.stem == "universal_travel":
            destination = "Universal"
        updated_at = datetime.fromtimestamp(
            file_path.stat().st_mtime, tz=timezone.utc
        ).isoformat()
        for section in split_markdown_sections(content):
            first_line = section.splitlines()[0].lstrip("# ").strip()
            documents.append(
                {
                    "text": section,
                    "metadata": {
                        "destination": destination,
                        "country": destination if destination != "Universal" else "",
                        "province": "",
                        "category": first_line.casefold().replace(" ", "_"),
                        "season": "",
                        "source": str(file_path.relative_to(KNOWLEDGE_DIR.parent.parent)).replace("\\", "/"),
                        "file_modified_at": updated_at,
                        "content_updated_at": None,
                        "freshness": "unverified_static",
                    },
                }
            )
    return documents


def split_knowledge(content: str):
    chunks = content.split("\n\n")

    return [
        chunk.strip()
        for chunk in chunks
        if chunk.strip()
    ]


def split_by_size(
    content: str,
    chunk_size: int = 100,
    overlap: int = 20
):
    chunks = []

    step = chunk_size - overlap

    for start in range(0, len(content), step):
        end = start + chunk_size
        chunk = content[start:end]
        chunks.append(chunk)

    return chunks


def split_markdown_sections(content: str):
    sections = []
    current_section = []

    for line in content.splitlines():
        if line.startswith("## "):
            if current_section:
                sections.append("\n".join(current_section).strip())
                current_section = []

        if line.startswith("# ") and not line.startswith("## "):
            continue

        current_section.append(line)

    if current_section:
        sections.append("\n".join(current_section).strip())

    return [
        section
        for section in sections
        if section
    ]
