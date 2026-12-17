from __future__ import annotations

from datetime import date

from policylens.chunking import Chunk, date_ord


def is_visible(chunk: Chunk, user_roles: list[str], as_of: str, apply_date_filter: bool = True) -> bool:
    if not set(user_roles).intersection(chunk.access_roles):
        return False
    if not apply_date_filter:
        return True
    as_of_ord = date_ord(as_of)
    if date_ord(chunk.effective_date) > as_of_ord:
        return False
    if chunk.superseded_date and date_ord(chunk.superseded_date) < as_of_ord:
        return False
    return True


def filter_chunks(
    chunks: list[Chunk],
    user_roles: list[str],
    as_of: str,
    apply_date_filter: bool = True,
) -> list[Chunk]:
    return [chunk for chunk in chunks if is_visible(chunk, user_roles, as_of, apply_date_filter)]


def parse_as_of(value: str | None, default: str) -> str:
    raw = value or default
    date.fromisoformat(raw)
    return raw
