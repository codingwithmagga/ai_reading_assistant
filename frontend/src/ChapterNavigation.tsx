import ChevronLeftIcon from "@mui/icons-material/ChevronLeft";
import ChevronRightIcon from "@mui/icons-material/ChevronRight";
import { Box, Button } from "@mui/material";

import { Chapter } from "./api";
import { Copy } from "./i18n";

export function ChapterNavigation({
  copy,
  previous,
  next,
  onSelect,
}: {
  copy: Copy;
  previous: Chapter | undefined;
  next: Chapter | undefined;
  onSelect: (chapter: Chapter) => void;
}) {
  return (
    <Box
      component="nav"
      className="chapter-navigation"
      aria-label={copy.chapterNavigation}
    >
      <Button
        variant="outlined"
        startIcon={<ChevronLeftIcon />}
        disabled={!previous}
        onClick={() => previous && onSelect(previous)}
      >
        {copy.previousChapter}
      </Button>
      <Button
        variant="outlined"
        endIcon={<ChevronRightIcon />}
        disabled={!next}
        onClick={() => next && onSelect(next)}
      >
        {copy.nextChapter}
      </Button>
    </Box>
  );
}
