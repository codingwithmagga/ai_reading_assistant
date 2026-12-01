import { useEffect, useState } from "react";
import { useMediaQuery } from "@mui/material";

export type LookupLayout = "sidebar" | "drawer" | "sheet";

const SIDEBAR_QUERY = "(min-width: 1100px)";
/** Matches the width below MUI's "sm" breakpoint. */
const SHEET_QUERY = "(max-width: 599.98px)";
const STORAGE_KEY = "ui-lookup-sidebar";

/**
 * Owns the lookup layout and visibility. The browser remembers an open sidebar;
 * a drawer or sheet covers the page and therefore always starts closed.
 */
export function useLookupPanel() {
  const wide = useMediaQuery(SIDEBAR_QUERY, { noSsr: true });
  const phone = useMediaQuery(SHEET_QUERY, { noSsr: true });
  const layout: LookupLayout = wide ? "sidebar" : phone ? "sheet" : "drawer";
  const [sidebarOpen, setSidebarOpen] = useState(
    () => window.localStorage.getItem(STORAGE_KEY) === "open",
  );
  const [overlayOpen, setOverlayOpen] = useState(false);
  // False for a sidebar that was merely remembered, which must not take focus.
  const [openedByUser, setOpenedByUser] = useState(false);

  useEffect(() => {
    if (wide) {
      setOverlayOpen(false);
    }
  }, [wide]);

  function setOpen(open: boolean) {
    if (!wide) {
      setOverlayOpen(open);
      return;
    }
    window.localStorage.setItem(STORAGE_KEY, open ? "open" : "closed");
    setOpenedByUser(open);
    setSidebarOpen(open);
  }

  return {
    layout,
    open: wide ? sidebarOpen : overlayOpen,
    openedByUser,
    setOpen,
    closeOverlay: () => setOverlayOpen(false),
  };
}
