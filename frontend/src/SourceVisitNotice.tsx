import { Button, Stack } from "@mui/material";

import { Copy } from "./i18n";
import { StatusNotice } from "./StatusNotice";

/** Shown while the reader displays a source passage instead of the reading position. */
export function SourceVisitNotice({
  copy,
  message,
  onReturn,
  onResumeHere,
}: {
  copy: Copy;
  message: string;
  onReturn: () => void;
  /** Omitted where reading cannot continue at the passage. */
  onResumeHere?: () => void;
}) {
  return (
    <StatusNotice sx={{ bgcolor: "background.paper" }}>
      {message}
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
        {onResumeHere && (
          <Button size="small" variant="outlined" onClick={onResumeHere}>
            {copy.resumeReadingHere}
          </Button>
        )}
      </Stack>
    </StatusNotice>
  );
}
