import { useEffect, useState } from "react";
import {
  Box,
  CircularProgress,
  Typography,
  Card,
  CardContent,
  Chip,
  Stack,
} from "@mui/material";
import { RecapEvent, getBookRecap } from "./api";
import { Copy, getErrorMessage } from "./i18n";
import { ErrorNotice } from "./ErrorNotice";

interface EventsViewProps {
  bookId: string;
  position: number | null;
  copy: Copy;
}

export function EventsView({ bookId, position, copy }: EventsViewProps) {
  const [recap, setRecap] = useState<{
    bookId: string;
    position: number;
    events: RecapEvent[];
  } | null>(null);
  const events = recap?.bookId === bookId && recap.position === position ? recap.events : [];
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!bookId || position === null) {
      setRecap(null);
      return;
    }

    let active = true;
    const loadEvents = async () => {
      setLoading(true);
      setError(null);
      try {
        const response = await getBookRecap(bookId, position);
        if (active) {
          setRecap({ bookId, position, events: response.events });
        }
      } catch (err) {
        if (active) {
          setError(getErrorMessage(err, copy));
        }
      } finally {
        if (active) {
          setLoading(false);
        }
      }
    };

    void loadEvents();
    return () => {
      active = false;
    };
  }, [bookId, position, copy]);

  if (!position && position !== 0) {
    return (
      <Box className="notes-panel-empty">
        <Typography color="text.secondary">
          {copy.notesPosition}
        </Typography>
      </Box>
    );
  }

  if (error) {
    return (
      <Box className="notes-panel-error">
        <ErrorNotice
          copy={copy}
          message={error}
          onDismiss={() => setError(null)}
        />
      </Box>
    );
  }

  if (loading) {
    return (
      <Box className="notes-panel-loading" display="flex" justifyContent="center" p={2}>
        <CircularProgress size={32} />
      </Box>
    );
  }

  if (events.length === 0) {
    return (
      <Box className="notes-panel-empty">
        <Typography color="text.secondary">
          {copy.noRecapEvents}
        </Typography>
      </Box>
    );
  }

  return (
    <Box className="events-timeline">
      <Typography variant="h6" sx={{ mb: 2 }}>
        {copy.recapTitle}
      </Typography>
      <Stack spacing={2}>
        {events.map((event) => (
          <Card
            key={event.id}
            variant="outlined"
            className="event-card"
            sx={{
              borderLeft: "4px solid",
              borderLeftColor: "primary.main",
              position: "relative",
            }}
          >
            <CardContent>
              <Box sx={{ display: "flex", justifyContent: "space-between", alignItems: "start", mb: 1 }}>
                <Typography variant="subtitle1" sx={{ fontWeight: 600 }}>
                  {event.entity.canonical_name}
                </Typography>
                <Chip
                  label={event.chapter_title || `${copy.chapter} ${event.chapter_index + 1}`}
                  size="small"
                  variant="outlined"
                />
              </Box>

              <Typography variant="body2" sx={{ mb: 1.5 }}>
                {event.text}
              </Typography>

              <Typography variant="caption" color="text.secondary">
                {copy.positionLabel}: {event.position + 1}
              </Typography>
              <details className="source-excerpt">
                <summary>{copy.source}</summary>
                <blockquote>{event.source_excerpt}</blockquote>
              </details>
            </CardContent>
          </Card>
        ))}
      </Stack>
    </Box>
  );
}
