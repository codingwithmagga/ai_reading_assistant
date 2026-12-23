"""The prompt names the output language, and facts in another language are noticed (#193)."""

import json
from typing import cast

import pytest

from app.config import Settings
from app.extraction_prompt import ExtractedFact, SecondPassContext
from app.extraction_schemas import ChapterParagraph
from app.openai_extractor import OpenAIChapterExtractor, ResponsesAPI
from app.output_language import is_in_another_language, language_name
from app.schemas import BookKind
from tests.test_openai_extractor import VALID_OUTPUT, FakeResponses


@pytest.mark.parametrize(
    ("code", "name"),
    [("de", "German"), ("DE", "German"), ("de-AT", "German"), ("en_US", "English")],
)
def test_language_code_is_named_in_words(code: str, name: str) -> None:
    assert language_name(code) == name


def test_unknown_language_setting_is_used_as_written() -> None:
    assert language_name("Plattdeutsch") == "Plattdeutsch"


@pytest.mark.parametrize("second_pass", [False, True])
@pytest.mark.parametrize(("code", "name"), [("de", "German"), ("en", "English")])
def test_extraction_request_names_the_output_language(
    code: str, name: str, second_pass: bool
) -> None:
    responses = FakeResponses([VALID_OUTPUT])
    extractor = OpenAIChapterExtractor(
        Settings(_env_file=None, openai_api_key="test", app_output_language=code),
        client=cast(ResponsesAPI, responses),
    )

    extractor.extract_with_usage(
        kind=BookKind.FICTION,
        subject=None,
        chapter_title=None,
        paragraphs=[ChapterParagraph(reference="p0", text="Marta kommt herein.")],
        known_entities=[],
        second_pass=(
            SecondPassContext([ExtractedFact("Marta", "Marta kommt.")], frozenset({"p0"}))
            if second_pass
            else None
        ),
    )

    system, user = responses.requests[0]["input"]
    # The last instruction, so that no English example or rule follows it.
    assert f"and block_summary in {name}" in " ".join(system["content"].split("\n\n")[-1].split())
    assert json.loads(user["content"])["output_language"] == name


@pytest.mark.parametrize(
    "text",
    [
        "Mrs Berger opened the inn and gave her son the key.",
        "Frau Berger is the owner of the Goldener Hirsch.",
        "Jonas tells Frau Berger that he has lost his key.",
    ],
)
def test_english_fact_is_in_another_language_than_german(text: str) -> None:
    assert is_in_another_language(text, "de") is True
    assert is_in_another_language(text, "en") is False


@pytest.mark.parametrize(
    "text",
    [
        "Frau Berger öffnet das Gasthaus und gibt ihrem Sohn den Schlüssel.",
        # A quoted English title does not make the sentence English.
        "Jonas liest das Buch „The History of the World“, das er von Frau Berger bekommen hat.",
        # Words that exist in both languages decide nothing.
        "Jonas war in Hamburg.",
    ],
)
def test_german_fact_is_not_in_another_language(text: str) -> None:
    assert is_in_another_language(text, "de") is False


def test_language_without_a_word_list_is_not_judged() -> None:
    assert is_in_another_language("Frau Berger öffnet das Gasthaus.", "fr") is None
