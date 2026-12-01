import SearchIcon from "@mui/icons-material/Search";
import { Button } from "@mui/material";

import { Copy } from "./i18n";

export function SelectionLookupAction({
  copy,
  onLookUp,
}: {
  copy: Copy;
  onLookUp: () => void;
}) {
  return (
    <Button
      className="selection-lookup"
      variant="contained"
      startIcon={<SearchIcon />}
      // Pressing the button must not clear the selection it refers to.
      onMouseDown={(event) => event.preventDefault()}
      onClick={onLookUp}
    >
      {copy.lookUpSelection}
    </Button>
  );
}
