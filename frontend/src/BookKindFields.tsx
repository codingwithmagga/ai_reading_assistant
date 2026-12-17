import {
  FormControl,
  FormControlLabel,
  FormLabel,
  Radio,
  RadioGroup,
  TextField,
} from "@mui/material";
import { BOOK_SUBJECTS, BookKind, BookSubject } from "./api";
import { Copy } from "./i18n";

/** Kind choice (novel or non-fiction) and, for non-fiction, the required subject. */
export function BookKindFields({
  copy,
  idPrefix,
  kind,
  subject,
  onKindChange,
  onSubjectChange,
  disabled,
}: {
  copy: Copy;
  idPrefix: string;
  kind: BookKind;
  subject: BookSubject | null;
  onKindChange: (kind: BookKind) => void;
  onSubjectChange: (subject: BookSubject | null) => void;
  disabled: boolean;
}) {
  const labelId = `${idPrefix}-kind-label`;

  return (
    <>
      <FormControl disabled={disabled}>
        <FormLabel id={labelId}>{copy.bookKindLabel}</FormLabel>
        <RadioGroup
          row
          aria-labelledby={labelId}
          value={kind}
          onChange={(event) => onKindChange(event.target.value as BookKind)}
        >
          <FormControlLabel value="fiction" control={<Radio />} label={copy.bookKindNovel} />
          <FormControlLabel
            value="nonfiction"
            control={<Radio />}
            label={copy.bookKindNonfiction}
          />
        </RadioGroup>
      </FormControl>
      {kind === "nonfiction" && (
        <TextField
          select
          size="small"
          id={`${idPrefix}-subject`}
          label={copy.bookSubject}
          value={subject ?? ""}
          disabled={disabled}
          onChange={(event) =>
            onSubjectChange(BOOK_SUBJECTS.find((item) => item === event.target.value) ?? null)
          }
          slotProps={{ select: { native: true }, inputLabel: { shrink: true } }}
        >
          <option value="">{copy.bookSubjectPlaceholder}</option>
          {BOOK_SUBJECTS.map((item) => (
            <option key={item} value={item}>
              {copy.bookSubjects[item]}
            </option>
          ))}
        </TextField>
      )}
    </>
  );
}
