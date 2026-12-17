from __future__ import annotations

import re

TOKEN = re.compile(r"[a-z0-9]+(?:\.[0-9]+)?%?|[0-9]+,[0-9]{3}")


def tokenize(text: str) -> list[str]:
    lowered = text.lower().replace("%", " percent ")
    return TOKEN.findall(lowered)
