import { ReactNode } from "react";
import CloseIcon from "@mui/icons-material/Close";
import { Drawer, IconButton, Typography } from "@mui/material";

import { Copy } from "./i18n";

/** Keeps lookup out of the page, so using it does not scroll the book text. */
export function LookupDrawer({
  open,
  copy,
  onClose,
  children,
}: {
  open: boolean;
  copy: Copy;
  onClose: () => void;
  children: ReactNode;
}) {
  return (
    <Drawer
      anchor="right"
      open={open}
      onClose={onClose}
      slotProps={{
        paper: {
          className: "lookup-drawer",
          role: "dialog",
          "aria-modal": true,
          "aria-labelledby": "lookup-heading",
        },
      }}
    >
      <div className="lookup-drawer-header">
        <Typography component="h2" variant="h6" id="lookup-heading">
          {copy.notesPanel}
        </Typography>
        <IconButton aria-label={copy.close} onClick={onClose}>
          <CloseIcon />
        </IconButton>
      </div>
      {children}
    </Drawer>
  );
}
