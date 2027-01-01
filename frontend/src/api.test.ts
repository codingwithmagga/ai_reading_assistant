import { afterEach, describe, expect, it, vi } from "vitest";
import {
  ApiError,
  deleteBook,
  getBookEntities,
  getBookJobs,
  getBookImage,
  getBookNotesExport,
  getBookRecap,
  getChapterOverview,
  getBooks,
  getChapterContent,
  getChapters,
  getExtractionCoverage,
  getReadingProgress,
  lookupBookEntity,
  restoreBackup,
  createSeries,
  getSeries,
  removeBookFromSeries,
  setBookSeries,
  cancelExtractionJob,
  getAutomaticBackup,
  getBackup,
  pauseExtractionJob,
  resumeExtractionJob,
  retrySkippedExtractionBlocks,
  rewriteSummaries,
  reExtractBook,
  startExtractionJob,
  uploadBook,
  updateBookKind,
  updateWholeBookLookup,
  getEntityLinks,
  mergeEntries,
  getMergeSuggestions,
  keepEntriesApart,
  detachEntry,
  deleteEntityLink,
} from "./api";

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("extraction coverage API client", () => {
  const chapter = {
    chapter_index: 0,
    chapter_title: null,
    paragraph_count: 3,
    extracted_paragraph_count: 2,
  };

  it("loads the coverage of a book", async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify([chapter])));
    vi.stubGlobal("fetch", fetchMock);

    await expect(getExtractionCoverage("a/b")).resolves.toEqual([chapter]);
    expect(fetchMock.mock.calls[0][0]).toBe("/api/books/a%2Fb/extraction-coverage");
  });

  it.each([
    { ...chapter, extracted_paragraph_count: 4 },
    { ...chapter, paragraph_count: 0, extracted_paragraph_count: 0 },
    { ...chapter, chapter_title: 7 },
  ])("rejects an invalid chapter %#", async (invalid) => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify([invalid]))));

    await expect(getExtractionCoverage("b1")).rejects.toThrow();
  });
});

describe("entity links API client", () => {
  const mara = { id: "m1", type: "person", canonical_name: "Mara", first_position: 0,
    book_id: "b1", book_title: "Band 1", series_volume: 1 };
  const fremde = { id: "f2", type: "person", canonical_name: "Die Fremde", first_position: 1,
    book_id: null, book_title: null, series_volume: null };
  const link = { id: "l/1", kind: "merge", entity_a: mara, entity_b: fremde, position: null };
  const foundInBook = { ...link, id: "l/2", entity_a: { ...mara, book_id: null }, position: 4 };

  it("lists, merges, detaches, and undoes corrections at a position", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(new Response(JSON.stringify([link, foundInBook])))
      .mockResolvedValueOnce(new Response(JSON.stringify([link]), { status: 201 }))
      .mockResolvedValueOnce(new Response(JSON.stringify([]), { status: 201 }))
      .mockResolvedValueOnce(new Response(null, { status: 204 }));
    vi.stubGlobal("fetch", fetchMock);

    await expect(getEntityLinks("b/2", 3)).resolves.toEqual([link, foundInBook]);
    await expect(mergeEntries("b/2", "f2", "m1", 3)).resolves.toEqual([link]);
    await expect(detachEntry("b/2", "f2", 3)).resolves.toEqual([]);
    await expect(deleteEntityLink("b/2", "l/1", 3)).resolves.toBeUndefined();

    expect(fetchMock.mock.calls.map(([url]) => url)).toEqual([
      "/api/books/b%2F2/entity-links?position=3",
      "/api/books/b%2F2/entity-links",
      "/api/books/b%2F2/entity-links",
      "/api/books/b%2F2/entity-links/l%2F1?position=3",
    ]);
    expect(JSON.parse(fetchMock.mock.calls[1][1].body)).toEqual({
      kind: "merge", entity_id: "f2", other_entity_id: "m1", position: 3,
    });
    expect(JSON.parse(fetchMock.mock.calls[2][1].body)).toEqual({
      kind: "split", entity_id: "f2", position: 3,
    });
  });

  it("lists suggested merges and keeps a pair apart", async () => {
    const suggestion = { entity_a: mara, entity_b: fremde };
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(new Response(JSON.stringify([suggestion])))
      .mockResolvedValueOnce(new Response(JSON.stringify([link]), { status: 201 }))
      .mockResolvedValueOnce(new Response(JSON.stringify([{ entity_a: mara }])));
    vi.stubGlobal("fetch", fetchMock);

    await expect(getMergeSuggestions("b/2", 3)).resolves.toEqual([suggestion]);
    await expect(keepEntriesApart("b/2", "m1", "f2", 3)).resolves.toEqual([link]);
    await expect(getMergeSuggestions("b/2", 3)).rejects.toThrow();

    expect(fetchMock.mock.calls[0][0]).toBe(
      "/api/books/b%2F2/entity-merge-suggestions?position=3",
    );
    expect(JSON.parse(fetchMock.mock.calls[1][1].body)).toEqual({
      kind: "split", entity_id: "m1", other_entity_id: "f2", position: 3,
    });
  });

  it("rejects malformed corrections and members and reports stable error codes", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(new Response(JSON.stringify([{ ...link, kind: "join" }])))
      .mockResolvedValueOnce(new Response(JSON.stringify([{ ...link, position: "4" }])))
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify([{ ...mara, aliases: [], summaries: [], members: [{ id: 1 }] }]),
        ),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({ detail: { code: "entity_link_not_found", message: "Weg." } }),
          { status: 404 },
        ),
      );
    vi.stubGlobal("fetch", fetchMock);

    await expect(getEntityLinks("b2", 0)).rejects.toThrow("invalid response");
    await expect(getEntityLinks("b2", 0)).rejects.toThrow("invalid response");
    await expect(getBookEntities("b2", 0)).rejects.toThrow("invalid response");
    await expect(deleteEntityLink("b2", "l1", 0)).rejects.toMatchObject({
      code: "entity_link_not_found",
    });
    expect(() => getEntityLinks("b2", -1)).toThrow(RangeError);
  });
});

describe("series API client", () => {
  const series = { id: "s1", name: "Saga", created_at: "2026-11-10T00:00:00Z" };
  const seriesBook = {
    id: "b/1",
    title: "Book",
    author: null,
    language: "en",
    created_at: "2026-11-10T00:00:00Z",
    status: "parsed",
    series_id: "s1",
    series_name: "Saga",
    series_volume: 2,
    kind: "fiction",
    subject: null,
    whole_book_lookup: false,
    source_hash: "hash",
  };

  it("lists and creates series and validates the responses", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(new Response(JSON.stringify([series])))
      .mockResolvedValueOnce(new Response(JSON.stringify(series), { status: 201 }))
      .mockResolvedValueOnce(new Response(JSON.stringify([{ id: 1 }])));
    vi.stubGlobal("fetch", fetchMock);

    await expect(getSeries()).resolves.toEqual([series]);
    await expect(createSeries("Saga")).resolves.toEqual(series);
    expect(fetchMock).toHaveBeenNthCalledWith(2, "/api/series", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name: "Saga" }),
    });
    await expect(getSeries()).rejects.toBeInstanceOf(ApiError);
  });

  it("assigns and removes a volume and rejects invalid volume numbers", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(new Response(JSON.stringify(seriesBook)))
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ ...seriesBook, series_id: null, series_name: null, series_volume: null })),
      );
    vi.stubGlobal("fetch", fetchMock);

    await expect(setBookSeries("b/1", "s1", 2)).resolves.toEqual(seriesBook);
    expect(fetchMock).toHaveBeenNthCalledWith(1, "/api/books/b%2F1/series", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ series_id: "s1", volume: 2 }),
    });
    await expect(removeBookFromSeries("b/1")).resolves.toMatchObject({ series_id: null });
    expect(fetchMock).toHaveBeenNthCalledWith(2, "/api/books/b%2F1/series", { method: "DELETE" });
    expect(() => setBookSeries("b", "s1", 0)).toThrow(RangeError);
    expect(() => setBookSeries("b", "s1", 1.5)).toThrow(RangeError);
  });

  it("rejects a book with an invalid volume number", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(new Response(JSON.stringify({ ...seriesBook, series_volume: 0 }))),
    );

    await expect(setBookSeries("b", "s1", 1)).rejects.toBeInstanceOf(ApiError);
  });

  it("accepts a non-fiction book with a subject", async () => {
    const book = { ...seriesBook, kind: "nonfiction", subject: "finance" };
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify(book))));

    await expect(setBookSeries("b", "s1", 2)).resolves.toEqual(book);
  });

  it.each([
    ["no kind", { kind: undefined }],
    ["no subject", { subject: undefined }],
    ["an unknown kind", { kind: "poetry" }],
    ["an unknown subject", { kind: "nonfiction", subject: "cooking" }],
    ["non-fiction without a subject", { kind: "nonfiction", subject: null }],
    ["fiction with a subject", { kind: "fiction", subject: "finance" }],
    ["no whole-book setting", { whole_book_lookup: undefined }],
    ["a novel looked up as a whole", { whole_book_lookup: true }],
  ])("rejects a book with %s", async (_name, changes) => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(new Response(JSON.stringify({ ...seriesBook, ...changes }))),
    );

    await expect(setBookSeries("b", "s1", 1)).rejects.toBeInstanceOf(ApiError);
  });
});

describe("notes API client", () => {
  it("deletes a book with DELETE and validates failures", async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(null, { status: 204 }));
    vi.stubGlobal("fetch", fetchMock);

    await expect(deleteBook("book/one")).resolves.toBeUndefined();
    expect(fetchMock).toHaveBeenCalledWith("/api/books/book%2Fone", { method: "DELETE" });

    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({ detail: { code: "book_not_found", message: "Buch nicht gefunden." } }),
        { status: 404, headers: { "Content-Type": "application/json" } },
      ),
    ));
    await expect(deleteBook("missing")).rejects.toMatchObject({
      code: "book_not_found",
    });
  });
  it("pauses, resumes, and cancels an extraction job", async () => {
    const job = {
      id: "j/1",
      book_id: "b/1",
      type: "extraction",
      status: "pending",
      progress: 0,
      min_chapter_index: 0,
      max_chapter_index: null,
      last_completed_chapter_index: null,
      last_completed_block_index: null,
      error_code: null,
      error: null,
      input_tokens: 0,
      output_tokens: 0,
      lease_expires_at: null,
      paused: true,
      resume_at: null,
      stop_request: null,
      skipped_blocks: 0,
      blocks_without_facts: 0,
      dropped_items: 0,
      skipped_summaries: 0,
      created_at: "2026-11-10T00:00:00Z",
    };
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(new Response(JSON.stringify(job)))
      .mockResolvedValueOnce(new Response(JSON.stringify({ ...job, paused: false })))
      .mockResolvedValueOnce(new Response(null, { status: 204 }))
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ detail: { code: "extraction_job_not_cancellable", message: "x" } }), {
          status: 409,
        }),
      )
      .mockResolvedValueOnce(new Response(JSON.stringify({ ...job, stop_request: "stop" })));
    vi.stubGlobal("fetch", fetchMock);

    await expect(pauseExtractionJob("b/1", "j/1")).resolves.toMatchObject({ paused: true });
    await expect(resumeExtractionJob("b/1", "j/1")).resolves.toMatchObject({ paused: false });
    await expect(cancelExtractionJob("b/1", "j/1", false)).resolves.toBeUndefined();
    await expect(cancelExtractionJob("b/1", "j/1", true)).rejects.toMatchObject({
      code: "extraction_job_not_cancellable",
    });
    await expect(pauseExtractionJob("b/1", "j/1")).rejects.toThrow("invalid response");

    expect(fetchMock).toHaveBeenNthCalledWith(
      1,
      "/api/books/b%2F1/extraction-jobs/j%2F1/pause",
      { method: "POST" },
    );
    expect(fetchMock).toHaveBeenNthCalledWith(
      3,
      "/api/books/b%2F1/extraction-jobs/j%2F1/cancel",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ keep_notes: false }),
      },
    );
  });

  it("retries skipped blocks and rejects a job without the skipped-block counts", async () => {
    const job = {
      id: "j/1",
      book_id: "b/1",
      type: "extraction",
      status: "pending",
      progress: 100,
      min_chapter_index: 0,
      max_chapter_index: null,
      last_completed_chapter_index: 1,
      last_completed_block_index: 0,
      error_code: null,
      error: null,
      input_tokens: 0,
      output_tokens: 0,
      lease_expires_at: null,
      paused: false,
      resume_at: null,
      stop_request: null,
      skipped_blocks: 2,
      blocks_without_facts: 1,
      dropped_items: 1,
      skipped_summaries: 0,
      created_at: "2026-11-10T00:00:00Z",
    };
    const withoutCounts: Partial<typeof job> = { ...job };
    delete withoutCounts.skipped_blocks;
    const withoutSummaryCount: Partial<typeof job> = { ...job };
    delete withoutSummaryCount.skipped_summaries;
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(new Response(JSON.stringify(job)))
      .mockResolvedValueOnce(new Response(JSON.stringify(withoutCounts)))
      .mockResolvedValueOnce(new Response(JSON.stringify(withoutSummaryCount)));
    vi.stubGlobal("fetch", fetchMock);

    await expect(retrySkippedExtractionBlocks("b/1", "j/1")).resolves.toMatchObject({
      skipped_blocks: 2,
    });
    await expect(retrySkippedExtractionBlocks("b/1", "j/1")).rejects.toThrow("invalid response");
    await expect(retrySkippedExtractionBlocks("b/1", "j/1")).rejects.toThrow("invalid response");

    expect(fetchMock).toHaveBeenNthCalledWith(
      1,
      "/api/books/b%2F1/extraction-jobs/j%2F1/retry-skipped",
      { method: "POST" },
    );
  });

  it("requests a rewrite of the summaries and validates the returned job", async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify({ id: "job-1" })));
    vi.stubGlobal("fetch", fetchMock);

    await expect(rewriteSummaries("b/1", "j/1")).rejects.toThrow("invalid response");
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/books/b%2F1/extraction-jobs/j%2F1/rewrite-summaries",
      { method: "POST" },
    );
  });

  it("downloads a backup without interpreting its contents", async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response('{"version":1}'));
    vi.stubGlobal("fetch", fetchMock);
    const download = await getBackup();
    expect(await download.blob.text()).toBe('{"version":1}');
    expect(download.skippedBooks).toBeNull();
    expect(fetchMock).toHaveBeenCalledWith("/api/backup");
  });

  it("reads the books a backup skipped from the response header", async () => {
    const skipped = {
      count: 3,
      books: [{ book_id: "b1", book_title: "Schönes Buch", code: "backup_notes_mismatch" }],
    };
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("{}", {
      headers: { "X-Backup-Skipped-Books": JSON.stringify(skipped) },
    })));

    await expect(getBackup()).resolves.toMatchObject({ skippedBooks: skipped });
  });

  it.each([
    "not json",
    JSON.stringify({ count: 0, books: [] }),
    JSON.stringify({ count: 1, books: [{ book_id: 1 }] }),
    // More listed books than the count.
    JSON.stringify({
      count: 1,
      books: [
        { book_id: "a", book_title: "b", code: "c" },
        { book_id: "d", book_title: "e", code: "f" },
      ],
    }),
  ])("rejects an invalid skipped-books header (%s)", async (header) => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("{}", {
      headers: { "X-Backup-Skipped-Books": header },
    })));

    await expect(getBackup()).rejects.toThrow("invalid response");
  });

  it("preserves structured backup download errors", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(
      JSON.stringify({ detail: { code: "backup_jobs_active", message: "Wait" } }),
      { status: 409 },
    )));
    await expect(getBackup()).rejects.toMatchObject({ code: "backup_jobs_active" });
  });

  it("keeps the book title of a backup error", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(
      JSON.stringify({
        detail: {
          code: "backup_notes_mismatch",
          message: "x",
          book_id: "b1",
          book_title: "Mein Buch",
        },
      }),
      { status: 409 },
    )));
    await expect(getBackup()).rejects.toMatchObject({
      code: "backup_notes_mismatch",
      bookTitle: "Mein Buch",
    });
  });

  it("uploads a backup and validates the restore response", async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response('{"restored":2}'));
    vi.stubGlobal("fetch", fetchMock);
    const file = new File(["{}"], "backup.json", { type: "application/json" });
    expect(await restoreBackup(file)).toEqual({ restored: 2 });
    const [path, options] = fetchMock.mock.calls[0];
    expect(path).toBe("/api/backup");
    expect(options.method).toBe("POST");
    expect(options.body.get("file")).toBe(file);
    fetchMock.mockResolvedValueOnce(new Response('{"restored":"2"}'));
    await expect(restoreBackup(file)).rejects.toThrow("invalid response");
  });

  it("starts extraction with the optional chapter limit", async () => {
    const job = {
      id: "job-id",
      book_id: "book/one",
      type: "extraction",
      status: "pending",
      progress: 0,
      min_chapter_index: 1,
      max_chapter_index: 2,
      last_completed_chapter_index: null,
      last_completed_block_index: null,
      error_code: null,
      error: null,
      input_tokens: 0,
      output_tokens: 0,
      lease_expires_at: null,
      paused: false,
      resume_at: null,
      stop_request: null,
      skipped_blocks: 0,
      blocks_without_facts: 0,
      dropped_items: 0,
      skipped_summaries: 0,
      created_at: "2026-11-11T00:00:00Z",
    };
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify(job), {
        status: 202,
        headers: { "Content-Type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await expect(startExtractionJob("book/one", 2, 1)).resolves.toEqual(job);

    expect(fetchMock).toHaveBeenCalledWith(
      "/api/books/book%2Fone/extraction-jobs",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ min_chapter_index: 1, max_chapter_index: 2 }),
      },
    );
  });

  it("posts a re-extraction and validates the returned job", async () => {
    const job = {
      id: "job-id",
      book_id: "book/one",
      type: "extraction",
      status: "pending",
      progress: 0,
      min_chapter_index: 0,
      max_chapter_index: null,
      last_completed_chapter_index: null,
      last_completed_block_index: null,
      error_code: null,
      error: null,
      input_tokens: 0,
      output_tokens: 0,
      lease_expires_at: null,
      paused: false,
      resume_at: null,
      stop_request: null,
      skipped_blocks: 0,
      blocks_without_facts: 0,
      dropped_items: 0,
      skipped_summaries: 0,
      created_at: "2026-11-11T00:00:00Z",
    };
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(new Response(JSON.stringify(job), { status: 202 }))
      .mockResolvedValueOnce(new Response(JSON.stringify({ id: 1 }), { status: 202 }));
    vi.stubGlobal("fetch", fetchMock);

    await expect(reExtractBook("book/one", 2, 4)).resolves.toEqual(job);
    expect(fetchMock).toHaveBeenCalledWith("/api/books/book%2Fone/re-extraction", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ min_chapter_index: 2, max_chapter_index: 4 }),
    });
    await expect(reExtractBook("book/one")).rejects.toThrow();
    expect(() => reExtractBook("book/one", 3, 1)).toThrow(RangeError);
  });

  it("validates job-list responses and rejects invalid chapter limits", async () => {
    const job = {
      id: "job-id",
      book_id: "book-id",
      type: "extraction",
      status: "running",
      progress: 35,
      min_chapter_index: 0,
      max_chapter_index: null,
      last_completed_chapter_index: 0,
      last_completed_block_index: 1,
      error_code: null,
      error: null,
      input_tokens: 10,
      output_tokens: 3,
      lease_expires_at: null,
      paused: false,
      resume_at: null,
      stop_request: null,
      skipped_blocks: 0,
      blocks_without_facts: 0,
      dropped_items: 0,
      skipped_summaries: 0,
      created_at: "2026-11-11T00:00:00Z",
    };
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify([job]), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await expect(getBookJobs("book-id")).resolves.toEqual([job]);
    expect(fetchMock).toHaveBeenCalledWith("/api/books/book-id/jobs", undefined);

    expect(() => startExtractionJob("book-id", -1)).toThrow(RangeError);
    expect(() => startExtractionJob("book-id", 1, 2)).toThrow(RangeError);
  });

  it("rejects malformed extraction job responses", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(
          JSON.stringify([
            {
              id: "job-id",
              book_id: "book-id",
              type: "extraction",
              status: "running",
              progress: 101,
              min_chapter_index: 0,
              max_chapter_index: null,
              last_completed_chapter_index: null,
              last_completed_block_index: null,
              error_code: null,
              error: null,
              input_tokens: 0,
              output_tokens: 0,
              created_at: "2026-11-11T00:00:00Z",
            },
          ]),
          {
            status: 200,
            headers: { "Content-Type": "application/json" },
          },
        ),
      ),
    );

    await expect(getBookJobs("book-id")).rejects.toMatchObject({
      message: "The server returned an invalid response.",
    });
  });

  it("requests entities with a required position and optional type", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response("[]", {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await getBookEntities("book/one", 4, "person");

    expect(fetchMock).toHaveBeenCalledWith(
      "/api/books/book%2Fone/entities?position=4&type=person",
      undefined,
    );
  });

  it("encodes lookup text and always sends the requested position", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({ query: "Marta & Co", position: 15, matches: [] }),
        {
          status: 200,
          headers: { "Content-Type": "application/json" },
        },
      ),
    );
    vi.stubGlobal("fetch", fetchMock);

    const response = await lookupBookEntity("book-id", "Marta & Co", 15);

    expect(fetchMock).toHaveBeenCalledWith(
      "/api/books/book-id/lookup?q=Marta+%26+Co&position=15",
      undefined,
    );
    expect(response).toEqual({ query: "Marta & Co", position: 15, matches: [] });
  });

  it("validates the volume labels of entries from earlier volumes", async () => {
    const entry = (label: Record<string, unknown>) => ({
      query: "Liora",
      position: 2,
      matches: [
        {
          entity: {
            id: "e1",
            type: "person",
            canonical_name: "Liora",
            first_position: 0,
            ...label,
          },
          aliases: [],
          summaries: [],
          facts: [],
          relationships: [],
        },
      ],
    });
    const respond = (body: unknown) =>
      vi.stubGlobal(
        "fetch",
        vi.fn().mockResolvedValue(new Response(JSON.stringify(body))),
      );

    respond(entry({ book_id: "b1", book_title: "Band 1", series_volume: 1 }));
    await expect(lookupBookEntity("book-id", "Liora", 2)).resolves.toMatchObject({
      matches: [{ entity: { series_volume: 1, book_title: "Band 1" } }],
    });
    respond(entry({ book_id: null, book_title: null, series_volume: null }));
    await expect(lookupBookEntity("book-id", "Liora", 2)).resolves.toBeDefined();
    respond(entry({ series_volume: 0 }));
    await expect(lookupBookEntity("book-id", "Liora", 2)).rejects.toThrow();
    respond(entry({ book_title: 7 }));
    await expect(lookupBookEntity("book-id", "Liora", 2)).rejects.toThrow();
  });

  it.each(["person", "place", "group", "object", "concept", "term", "tool", "work"])(
    "accepts the entity type %s and rejects an unknown one",
    async (type) => {
      const entity = { id: "e1", type, canonical_name: "Hebel", first_position: 0 };
      const respond = (body: unknown) =>
        vi.stubGlobal(
          "fetch",
          vi.fn().mockResolvedValue(new Response(JSON.stringify(body))),
        );

      respond([{ ...entity, aliases: [], summaries: [], members: [entity] }]);
      await expect(getBookEntities("book-id", 2)).resolves.toHaveLength(1);
      const unknown = { ...entity, type: "theory" };
      respond([{ ...unknown, aliases: [], summaries: [], members: [unknown] }]);
      await expect(getBookEntities("book-id", 2)).rejects.toThrow("invalid response");
    },
  );

  it.each([
    "description", "relationship", "event", "motivation", "definition", "example", "claim",
  ])("accepts the fact kind %s and rejects an unknown one", async (kind) => {
    const lookup = (factKind: string) => ({
      query: "Hebel",
      position: 2,
      matches: [
        {
          entity: { id: "e1", type: "term", canonical_name: "Hebel", first_position: 0 },
          aliases: [],
          summaries: [],
          facts: [
            {
              id: "f1", text: "Ein Hebel.", kind: factKind, position: 1, chapter_id: "c1",
              chapter_index: 0, chapter_title: null, source_excerpt: "Ein Hebel.",
            },
          ],
          relationships: [],
        },
      ],
    });
    const respond = (body: unknown) =>
      vi.stubGlobal(
        "fetch",
        vi.fn().mockResolvedValue(new Response(JSON.stringify(body))),
      );

    respond(lookup(kind));
    await expect(lookupBookEntity("book-id", "Hebel", 2)).resolves.toBeDefined();
    respond(lookup("opinion"));
    await expect(lookupBookEntity("book-id", "Hebel", 2)).rejects.toThrow("invalid response");
  });

  it.each([
    [{ position: 1, segments: [{ text: "Karte", image_id: "i1" }] }, true],
    [null, true],
    [{ position: -1, segments: [] }, false],
    [{ position: 1, segments: [{ image_id: "i1" }] }, false],
    ["i1", false],
  ])("validates the image of a fact (%j)", async (image, valid) => {
    const entity = { id: "e1", type: "term", canonical_name: "Hebel", first_position: 0 };
    const fact = {
      id: "f1", text: "Ein Hebel.", kind: "definition", position: 1, source_excerpt: "Hebel.",
      image,
    };
    const lookup = {
      query: "Hebel",
      position: 2,
      matches: [{
        entity, aliases: [], relationships: [],
        summaries: [{
          text: "Ein Hebel. [[Bild:1]]", position: 2, chapter_id: "c1", chapter_index: 0,
          chapter_title: null, images: image === null ? [] : [image],
        }],
        facts: [{ ...fact, chapter_id: "c1", chapter_index: 0, chapter_title: null }],
      }],
    };
    const overview = {
      position: 2,
      chapters: [{
        id: "c1", index: 0, title: null, start_position: 0, end_position: 3, summary: null,
        key_points: [], relationships: [], facts: [{ ...fact, entity }],
      }],
    };
    for (const [body, request] of [
      [lookup, () => lookupBookEntity("b", "Hebel", 2)],
      [overview, () => getChapterOverview("b", 2)],
    ] as const) {
      vi.stubGlobal(
        "fetch",
        vi.fn().mockResolvedValue(new Response(JSON.stringify(body))),
      );
      if (valid) {
        await expect(request()).resolves.toEqual(body);
      } else {
        await expect(request()).rejects.toThrow("invalid response");
      }
    }
  });

  it("requests recap with an explicit position", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          position: 0,
          story_summaries: [],
          chapter_summaries: [],
          events: [],
          characters: [],
        }),
        {
          status: 200,
          headers: { "Content-Type": "application/json" },
        },
      ),
    );
    vi.stubGlobal("fetch", fetchMock);

    await getBookRecap("book-id", 0);

    expect(fetchMock).toHaveBeenCalledWith(
      "/api/books/book-id/recap?position=0",
      undefined,
    );
  });

  it("requests a chapter overview at the explicit reading position", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({ position: 2, chapters: [] }),
        {
          status: 200,
          headers: { "Content-Type": "application/json" },
        },
      ),
    );
    vi.stubGlobal("fetch", fetchMock);

    await getChapterOverview("book-id", 2);

    expect(fetchMock).toHaveBeenCalledWith(
      "/api/books/book-id/chapter-overview?position=2",
      undefined,
    );
  });

  it("validates the summary of each chapter in the overview", async () => {
    const overviewWith = (chapter: Record<string, unknown>) => ({
      position: 2,
      chapters: [
        {
          id: "c1",
          index: 0,
          title: null,
          start_position: 0,
          end_position: 2,
          key_points: [],
          facts: [],
          relationships: [],
          ...chapter,
        },
      ],
    });
    const respond = (body: unknown) =>
      vi.stubGlobal(
        "fetch",
        vi.fn().mockResolvedValue(new Response(JSON.stringify(body))),
      );

    respond(overviewWith({ summary: "Kapitel 1 erzählt." }));
    await expect(getChapterOverview("book-id", 2)).resolves.toMatchObject({
      chapters: [{ summary: "Kapitel 1 erzählt." }],
    });
    respond(overviewWith({ summary: null }));
    await expect(getChapterOverview("book-id", 2)).resolves.toBeDefined();
    respond(overviewWith({}));
    await expect(getChapterOverview("book-id", 2)).rejects.toThrow();
    respond(overviewWith({ summary: 7 }));
    await expect(getChapterOverview("book-id", 2)).rejects.toThrow();
    respond(overviewWith({ summary: null, key_points: ["Kernaussage."] }));
    await expect(getChapterOverview("book-id", 2)).resolves.toMatchObject({
      chapters: [{ key_points: ["Kernaussage."] }],
    });
    respond(overviewWith({ summary: null, key_points: undefined }));
    await expect(getChapterOverview("book-id", 2)).rejects.toThrow();
    respond(overviewWith({ summary: null, key_points: [7] }));
    await expect(getChapterOverview("book-id", 2)).rejects.toThrow();
  });

  it("requests a notes export at the explicit reading position", async () => {
    const exportResponse = {
      book_id: "book-id",
      title: "Book",
      author: null,
      language: "en",
      position: 3,
      story_summaries: [],
      chapters: [
        { id: "c0", index: 0, title: null, summary: "Text.", key_points: ["Point."] },
      ],
      entities: [],
      relationships: [],
      events: [],
    };
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify(exportResponse), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await expect(getBookNotesExport("book/one", 3)).resolves.toEqual(
      exportResponse,
    );
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/books/book%2Fone/export?position=3",
      undefined,
    );
  });

  it("loads an image of a book as a file", async () => {
    const respond = (body: BodyInit, init: ResponseInit) => {
      const fetchMock = vi.fn().mockResolvedValue(new Response(body, init));
      vi.stubGlobal("fetch", fetchMock);
      return fetchMock;
    };

    const fetchMock = respond(new Uint8Array([1, 2]), {
      headers: { "Content-Type": "image/svg+xml" },
    });
    const image = await getBookImage("book/one", "img");
    expect(image.extension).toBe("svg");
    expect([...image.content]).toEqual([1, 2]);
    expect(fetchMock).toHaveBeenCalledWith("/api/books/book%2Fone/images/img");

    respond("<html>", { headers: { "Content-Type": "text/html" } });
    await expect(getBookImage("b", "img")).rejects.toThrow("invalid response");
    respond(JSON.stringify({ detail: { code: "image_not_found", message: "Weg." } }), {
      status: 404,
    });
    await expect(getBookImage("b", "img")).rejects.toMatchObject({ code: "image_not_found" });
  });

  it("rejects malformed nested export data", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(
          JSON.stringify({
            book_id: "book-id",
            title: "Book",
            author: null,
            language: null,
            position: 3,
            story_summaries: [],
            chapters: [],
            entities: [
              {
                id: "entity-id",
                type: "person",
                canonical_name: "Marta",
                first_position: 0,
                aliases: [{ alias: "Marta", first_position: "early" }],
                summaries: [],
                facts: [],
              },
            ],
            relationships: [],
            events: [],
          }),
          {
            status: 200,
            headers: { "Content-Type": "application/json" },
          },
        ),
      ),
    );

    await expect(getBookNotesExport("book-id", 3)).rejects.toMatchObject({
      message: "The server returned an invalid response.",
    });
  });

  it.each([
    { story_summaries: undefined },
    { chapters: undefined },
    { chapters: [{ id: "c0", index: 0, title: null, summary: null, key_points: [] }] },
    { chapters: [{ id: "c0", index: 0, title: null, summary: "Text.", key_points: [7] }] },
  ])("rejects malformed summaries in an export: %j", async (invalid) => {
    const body = {
      book_id: "book-id",
      title: "Book",
      author: null,
      language: null,
      position: 3,
      story_summaries: [],
      chapters: [],
      entities: [],
      relationships: [],
      events: [],
      ...invalid,
    };
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify(body))));

    await expect(getBookNotesExport("book-id", 3)).rejects.toMatchObject({
      message: "The server returned an invalid response.",
    });
  });

  it("rejects invalid positions before issuing a request", async () => {
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);

    expect(() => getBookRecap("book-id", -1)).toThrow(RangeError);
    expect(() => getBookEntities("book-id", Number.NaN)).toThrow(RangeError);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("preserves structured API errors for query requests", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(
          JSON.stringify({
            detail: {
              code: "invalid_reading_position",
              message: "Invalid position.",
            },
          }),
          {
            status: 422,
            headers: { "Content-Type": "application/json" },
          },
        ),
      ),
    );

    await expect(getBookRecap("book-id", 5)).rejects.toMatchObject({
      code: "invalid_reading_position",
      message: "Invalid position.",
    });
  });

  it("accepts recap summaries and rejects malformed ones", async () => {
    const summary = {
      text: "Liora left home.",
      position: 2,
      chapter_id: "c0",
      chapter_index: 0,
      chapter_title: null,
      book_id: "b1",
      book_title: "Band 1",
      series_volume: 1,
    };
    const respond = (storySummary: unknown, chapterSummary: unknown = summary) =>
      vi.stubGlobal(
        "fetch",
        vi.fn().mockResolvedValue(
          new Response(
            JSON.stringify({
              position: 2,
              story_summaries: [storySummary],
              chapter_summaries: [chapterSummary],
              events: [],
              characters: [],
            }),
          ),
        ),
      );

    respond(summary);
    await expect(getBookRecap("book-id", 2)).resolves.toMatchObject({
      story_summaries: [{ text: "Liora left home.", series_volume: 1 }],
    });
    respond({ ...summary, chapter_id: undefined });
    await expect(getBookRecap("book-id", 2)).rejects.toThrow("invalid response");
    respond({ ...summary, position: -1 });
    await expect(getBookRecap("book-id", 2)).rejects.toThrow("invalid response");
    respond({ ...summary, series_volume: 0 });
    await expect(getBookRecap("book-id", 2)).rejects.toThrow("invalid response");
    respond(summary, { ...summary, text: 7 });
    await expect(getBookRecap("book-id", 2)).rejects.toThrow("invalid response");
  });

  it("rejects successful responses that do not match the book response type", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(JSON.stringify([{ id: "book-id", title: 42 }]), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      ),
    );

    const response = getBooks();

    await expect(response).rejects.toBeInstanceOf(ApiError);
    await expect(response).rejects.toMatchObject({
      message: "The server returned an invalid response.",
    });
  });

  it("validates nested recap fields in successful responses", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(
          JSON.stringify({
            position: 2,
            events: [],
            characters: [
              {
                id: "entity-id",
                type: "unknown",
                canonical_name: "Marta",
                first_position: 0,
                aliases: [],
              },
            ],
          }),
          {
            status: 200,
            headers: { "Content-Type": "application/json" },
          },
        ),
      ),
    );

    await expect(getBookRecap("book-id", 2)).rejects.toMatchObject({
      message: "The server returned an invalid response.",
    });
  });

  it("accepts valid library, upload, chapter, and progress response shapes", async () => {
    const responseBodies = [
      JSON.stringify([
        {
          id: "book-id",
          title: "Book",
          author: null,
          language: "en",
          created_at: "2026-11-10T00:00:00Z",
          status: "parsed",
          series_id: null,
          series_name: null,
          series_volume: null,
          kind: "fiction",
          subject: null,
          whole_book_lookup: false,
          source_hash: "hash",
        },
      ]),
      JSON.stringify({
        id: "book-id",
        title: "Book",
        author: null,
        language: "en",
        created_at: "2026-11-10T00:00:00Z",
        status: "parsed",
        series_id: null,
        series_name: null,
        series_volume: null,
        kind: "fiction",
        subject: null,
        whole_book_lookup: false,
        source_hash: "hash",
        reused: false,
        error: null,
      }),
      JSON.stringify([
        {
          id: "chapter-id",
          book_id: "book-id",
          index: 0,
          title: null,
          start_position: 0,
          end_position: 0,
        },
      ]),
      JSON.stringify({
        id: "chapter-id",
        book_id: "book-id",
        index: 0,
        title: null,
        start_position: 0,
        end_position: 0,
        paragraphs: [
          {
            id: "paragraph-id",
            chapter_id: "chapter-id",
            position: 0,
            text: "Text",
          },
        ],
      }),
      JSON.stringify({ book_id: "book-id", current_position: null }),
    ];
    let responseIndex = 0;
    const fetchMock = vi.fn().mockImplementation(() =>
      Promise.resolve(
        new Response(responseBodies[responseIndex++], {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
      ),
    );
    vi.stubGlobal("fetch", fetchMock);
    const file = new File(["epub"], "book.epub");

    await expect(getBooks()).resolves.toHaveLength(1);
    await expect(uploadBook(file)).resolves.toMatchObject({
      source_hash: "hash",
      reused: false,
      error: null,
    });
    await expect(getChapters("book-id")).resolves.toHaveLength(1);
    await expect(
      getChapterContent("book-id", "chapter-id"),
    ).resolves.toMatchObject({
      paragraphs: [{ text: "Text" }],
    });
    await expect(getReadingProgress("book-id")).resolves.toEqual({
      book_id: "book-id",
      current_position: null,
    });
  });

  it("sends the failed parsing retry flag with the EPUB", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({
        id: "book-id",
        title: "Book",
        author: null,
        language: "en",
        created_at: "2026-11-10T00:00:00Z",
        status: "parsed",
        series_id: null,
        series_name: null,
        series_volume: null,
        kind: "fiction",
        subject: null,
        whole_book_lookup: false,
        source_hash: "hash",
        reused: false,
        error: null,
      }), { status: 200 }),
    );
    vi.stubGlobal("fetch", fetchMock);
    const file = new File(["epub"], "book.epub");

    await uploadBook(file, true);

    const [url, options] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/books");
    expect(options.body.get("file")).toBe(file);
    expect(options.body.get("retry_failed")).toBe("true");
  });

  it("sends the book kind and, for non-fiction, the subject with the EPUB", async () => {
    const stored = {
      id: "book-id", title: "Book", author: null, language: "en",
      created_at: "2026-11-10T00:00:00Z", status: "parsed", series_id: null,
      series_name: null, series_volume: null, kind: "nonfiction", subject: "finance",
      whole_book_lookup: false,
      source_hash: "hash", reused: false, error: null,
    };
    const fetchMock = vi.fn().mockImplementation(() =>
      Promise.resolve(new Response(JSON.stringify(stored), { status: 200 })),
    );
    vi.stubGlobal("fetch", fetchMock);
    const file = new File(["epub"], "book.epub");

    await uploadBook(file);
    await uploadBook(file, false, { kind: "nonfiction", subject: "finance" });

    const [, novelRequest] = fetchMock.mock.calls[0];
    expect(novelRequest.body.get("kind")).toBe("fiction");
    expect(novelRequest.body.has("subject")).toBe(false);
    const [, guideRequest] = fetchMock.mock.calls[1];
    expect(guideRequest.body.get("kind")).toBe("nonfiction");
    expect(guideRequest.body.get("subject")).toBe("finance");
  });

  it("switches the whole-book lookup and names a refusal", async () => {
    const stored = {
      id: "book/one", title: "Book", author: null, language: "en",
      created_at: "2026-11-10T00:00:00Z", status: "parsed", series_id: null,
      series_name: null, series_volume: null, kind: "nonfiction", subject: "finance",
      whole_book_lookup: true,
      source_hash: "hash",
    };
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(new Response(JSON.stringify(stored)))
      .mockResolvedValueOnce(new Response(JSON.stringify({
        detail: { code: "whole_book_lookup_not_allowed", message: "backend text" },
      }), { status: 409 }));
    vi.stubGlobal("fetch", fetchMock);

    await expect(updateWholeBookLookup("book/one", true)).resolves.toEqual(stored);
    expect(fetchMock).toHaveBeenCalledWith("/api/books/book%2Fone/whole-book-lookup", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ enabled: true }),
    });
    await expect(updateWholeBookLookup("book/one", true)).rejects.toMatchObject({
      code: "whole_book_lookup_not_allowed",
    });
  });

  it("changes the book kind and validates the returned book", async () => {
    const stored = {
      id: "book/one", title: "Book", author: null, language: "en",
      created_at: "2026-11-10T00:00:00Z", status: "parsed", series_id: null,
      series_name: null, series_volume: null, kind: "nonfiction", subject: "programming",
      whole_book_lookup: false,
      source_hash: "hash",
    };
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(new Response(JSON.stringify(stored)))
      .mockResolvedValueOnce(new Response(JSON.stringify({ ...stored, subject: null })))
      .mockResolvedValueOnce(new Response(JSON.stringify({
        detail: { code: "series_kind_mismatch", message: "backend text" },
      }), { status: 409 }));
    vi.stubGlobal("fetch", fetchMock);
    const choice = { kind: "nonfiction", subject: "programming" } as const;

    await expect(updateBookKind("book/one", choice)).resolves.toEqual(stored);
    expect(fetchMock).toHaveBeenCalledWith("/api/books/book%2Fone", {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ kind: "nonfiction", subject: "programming" }),
    });
    await expect(updateBookKind("book/one", choice)).rejects.toThrow(
      "The server returned an invalid response.",
    );
    await expect(updateBookKind("book/one", choice)).rejects.toMatchObject({
      code: "series_kind_mismatch",
    });
  });

  it("sends a new kind with a whole-book re-extraction", async () => {
    const job = {
      id: "job-id", book_id: "book-id", type: "extraction", status: "pending",
      progress: 0, min_chapter_index: 0, max_chapter_index: null,
      last_completed_chapter_index: null, last_completed_block_index: null,
      error_code: null, error: null, input_tokens: 0, output_tokens: 0,
      lease_expires_at: null, paused: false, resume_at: null, stop_request: null, skipped_blocks: 0, blocks_without_facts: 0,
      dropped_items: 0, skipped_summaries: 0, created_at: "2026-11-11T00:00:00Z",
    };
    const fetchMock = vi.fn().mockImplementation(() =>
      Promise.resolve(new Response(JSON.stringify(job), { status: 202 })),
    );
    vi.stubGlobal("fetch", fetchMock);

    await reExtractBook("book-id", 0, null, { kind: "nonfiction", subject: "finance" });
    await reExtractBook("book-id", 0, null, { kind: "fiction", subject: null });

    expect(JSON.parse(fetchMock.mock.calls[0][1].body)).toEqual({
      min_chapter_index: 0, max_chapter_index: null, kind: "nonfiction", subject: "finance",
    });
    expect(JSON.parse(fetchMock.mock.calls[1][1].body)).toEqual({
      min_chapter_index: 0, max_chapter_index: null, kind: "fiction",
    });
    expect(() =>
      reExtractBook("book-id", 1, null, { kind: "fiction", subject: null }),
    ).toThrow(RangeError);
    expect(() =>
      reExtractBook("book-id", 0, 2, { kind: "fiction", subject: null }),
    ).toThrow(RangeError);
  });

  it("rejects malformed nested lookup facts in successful responses", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(
          JSON.stringify({
            query: "Marta",
            position: 2,
            matches: [
              {
                entity: {
                  id: "entity-id",
                  type: "person",
                  canonical_name: "Marta",
                  first_position: 0,
                },
                aliases: [],
                facts: [
                  {
                    id: "fact-id",
                    text: "A fact",
                    kind: "unrecognized",
                    position: 1,
                    chapter_id: "chapter-id",
                    chapter_index: 0,
                    chapter_title: null,
                    source_excerpt: "Source",
                  },
                ],
                relationships: [],
              },
            ],
          }),
          {
            status: 200,
            headers: { "Content-Type": "application/json" },
          },
        ),
      ),
    );

    await expect(lookupBookEntity("book-id", "Marta", 2)).rejects.toMatchObject({
      message: "The server returned an invalid response.",
    });
  });
});

describe("automatic backup status", () => {
  const status = {
    enabled: true,
    interval_hours: 24,
    keep: 14,
    last_success_at: "2026-12-29T08:00:00Z",
    last_error: null,
    last_error_at: null,
  };

  function respondWith(body: unknown) {
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify(body)));
    vi.stubGlobal("fetch", fetchMock);
    return fetchMock;
  }

  it("loads a valid status", async () => {
    const fetchMock = respondWith(status);

    await expect(getAutomaticBackup()).resolves.toEqual(status);
    expect(fetchMock.mock.calls[0][0]).toBe("/api/backup/automatic");
  });

  it.each([
    { last_error: "something_else" },
    { last_success_at: "yesterday" },
    { enabled: "yes" },
  ])("rejects an invalid status %j", async (change) => {
    respondWith({ ...status, ...change });

    await expect(getAutomaticBackup()).rejects.toMatchObject({
      message: "The server returned an invalid response.",
    });
  });
});
