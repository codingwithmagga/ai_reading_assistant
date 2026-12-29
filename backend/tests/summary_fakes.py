from app.schemas import BookKind
from app.summarizer import SummaryResponse
from app.summary_schemas import (
    ChapterContext,
    ChapterSummaries,
    EntitySummaryInput,
    EntitySummaryOutput,
    NonfictionChapterSummaries,
    StorySummaryInput,
)


class RecordingSummarizer:
    """Builds each summary from the previous one and the new facts; records every call.

    The story recap merges the previous recap with each chapter's narration, or its events
    when it has none; the chapter summary joins the current chapter's narrations, which are
    also the key points of a non-fiction chapter.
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
        kind: BookKind,
        author: str | None,
        chapter_title: str | None,
        chapters: list[ChapterContext],
        entities: list[EntitySummaryInput],
        story: StorySummaryInput | None,
        write_chapter_summary: bool,
    ) -> SummaryResponse:
        self.calls.append(
            {
                "kind": kind,
                "author": author,
                "chapter_title": chapter_title,
                "chapters": chapters,
                "entities": entities,
                "story": story,
                "write_chapter_summary": write_chapter_summary,
            }
        )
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
                None if story is None else _merge(story.previous_summary, story_texts(chapters))
            ),
            chapter_summary=" ".join(chapters[-1].narration) if write_chapter_summary else None,
        )
        if kind is BookKind.NONFICTION:
            summaries = NonfictionChapterSummaries(
                **summaries.model_dump(),
                key_points=chapters[-1].narration[:5] if write_chapter_summary else None,
            )
        return SummaryResponse(summaries, input_tokens=7, output_tokens=3)


def story_texts(chapters: list[ChapterContext]) -> list[str]:
    """What each chapter contributes to the story: its narration, or else its events."""
    return [
        text
        for chapter in chapters
        for text in (chapter.narration or [event.text for event in chapter.events])
    ]


def _merge(previous: str | None, texts: list[str]) -> str:
    return " | ".join([*([previous] if previous else []), "; ".join(texts)])
