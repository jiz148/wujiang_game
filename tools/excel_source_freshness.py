"""Read-only comparison between a live source row and its generated hero spec."""

from __future__ import annotations


def source_differences(spec: dict[str, object], row: tuple[object, ...]) -> list[str]:
    """Return changed A–L columns, treating blank source text as empty text."""
    source_attribute = "火" if row[2] == "炎" else row[2]
    expected = (
        spec["level"], spec["role"], spec["attribute"], spec["race"],
        spec["name"], spec["attack"], spec["defense"], spec["speed"],
        spec["range"], spec["mana"], spec["raw_skill_text"], spec["raw_trait_text"],
    )
    actual = (*row[:2], source_attribute, *row[3:10], row[10] or "", row[11] or "")
    return [chr(ord("A") + index) for index, (live, generated) in enumerate(zip(actual, expected))
            if live != generated]
