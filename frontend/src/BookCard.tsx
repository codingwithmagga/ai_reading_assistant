import { useId, useState } from "react";
import MoreVertIcon from "@mui/icons-material/MoreVert";
import { Button, Card, IconButton, Menu, MenuItem, Typography } from "@mui/material";
import { Book } from "./api";
import { Copy, getStatusLabel } from "./i18n";
import { ExtractionDialog } from "./ExtractionDialog";
import { ExtractionStatus } from "./ExtractionStatus";
import { StatusNotice } from "./StatusNotice";
import { useExtraction } from "./useExtraction";

export function BookCard({
  book,
  copy,
  onOpen,
  onDelete,
  openDisabled,
  deleteDisabled,
  deleting,
}: {
  book: Book;
  copy: Copy;
  onOpen: () => void;
  onDelete: () => void;
  openDisabled: boolean;
  deleteDisabled: boolean;
  deleting: boolean;
}) {
  const [menuAnchor, setMenuAnchor] = useState<HTMLElement | null>(null);
  const menuId = useId();
  const extraction = useExtraction(book, copy);

  return (
    <Card component="li" variant="outlined" className="book-card">
      <div className="book-card-copy">
        <Typography component="h3" variant="h6">
          {book.title}
        </Typography>
        <Typography variant="body2" color="text.secondary">
          {book.author && `${book.author} · `}
          {getStatusLabel(book.status, copy)}
        </Typography>
      </div>
      <div className="book-card-actions">
        <Button variant="contained" onClick={onOpen} disabled={openDisabled}>
          {copy.openBook}
        </Button>
        <IconButton
          aria-label={copy.bookActions.replace("{title}", book.title)}
          aria-haspopup="menu"
          aria-controls={menuAnchor ? menuId : undefined}
          aria-expanded={Boolean(menuAnchor)}
          onClick={(event) => setMenuAnchor(event.currentTarget)}
        >
          <MoreVertIcon />
        </IconButton>
        <Menu
          id={menuId}
          anchorEl={menuAnchor}
          open={Boolean(menuAnchor)}
          onClose={() => setMenuAnchor(null)}
        >
          {extraction.supported && (
            <MenuItem
              disabled={!extraction.canStart}
              onClick={() => {
                setMenuAnchor(null);
                extraction.openDialog();
              }}
            >
              {copy.extractNotes}
            </MenuItem>
          )}
          {extraction.supported && (
            <MenuItem
              disabled={!extraction.canReExtract}
              onClick={() => {
                setMenuAnchor(null);
                void extraction.reExtract();
              }}
            >
              {copy.reExtractNotes}
            </MenuItem>
          )}
          <MenuItem
            disabled={deleteDisabled}
            sx={{ color: "error.main" }}
            onClick={() => {
              setMenuAnchor(null);
              onDelete();
            }}
          >
            {copy.deleteBook}
          </MenuItem>
        </Menu>
      </div>
      {deleting && <StatusNotice loading>{copy.deletingBook}</StatusNotice>}
      <ExtractionStatus copy={copy} extraction={extraction} />
      <ExtractionDialog book={book} copy={copy} extraction={extraction} />
    </Card>
  );
}
