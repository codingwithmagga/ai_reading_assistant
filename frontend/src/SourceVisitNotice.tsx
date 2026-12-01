import { Button, Stack } from "@mui/material";

import { Copy } from "./i18n";
import { StatusNotice } from "./StatusNotice";

/** Shown while the reader displays a source passage instead of the reading position. */
export function SourceVisitNotice({
  copy,
  readingPosition,
  onReturn,
  onResumeHere,
}: {
  copy: Copy;
  readingPosition: number;
  onReturn: () => void;
  onResumeHere: () => void;
}) {
  return (
    // Stays at the lower screen edge, because the page scrolls to the passage.
    <StatusNotice
      sx={{
        position: "sticky",
        // Phones show the view tabs at the bottom edge.
        bottom: { xs: 56, sm: 8 },
        zIndex: 1,
        mt: 1,
        bgcolor: "background.paper",
      }}
    >
      {copy.sourceVisit.replace("{position}", String(readingPosition + 1))}
      <Stack
        component="span"
        direction="row"
        spacing={1}
        flexWrap="wrap"
        useFlexGap
        sx={{ mt: 1 }}
      >
        <Button size="small" variant="contained" onClick={onReturn}>
          {copy.returnToReadingPosition}
        </Button>
        <Button size="small" variant="outlined" onClick={onResumeHere}>
          {copy.resumeReadingHere}
        </Button>
      </Stack>
    </StatusNotice>
  );
}
