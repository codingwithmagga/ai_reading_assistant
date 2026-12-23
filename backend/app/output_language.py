"""The configured output language: its name for prompts, and a coarse check of generated text."""

import re

DEFAULT_OUTPUT_LANGUAGE = "de"

_LANGUAGE_NAMES = {
    "da": "Danish",
    "de": "German",
    "en": "English",
    "es": "Spanish",
    "fr": "French",
    "it": "Italian",
    "nl": "Dutch",
    "pl": "Polish",
    "pt": "Portuguese",
    "sv": "Swedish",
}

# Frequent words of a language that do not exist in the other listed ones; "die", "in",
# "was", "war", "an", "her", "so", "hat", "will", "not" and the like are left out on purpose.
_FUNCTION_WORDS = {
    "de": frozenset(
        "aber als auch auf aus bei bis das dass dem den der des durch ein eine einem einen "
        "einer eines er es für gegen ihm ihn ihr ihre ihrem ihren ihrer im ist mit nach nicht "
        "nur oder sein seine seinem seinen seiner sich sie sind über um und vom von vor weil "
        "wenn werden wird wurde zu zum zur".split()
    ),
    "en": frozenset(
        "and are as at because been but by for from had has have he him his into is it its of "
        "on she that the their them they this to were when which while who with would".split()
    ),
}
# One such word can be part of a name or a quoted title.
_MIN_FOREIGN_WORDS = 2


def language_name(output_language: str) -> str:
    """The English name of a language code; a setting without a known code as it is."""
    return _LANGUAGE_NAMES.get(_primary_code(output_language), output_language)


def is_in_another_language(text: str, output_language: str) -> bool | None:
    """Whether the text reads as another known language; None if the language has no word list."""
    code = _primary_code(output_language)
    if code not in _FUNCTION_WORDS:
        return None
    words = re.findall(r"\w+", text.casefold())
    counts = {
        language: sum(word in function_words for word in words)
        for language, function_words in _FUNCTION_WORDS.items()
    }
    own = counts.pop(code)
    strongest_other = max(counts.values())
    return strongest_other >= _MIN_FOREIGN_WORDS and strongest_other > own


def _primary_code(output_language: str) -> str:
    return re.split(r"[-_]", output_language.strip().casefold(), maxsplit=1)[0]
