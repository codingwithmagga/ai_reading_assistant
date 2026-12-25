"""Compose a system prompt from a shared core and the section file of a book kind.

A template has `{{slot}}` markers; the section file fills each with its `[[slot]]` part.
"""

import re
from collections.abc import Mapping
from pathlib import Path

_SLOT_PATTERN = re.compile(r"\{\{(\w+)\}\}")
_SECTION_HEADER_PATTERN = re.compile(r"^\[\[(\w+)\]\]\n", re.MULTILINE)


def compose_prompt(core_path: Path, section_path: Path) -> str:
    core = core_path.read_text(encoding="utf-8")
    sections = read_sections(section_path)
    require_exact_slots([core], sections, section_name=section_path.stem)
    return fill_slots(core, sections)


def read_sections(path: Path) -> dict[str, str]:
    parts = _SECTION_HEADER_PATTERN.split(path.read_text(encoding="utf-8"))
    # split yields the text before the first header, then name and text alternating.
    return {name: text.strip() for name, text in zip(parts[1::2], parts[2::2], strict=True)}


def require_exact_slots(
    templates: list[str], sections: Mapping[str, str], *, section_name: str
) -> None:
    """Refuse a section file that leaves a slot of the templates empty or fills none."""
    slots = {slot for template in templates for slot in _SLOT_PATTERN.findall(template)}
    if slots != set(sections):
        raise ValueError(
            f"Prompt section {section_name!r} does not fill the slots of the core "
            "prompt exactly."
        )


def fill_slots(template: str, sections: Mapping[str, str]) -> str:
    return _SLOT_PATTERN.sub(lambda match: sections[match.group(1)], template).strip()
