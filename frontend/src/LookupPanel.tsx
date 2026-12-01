import { ReactNode, useEffect, useLayoutEffect, useRef, useState } from "react";
import CloseIcon from "@mui/icons-material/Close";
import { Drawer, IconButton, Paper, Typography } from "@mui/material";

import { Copy } from "./i18n";
import { LOOKUP_TOGGLE_ID } from "./readerViews";
import { LookupLayout } from "./useLookupPanel";

function PanelContent({
  copy,
  onClose,
  children,
}: {
  copy: Copy;
  onClose: () => void;
  children: ReactNode;
}) {
  return (
    <>
      <div className="lookup-panel-header">
        <Typography component="h2" variant="h6" id="lookup-heading">
          {copy.notesPanel}
        </Typography>
        <IconButton aria-label={copy.close} onClick={onClose}>
          <CloseIcon />
        </IconButton>
      </div>
      {children}
    </>
  );
}

/** Stays beside the page below the sticky header and scrolls on its own. */
function LookupSidebar({
  takeFocus,
  copy,
  onClose,
  children,
}: {
  takeFocus: boolean;
  copy: Copy;
  onClose: () => void;
  children: ReactNode;
}) {
  const sidebar = useRef<HTMLElement>(null);
  const [headerBottom, setHeaderBottom] = useState(0);

  useLayoutEffect(() => {
    setHeaderBottom(
      document.querySelector(".reader-header")?.getBoundingClientRect().bottom ??
        0,
    );
  }, []);

  // Keyboard users would otherwise have to tab through the whole page.
  useEffect(() => {
    if (takeFocus) {
      sidebar.current?.focus({ preventScroll: true });
    }
  }, [takeFocus]);

  return (
    <Paper
      component="aside"
      variant="outlined"
      className="lookup-sidebar"
      ref={sidebar}
      tabIndex={-1}
      aria-labelledby="lookup-heading"
      style={{ "--lookup-top": `${headerBottom}px` } as object}
    >
      <PanelContent
        copy={copy}
        onClose={() => {
          // This button disappears, so the focus returns to the magnifier.
          document
            .getElementById(LOOKUP_TOGGLE_ID)
            ?.focus({ preventScroll: true });
          onClose();
        }}
      >
        {children}
      </PanelContent>
    </Paper>
  );
}

/**
 * Keeps lookup out of the book text, so using it never scrolls past later
 * passages: a sidebar, a drawer, or a bottom sheet, depending on the width.
 */
export function LookupPanel({
  layout,
  open,
  takeFocus,
  copy,
  onClose,
  children,
}: {
  layout: LookupLayout;
  open: boolean;
  takeFocus: boolean;
  copy: Copy;
  onClose: () => void;
  children: ReactNode;
}) {
  if (layout === "sidebar") {
    return open ? (
      <LookupSidebar takeFocus={takeFocus} copy={copy} onClose={onClose}>
        {children}
      </LookupSidebar>
    ) : null;
  }
  return (
    <Drawer
      anchor={layout === "sheet" ? "bottom" : "right"}
      open={open}
      onClose={onClose}
      slotProps={{
        paper: {
          className: layout === "sheet" ? "lookup-sheet" : "lookup-drawer",
          role: "dialog",
          "aria-modal": true,
          "aria-labelledby": "lookup-heading",
        },
      }}
    >
      <PanelContent copy={copy} onClose={onClose}>
        {children}
      </PanelContent>
    </Drawer>
  );
}
