from pathlib import Path

import pytest

from app.prompt_composition import compose_prompt, read_sections, require_exact_slots


def _files(tmp_path: Path, core: str, section: str) -> tuple[Path, Path]:
    core_path, section_path = tmp_path / "core.txt", tmp_path / "poetry.txt"
    core_path.write_text(core, encoding="utf-8")
    section_path.write_text(section, encoding="utf-8")
    return core_path, section_path


def test_sections_fill_the_slots_of_the_core(tmp_path: Path) -> None:
    paths = _files(tmp_path, "A {{one}} C\n\n{{two}}\n", "[[two]]\nD\n\n[[one]]\nB\n")

    assert compose_prompt(*paths) == "A B C\n\nD"


@pytest.mark.parametrize("section", ["[[one]]\nB\n", "[[one]]\nB\n[[two]]\nD\n[[three]]\nE\n"])
def test_a_missing_or_surplus_section_is_refused(tmp_path: Path, section: str) -> None:
    paths = _files(tmp_path, "{{one}} {{two}}", section)

    with pytest.raises(ValueError, match="poetry"):
        compose_prompt(*paths)


def test_slots_may_be_spread_over_several_templates(tmp_path: Path) -> None:
    _, section_path = _files(tmp_path, "", "[[one]]\nB\n[[two]]\nD\n")

    require_exact_slots(
        ["{{one}}", "{{two}}"], read_sections(section_path), section_name="poetry"
    )
