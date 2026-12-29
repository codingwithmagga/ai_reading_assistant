import { useState } from "react";
import CloseIcon from "@mui/icons-material/Close";
import { Dialog, DialogActions, IconButton } from "@mui/material";
import { bookImageUrl, RichTextSegment } from "./api";
import { Copy } from "./i18n";

/** An image of the book in the width of the text; a tap opens it in its own size. */
export function BookImage({
  bookId,
  imageId,
  segment,
  copy,
}: {
  bookId: string;
  imageId: string;
  segment: RichTextSegment;
  copy: Copy;
}) {
  const [enlarged, setEnlarged] = useState(false);
  const { text: alt, width, height } = segment;
  const source = bookImageUrl(bookId, imageId);
  return (
    <>
      <button
        type="button"
        className="book-image"
        aria-label={alt ? `${copy.enlargeImage}: ${alt}` : copy.enlargeImage}
        onClick={() => setEnlarged(true)}
      >
        {/* With its size the image takes its space before it is loaded, so the text does not
            move below the reader; without a size it is loaded at once. */}
        <img
          src={source}
          alt={alt}
          width={width ?? undefined}
          height={height ?? undefined}
          loading={width && height ? "lazy" : "eager"}
        />
      </button>
      <Dialog
        fullScreen
        open={enlarged}
        onClose={() => setEnlarged(false)}
        slotProps={{ paper: { "aria-label": alt || copy.enlargeImage } }}
      >
        <DialogActions>
          <IconButton aria-label={copy.close} onClick={() => setEnlarged(false)}>
            <CloseIcon />
          </IconButton>
        </DialogActions>
        <div className="book-image-large">
          <img src={source} alt={alt} />
        </div>
      </Dialog>
    </>
  );
}
