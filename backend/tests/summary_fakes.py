from app.summarizer import SummaryResponse
from app.summary_schemas import (
    ChapterSummaries,
    EntitySummaryInput,
    EntitySummaryOutput,
    StorySummaryInput,
)


class RecordingSummarizer:
    """Builds each summary from the previous one and the new facts; records every call.

    `failures` maps a 1-based call number to an exception raised instead of answering.
    """

    def __init__(
        self,
        failures: dict[int, Exception] | None = None,
        *,
        log: list[str] | None = None,
    ) -> None:
        self.failures = failures or {}
        self.log = log
        self.calls: list[dict[str, object]] = []

    def summarize_with_usage(
        self,
        *,
        chapter_title: str | None,
        entities: list[EntitySummaryInput],
        story: StorySummaryInput | None,
    ) -> SummaryResponse:
        self.calls.append({"chapter_title": chapter_title, "entities": entities, "story": story})
        if self.log is not None:
            self.log.append(f"summary:{chapter_title}")
        failure = self.failures.get(len(self.calls))
        if failure is not None:
            raise failure
        summaries = ChapterSummaries(
            entities=[
                EntitySummaryOutput(
                    entity_ref=entity.reference,
                    summary=_merge(entity.previous_summary, [f.text for f in entity.new_facts]),
                )
                for entity in entities
            ],
            story_summary=(
                None
                if story is None
                else _merge(story.previous_summary, [e.text for e in story.new_events])
            ),
        )
        return SummaryResponse(summaries, input_tokens=7, output_tokens=3)


def _merge(previous: str | None, texts: list[str]) -> str:
    return " | ".join([*([previous] if previous else []), "; ".join(texts)])
