import { ReactNode } from "react";
import { Box, Typography } from "@mui/material";
import { Copy } from "./i18n";

export function AppHeader({
  copy,
  actions,
}: {
  copy: Copy;
  actions?: ReactNode;
}) {
  return (
    <Box component="header" className="app-header">
      <div className="app-container app-header-content">
        <Box>
          <Typography component="h1" variant="h5">
            {copy.heading}
          </Typography>
          <Typography variant="body2" color="text.secondary">
            {copy.description}
          </Typography>
        </Box>
        {actions && <div className="header-actions">{actions}</div>}
      </div>
    </Box>
  );
}
