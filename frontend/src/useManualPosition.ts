import { FormEvent, useState } from "react";
import { Chapter } from "./api";
import { Copy } from "./i18n";

/** A manually chosen notes position that overrides the reading position. */
export function useManualPosition(copy: Copy) {
  const [manualPosition, setManualPosition] = useState<number | null>(null);
  const [manualChapterId, setManualChapterId] = useState("");
  const [percentage, setPercentage] = useState("0");
  const [positionMethod, setPositionMethod] = useState<"chapter" | "percentage">(
    "chapter",
  );
  const [manualPositionError, setManualPositionError] = useState<string | null>(null);

  /** Returns whether the entered value was accepted. */
  function applyManualPosition(
    event: FormEvent<HTMLFormElement>,
    chapters: Chapter[],
  ): boolean {
    event.preventDefault();
    if (positionMethod === "chapter") {
      const chapter = chapters.find((item) => item.id === manualChapterId);
      if (!chapter) {
        setManualPositionError(copy.invalidPositionValue);
        return false;
      }
      setManualPosition(chapter.start_position);
      setManualPositionError(null);
      return true;
    }

    const percent = Number(percentage);
    if (
      percentage.trim() === "" ||
      !Number.isFinite(percent) ||
      percent < 0 ||
      percent > 100
    ) {
      setManualPositionError(
        copy.positionRangeError.replace("{min}", "0").replace("{max}", "100"),
      );
      return false;
    }
    if (chapters.length === 0) {
      setManualPositionError(copy.noChapters);
      return false;
    }
    const totalPositions = chapters[chapters.length - 1].end_position;
    const firstPosition = chapters[0].start_position;
    setManualPosition(
      firstPosition +
        Math.round((percent / 100) * (totalPositions - firstPosition)),
    );
    return true;
  }

  return {
    manualPosition,
    manualChapterId,
    setManualChapterId,
    percentage,
    positionMethod,
    manualPositionError,
    applyManualPosition,
    followReader: () => {
      setManualPosition(null);
      setManualPositionError(null);
    },
    changeManualChapter: (chapterId: string) => {
      setManualChapterId(chapterId);
      setManualPositionError(null);
    },
    changePositionMethod: (value: "chapter" | "percentage") => {
      setPositionMethod(value);
      setManualPositionError(null);
    },
    changePercentage: (value: string) => {
      setPercentage(value);
      setManualPositionError(null);
    },
    dismissManualPositionError: () => setManualPositionError(null),
  };
}
