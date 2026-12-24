"""Whole-label matching shared by covered and excluded products."""

import re

_STRENGTH = re.compile(
    r"(?<![\w./-])\d+(?:\.\d+)?\s*(?:mcg|mg|g|ml|units?)"
    r"(?:\s*/\s*(?:\d+(?:\.\d+)?\s*)?ml)?(?![\w/-])"
)
_PRODUCT_WITH_INGREDIENT = re.compile(r"([^()]+) \(([^()]+)\)(.*)")


def _normalize_label(value: str) -> str:
    return " ".join(value.casefold().split())


def matches_label(value: str, labels: list[str]) -> bool:
    normalized = _normalize_label(value)
    return bool(normalized) and any(normalized == _normalize_label(label) for label in labels)


def matches_product(value: str, aliases: list[str]) -> bool:
    label = _normalize_label(_STRENGTH.sub(" ", value.casefold()))
    if matches_label(label, aliases):
        return True
    pair = _PRODUCT_WITH_INGREDIENT.fullmatch(label)
    if pair is None:
        return False
    first, second, formulation = pair.groups()
    return matches_label(f"{second} ({first}){formulation}", aliases)
