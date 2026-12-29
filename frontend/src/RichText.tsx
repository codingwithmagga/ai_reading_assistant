import { ReactNode } from "react";
import { RichTextSegment } from "./api";
import { BookImage } from "./BookImage";
import { Copy } from "./i18n";

/** What the images in a text need besides their segment. */
export interface ImageContext {
  bookId: string;
  copy: Copy;
}

function RichTextSegmentView({
  segment,
  bookId,
  copy,
}: ImageContext & { segment: RichTextSegment }) {
  if (segment.image_id) {
    return (
      <BookImage
        bookId={bookId}
        imageId={segment.image_id}
        segment={segment}
        copy={copy}
      />
    );
  }
  let content: ReactNode = segment.text;
  if (segment.sup) {
    content = <sup>{content}</sup>;
  }
  if (segment.sub) {
    content = <sub>{content}</sub>;
  }
  if (segment.code) {
    content = <code>{content}</code>;
  }
  if (segment.strike) {
    content = <s>{content}</s>;
  }
  if (segment.underline) {
    content = <u>{content}</u>;
  }
  if (segment.italic) {
    content = <em>{content}</em>;
  }
  if (segment.bold) {
    content = <strong>{content}</strong>;
  }
  return <>{content}</>;
}

export function RichText({
  segments,
  ...images
}: ImageContext & { segments: RichTextSegment[] }) {
  return (
    <>
      {segments.map((segment, index) => (
        <RichTextSegmentView key={index} segment={segment} {...images} />
      ))}
    </>
  );
}
