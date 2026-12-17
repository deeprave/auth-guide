"""Validation rules specific to public account signup."""

import unicodedata
from collections.abc import Set
from pathlib import Path

import aiofiles

SIGNUP_SPECIAL_CHARACTERS = frozenset('!@#$%^&*()_-+=;:’"<>,.?/\\')


async def load_signup_dictionary() -> frozenset[str]:
    """Read the fixed packaged dictionary using asynchronous file operations."""
    directory = Path(__file__).parent.parent / "data"
    words: set[str] = set()
    for index in range(13):
        async with aiofiles.open(directory / f"signup-words-{index:02d}.txt", encoding="utf-8") as source:
            contents = await source.read()
        words.update(line.casefold() for line in contents.splitlines())
    return frozenset(words)


async def valid_signup_password(value: str, words: Set[str]) -> bool:
    """Apply public signup complexity and whole-word dictionary rules."""
    if len(value) < 12:
        return False
    if not all((any(c.isupper() for c in value), any(c.islower() for c in value), any(c.isdigit() for c in value))):
        return False
    if not any(c in SIGNUP_SPECIAL_CHARACTERS for c in value):
        return False
    normalised = "".join(
        c
        for c in value.strip()
        if not c.isdigit() and c not in SIGNUP_SPECIAL_CHARACTERS and not unicodedata.category(c).startswith("P")
    )
    return normalised.casefold() not in words


async def valid_signup_name(value: str | None) -> bool:
    """Accept an empty name or a name using alphabetic characters and punctuation."""
    if value is None or value == "":
        return True
    return any(c.isalpha() for c in value) and all(c.isalpha() or c in " '-.’" for c in value)
