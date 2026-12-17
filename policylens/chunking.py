from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

import yaml

FRONT_MATTER = re.compile(r"^---\n(.*?)\n---\n(.*)$", re.DOTALL)
HEADING = re.compile(r"^(#{1,3})\s+(.*)$")
CLAUSE = re.compile(r"^Clause\s+([0-9.]+)\s+(.*)$")


@dataclass
class Chunk:
    chunk_id: str
    doc_id: str
    title: str
    domain: str
    doc_type: str
    version: str
    effective_date: str
    superseded_date: str | None
    status: str
    access_roles: list[str]
    heading: str
    clause_id: str
    text: str
    source_path: str
    extra: dict[str, Any] = field(default_factory=dict)

    def payload(self) -> dict[str, Any]:
        return {
            "chunk_id": self.chunk_id,
            "doc_id": self.doc_id,
            "title": self.title,
            "domain": self.domain,
            "doc_type": self.doc_type,
            "version": self.version,
            "effective_date": self.effective_date,
            "effective_ord": date_ord(self.effective_date),
            "superseded_date": self.superseded_date or "",
            "superseded_ord": date_ord(self.superseded_date) if self.superseded_date else 0,
            "status": self.status,
            "access_roles": self.access_roles,
            "heading": self.heading,
            "clause_id": self.clause_id,
            "text": self.text,
            "source_path": self.source_path,
        }


def date_ord(value: str) -> int:
    parsed = date.fromisoformat(value)
    return parsed.year * 10000 + parsed.month * 100 + parsed.day


def parse_front_matter(raw: str) -> tuple[dict[str, Any], str]:
    match = FRONT_MATTER.match(raw)
    if not match:
        raise ValueError("Document is missing YAML front matter")
    meta = yaml.safe_load(match.group(1)) or {}
    return meta, match.group(2)


def make_chunk_id(doc_id: str, version: str, clause_id: str) -> str:
    return f"{doc_id}::{version}::{clause_id}"


def chunk_markdown(path: Path) -> list[Chunk]:
    raw = path.read_text(encoding="utf-8")
    meta, body = parse_front_matter(raw)
    access = meta.get("access_roles") or []
    if isinstance(access, str):
        access = [part.strip() for part in access.split(",") if part.strip()]

    chunks: list[Chunk] = []
    heading = meta.get("title", path.stem)
    clause_id = "header"
    buffer: list[str] = []

    def flush() -> None:
        text = "\n".join(buffer).strip()
        if not text:
            return
        chunks.append(
            Chunk(
                chunk_id=make_chunk_id(str(meta["doc_id"]), str(meta["version"]), clause_id),
                doc_id=str(meta["doc_id"]),
                title=str(meta["title"]),
                domain=str(meta["domain"]),
                doc_type=str(meta["doc_type"]),
                version=str(meta["version"]),
                effective_date=str(meta["effective_date"]),
                superseded_date=_none_if_null(meta.get("superseded_date")),
                status=str(meta.get("status", "current")),
                access_roles=list(access),
                heading=heading,
                clause_id=clause_id,
                text=text,
                source_path=str(path),
            )
        )

    for line in body.splitlines():
        match = HEADING.match(line)
        if match:
            flush()
            buffer = [line]
            heading = match.group(2).strip()
            clause_match = CLAUSE.match(heading)
            if clause_match:
                clause_id = clause_match.group(1)
            else:
                clause_id = f"h-{_slug(heading)}"
            continue
        buffer.append(line)
    flush()
    return chunks


def _none_if_null(value: Any) -> str | None:
    if value in (None, "", "null"):
        return None
    return str(value)


def _slug(value: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9]+", "-", value).strip("-").lower()
    return cleaned or "section"


def load_corpus(docs_dir: Path) -> list[Chunk]:
    chunks: list[Chunk] = []
    for path in sorted(docs_dir.glob("*.md")):
        chunks.extend(chunk_markdown(path))
    return chunks
