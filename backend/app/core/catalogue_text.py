"""Normalize untrusted catalogue display text without changing dataset identifiers."""

import unicodedata


def catalogue_name(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", value)
    return " ".join(
        "".join(
            character
            for character in normalized
            if unicodedata.category(character) not in {"Cc", "Cf", "Cs"}
        ).split()
    )
