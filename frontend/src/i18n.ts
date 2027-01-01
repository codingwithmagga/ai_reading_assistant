import { ApiError, AutomaticBackupErrorCode, BookKind, EntityType, ExtractionJobStatus, FactKind } from "./api";

export const translations = {
  de: {
    locale: "de-DE",
    heading: "Spoilerfreier Lesebegleiter",
    description:
      "Deine Notizen bleiben auf dem Stand deiner aktuellen Leseposition.",
    offlineNotice:
      "Du bist offline. Die App-Oberfläche ist verfügbar; Bibliothek und Buchdaten benötigen eine Verbindung zum Server.",
    theme: "Darstellung",
    themeSystem: "System",
    themeLight: "Hell",
    themeDark: "Dunkel",
    language: "Sprache",
    readerContent: "Buchtext",
    settings: "Einstellungen",
    addBook: "Buch hinzufügen",
    bookActions: "Aktionen für {title}",
    extractNotes: "Notizen extrahieren",
    reExtractNotes: "Neu extrahieren",
    reExtractConfirm: "Die Notizen des gewählten Kapitelbereichs werden verworfen und neu extrahiert. Der Bereich wächst, wenn frühere Läufe ihn überlappen. Lesetext und Leseposition bleiben erhalten. Die neue Extraktion verursacht erneut Kosten für KI-Aufrufe.",
    reExtractSubmit: "Verwerfen und neu extrahieren",
    reExtractFailed: "Die Notizen konnten nicht neu extrahiert werden.",
    cancel: "Abbrechen",
    series: "Reihe",
    newSeries: "Neue Reihe…",
    seriesName: "Name der neuen Reihe",
    seriesVolume: "Band",
    seriesDialogTitle: "Reihe",
    bookKindNovel: "Roman",
    bookKindNonfiction: "Sachbuch",
    bookKindLabel: "Art des Buchs",
    bookSubject: "Fachgebiet",
    bookSubjectPlaceholder: "Fachgebiet wählen…",
    bookSubjects: {
      programming: "Programmierung",
      finance: "Finanzen",
      parenting: "Kindererziehung",
    },
    changeBookKind: "Buchart ändern…",
    bookKindDialogTitle: "Buchart ändern",
    bookKindNeedsReExtraction: "Dieses Buch hat bereits Notizen. Beim Ändern der Buchart werden die Notizen verworfen und das ganze Buch neu extrahiert. Die neue Extraktion verursacht erneut Kosten für KI-Aufrufe. Lesetext und Leseposition bleiben erhalten.",
    bookKindSaveFailed: "Die Buchart konnte nicht geändert werden.",
    bookKindJobActive: "Solange eine Extraktion läuft, lässt sich die Buchart nicht ändern.",
    bookKindSeriesMismatch: "Eine Reihe enthält nur Bücher derselben Art. Ein anderer Band dieser Reihe hat die andere Buchart; nimm das Buch erst aus der Reihe.",
    bookKindInvalid: "Ein Sachbuch braucht ein Fachgebiet, ein Roman darf keines haben.",
    bookKindNeedsWholeBook: "Die Buchart lässt sich nur ändern, wenn das ganze Buch neu extrahiert wird.",
    bookKindNotSupported: "Notizen für Sachbücher dieses Fachgebiets sind noch nicht verfügbar.",
    assignSeries: "Reihe zuordnen…",
    leaveSeries: "Aus Reihe entfernen",
    save: "Speichern",
    seriesBadge: "{name} · Band {volume}",
    noSeries: "Ohne Reihe",
    seriesLoadFailed: "Die Reihen konnten nicht geladen werden.",
    seriesSaveFailed: "Die Reihe konnte nicht gespeichert werden.",
    seriesLeaveFailed: "Das Buch konnte nicht aus der Reihe entfernt werden.",
    seriesNameTaken: "Eine Reihe mit diesem Namen existiert bereits.",
    seriesVolumeTaken: "Diese Bandnummer ist in der Reihe bereits vergeben.",
    seriesNotFound: "Die Reihe existiert nicht mehr.",
    library: "Bibliothek",
    backupTitle: "Bibliothek sichern und wiederherstellen",
    backupHelp: "Das Backup enthält alle Notizen und kurze Textbelege, auch spätere Spoiler, aber keine EPUB-Dateien oder vollständigen Buchtexte. Bewahre es privat auf und importiere nur vertrauenswürdige Backups. Lade vor der Wiederherstellung alle ursprünglichen EPUB-Dateien erneut hoch.",
    automaticBackupOff: "Automatische Backups sind nicht eingerichtet. Das README beschreibt, wie du einen Ordner dafür festlegst.",
    automaticBackupNone: "Es gibt noch kein automatisches Backup.",
    automaticBackupLast: "Letztes automatisches Backup: {time}. Es enthält die ganze Bibliothek mit Buchtext.",
    automaticBackupFailed: "Das automatische Backup ist fehlgeschlagen ({time}).",
    automaticBackupUnknown: "Der Stand der automatischen Backups konnte nicht geladen werden.",
    automaticBackupDirectoryMissing: "Der Backup-Ordner fehlt. Prüfe, ob das Laufwerk verbunden ist.",
    automaticBackupNotWritable: "Die App darf nicht in den Backup-Ordner schreiben. Prüfe die Rechte des Ordners.",
    automaticBackupNoSpace: "Der Speicherplatz reicht nicht aus.",
    automaticBackupDatabaseDamaged: "Die Datenbank ist beschädigt. Ältere Backups bleiben erhalten; stelle das letzte wieder her.",
    automaticBackupFailedOther: "Prüfe die Server-Logs.",
    backupDownload: "Backup herunterladen",
    backupFile: "Backup-Datei auswählen",
    backupRestore: "Backup wiederherstellen",
    backupWorking: "Backup wird verarbeitet …",
    backupConfirm: "Vorhandene Notizen, Extraktionen und Lesepositionen der Bücher im Backup werden ersetzt. Fortfahren?",
    backupSuccess: "Backup wurde wiederhergestellt.",
    backupDownloadFailed: "Backup konnte nicht erstellt werden.",
    backupRestoreFailed: "Backup konnte nicht wiederhergestellt werden.",
    backupJobsActive: "Warte, bis alle laufenden Verarbeitungen abgeschlossen sind. Pausierte Extraktionen müssen zuerst fortgesetzt oder abgebrochen werden.",
    backupBookMissing: "Lade zuerst für alle Bücher im Backup dieselben EPUB-Dateien hoch.",
    backupLayoutMismatch: "Die Absatzstruktur des hochgeladenen EPUBs von {book} stimmt nicht mit dem Backup überein. Lade die EPUB-Ausgabe hoch, aus der das Backup stammt.",
    backupInvalid: "Die Backup-Datei ist ungültig oder wird nicht unterstützt.",
    backupTooLarge: "Das Backup überschreitet die erlaubte Größe.",
    backupUnsupported: "Backups werden mit dieser Datenbank nicht unterstützt.",
    backupCheckpointIncompatible: "Die Extraktionseinstellungen passen bei {book} nicht zum gespeicherten Fortschritt. Stelle die ursprünglichen Einstellungen wieder her oder extrahiere das Buch neu.",
    backupSkippedSummary: "Das Backup wurde erstellt, enthält aber {count} Buch/Bücher nicht, weil deren Daten sich nicht sicher wiederherstellen lassen:",
    backupSkippedMore: "… und {count} weitere",
    backupInconsistent: "Gespeicherte Bibliotheksdaten lassen sich nicht sicher sichern oder wiederherstellen. Prüfe die Server-Logs.",
    backupUnrestorable: "Das Buch {book} hat keinen vollständig verarbeiteten Text. Lade das EPUB erneut hoch oder lösche das Buch und versuche es dann noch einmal.",
    backupNotesMismatch: "Die Notizen von {book} passen nicht zum Buchtext, zum Beispiel ein Beleg an anderer Stelle. Extrahiere das Buch über „Neu extrahieren“ neu und sichere dann erneut.",
    backupProgressInvalid: "Die Leseposition von {book} liegt außerhalb des Buchtexts. Setze die Position im Reader neu und versuche es dann noch einmal.",
    backupJobInconsistent: "Die Extraktionsjobs von {book} sind inkonsistent. Extrahiere das Buch über „Neu extrahieren“ neu und sichere dann erneut.",
    upload: "EPUB hochladen",
    chooseFile: "EPUB-Datei auswählen",
    noFile: "Keine Datei ausgewählt",
    uploading: "Wird hochgeladen …",
    uploadSuccess: "Buch wurde hochgeladen.",
    duplicateSuccess: "Dieses Buch war bereits vorhanden.",
    retryFailedParsing: "Fehlgeschlagene Imports erneut parsen",
    previousParsingFailed: "Der frühere Import ist fehlgeschlagen. Aktiviere die Checkbox, um ihn erneut zu versuchen.",
    uploadError: "Das Buch konnte nicht hochgeladen werden.",
    loadingBooks: "Bücher werden geladen …",
    refreshingBooks: "Bibliothek wird aktualisiert …",
    retry: "Erneut versuchen",
    linkedBookNotFound: "Das verlinkte Buch ist nicht in der Bibliothek. Vielleicht wurde es gelöscht.",
    linkedBookUnreadable: "Das verlinkte Buch konnte nicht eingelesen werden und lässt sich nicht öffnen.",
    emptyLibrary: "Noch keine Bücher. Lade ein DRM-freies EPUB hoch.",
    openBook: "Lesen",
    deleteBook: "Buch löschen",
    deleteBookConfirm: "Buch inklusive aller Extraktionen und Notizen löschen?",
    deleteBookSuccess: "Buch wurde gelöscht.",
    deleteBookFailed: "Das Buch konnte nicht gelöscht werden.",
    deletingBook: "Wird gelöscht …",
    author: "Autor",
    statuses: {
      uploaded: "Hochgeladen",
      parsing: "Wird verarbeitet",
      extracting: "Notizen werden erstellt",
      parsed: "Bereit zum Lesen",
      ready: "Bereit",
      error: "Fehler",
    },
    backToLibrary: "Zurück zur Bibliothek",
    loadingReader: "Leser wird geladen …",
    loadingChapter: "Kapitel wird geladen …",
    noChapters: "Dieses Buch enthält keine lesbaren Kapitel.",
    chapter: "Kapitel",
    selectChapter: "Kapitel auswählen",
    readingPosition: "Leseposition",
    positionOf: "von",
    notesPosition: "Position für Notizen",
    readerPositionActive: "Folgt der aktuellen Leseposition im Reader.",
    manualPositionActive: "Manuelle Position aktiv; der Reader-Fortschritt bleibt unverändert.",
    manualPosition: "Position manuell festlegen",
    positionMethod: "Eingabemethode",
    byChapter: "Kapitel",
    byPercentage: "Prozent im Buch",
    positionChapter: "Kapitel für Notizen",
    percentage: "Fortschritt in Prozent",
    applyPosition: "Position übernehmen",
    followReader: "Reader-Position verwenden",
    positionRangeError: "Wert muss zwischen {min} und {max} liegen.",
    invalidPositionValue: "Bitte gib eine gültige Zahl im erlaubten Bereich ein.",
    savePending: "Leseposition wird gespeichert …",
    saveFailed: "Leseposition konnte nicht gespeichert werden.",
    apiError: "Die Anfrage ist fehlgeschlagen.",
    invalidPosition: "Diese Leseposition ist für das Buch ungültig.",
    uploadTooLarge: "Die EPUB-Datei überschreitet die erlaubte Größe.",
    invalidEpub: "Die Datei ist kein gültiges, lesbares EPUB.",
    serverBookNotFound: "Das Buch wurde nicht gefunden.",
    extractionCheck: "Extraktionsstatus wird geprüft …",
    extractionThrough: "Extraktion bis",
    extractionFrom: "Extraktion ab",
    extractionRangeWarning: "Vorhandene Notizen bleiben auch außerhalb des Bereichs erhalten; frühere bekannte Entitäten können weiterhin als Kontext dienen. Der Buchtext im Reader bleibt unverändert.",
    extractionResumeFrom: "Fortsetzen ab",
    allChapters: "Alle Kapitel",
    chaptersAlreadyExtracted: "In diesem Bereich liegen Kapitel, die schon Notizen haben. Beginne beim ersten Kapitel ohne Notizen, oder nutze „Neu extrahieren“, um vorhandene Notizen zu ersetzen.",
    startExtraction: "Extraktion starten",
    retryExtraction: "Extraktion erneut versuchen",
    continueExtraction: "Extraktion fortsetzen",
    resumeInterruptedExtraction: "Extraktion wiederaufnehmen",
    extractionInterrupted: "Unterbrochen",
    extractionStatus: "KI-Extraktion",
    extractionProgress: "Extraktionsfortschritt",
    extractionErrorReference: "Fehlerreferenz",
    extractionFailed:
      "Die KI-Extraktion ist fehlgeschlagen. Bereits abgeschlossene Textblöcke bleiben erhalten.",
    extractionErrorConfig: "Die Zugangsdaten für den KI-Anbieter oder sein Programm fehlen auf dem Server.",
    extractionErrorAuthentication: "Die Anmeldung beim KI-Anbieter ist fehlgeschlagen. Prüfe die Zugangsdaten auf dem Server.",
    extractionErrorLimit: "OpenAI hat ein Limit oder Kontingent erreicht. Prüfe Limits und Guthaben.",
    extractionErrorConnection: "Die Verbindung zum KI-Anbieter ist fehlgeschlagen oder hat zu lange gedauert.",
    extractionErrorResponse: "Die KI hat nach mehreren Versuchen keine gültige Antwort geliefert.",
    extractionErrorProcessing: "Bei der Verarbeitung oder Validierung der Extraktion ist ein Fehler aufgetreten. Details zur Fehlerstelle stehen im Backend-Log.",
    extractionErrorProvider: "Der KI-Anbieter hat die Anfrage nicht erfolgreich verarbeitet. Prüfe das Backend-Log.",
    extractionRequestFailed: "Die KI-Extraktion konnte nicht gestartet werden.",
    extractionStatusFailed: "Der Extraktionsstatus konnte nicht geladen werden.",
    pauseExtraction: "Extraktion pausieren",
    resumeExtraction: "Extraktion fortsetzen",
    cancelExtraction: "Extraktion abbrechen…",
    cancelExtractionTitle: "Extraktion abbrechen?",
    cancelExtractionText: "Eine laufende Extraktion endet nach dem aktuellen Textblock. Behaltene Notizen bleiben nutzbar, und die Extraktion lässt sich später fortsetzen. Verworfene Notizen werden gelöscht; Lesetext und Leseposition bleiben erhalten.",
    cancelKeepNotes: "Notizen behalten",
    cancelDiscardNotes: "Notizen verwerfen",
    cancelBack: "Zurück",
    extractionCoverage: "Extrahiert: {done} von {total} Kapiteln",
    extractionCoveragePartialCount: "{count} teilweise",
    showExtractionCoverage: "Kapitel anzeigen",
    extractionCoverageTitle: "Extrahierte Kapitel",
    extractionCoverageDone: "Extrahiert",
    extractionCoveragePartial: "Teilweise ({percent} %)",
    extractionCoverageOpen: "Offen",
    extractionCoverageFailed: "Die extrahierten Kapitel konnten nicht geladen werden.",
    extractionSkippedBlocks: "{count} Abschnitte übersprungen",
    extractionBlocksWithoutFacts: "Abschnitte ohne Fakten: {count}",
    extractionSkippedSummaries: "Zusammenfassung für {count} Kapitel übersprungen",
    retrySkipped: "Fehlendes wiederholen",
    extractionJobNotRetryable: "Übersprungene Abschnitte lassen sich erst nach Abschluss der Extraktion wiederholen.",
    rewriteSummaries: "Zusammenfassungen neu schreiben",
    rewriteSummariesConfirm: "Alle Zusammenfassungen dieses Buches werden verworfen und aus den vorhandenen Notizen neu geschrieben, auch die Glossartexte und Kapitelzusammenfassungen. Bis das fertig ist, fehlen sie teilweise. Die Notizen selbst bleiben erhalten, und der Buchtext wird nicht neu extrahiert. Es entstehen Kosten für KI-Aufrufe.",
    rewriteSummariesSubmit: "Neu schreiben",
    extractionJobNotFinished: "Zusammenfassungen lassen sich erst nach Abschluss der Extraktion neu schreiben.",
    extractionJobNoSkippedBlocks: "Die Extraktion hat keine übersprungenen Abschnitte oder Zusammenfassungen.",
    extractionPaused: "Pausiert",
    extractionWaitingForLimit: "KI-Limit erreicht, geht weiter ab {time}",
    extractionPausing: "Wird pausiert …",
    extractionCancelling: "Wird abgebrochen …",
    extractionCancelled: "Abgebrochen, bisherige Notizen bleiben erhalten",
    extractionControlFailed: "Die Extraktion konnte nicht geändert werden.",
    extractionJobNotPausable: "Nur wartende oder laufende Extraktionen lassen sich pausieren.",
    extractionJobNotPaused: "Die Extraktion ist nicht pausiert.",
    extractionJobNotCancellable: "Diese Extraktion lässt sich nicht mehr abbrechen.",
    extractionJobCancelling: "Die Extraktion wird gerade abgebrochen.",
    extractionJobChanged: "Die Extraktion hat sich inzwischen geändert. Lade die Seite neu.",
    extractionStatuses: {
      pending: "Wartet",
      running: "Läuft",
      completed: "Abgeschlossen",
      error: "Fehler",
    },
    notesPanel: "Notizen und Nachschlagen",
    exportNotes: "Notizen exportieren",
    exportingNotes: "Export wird erstellt …",
    exportJson: "JSON herunterladen",
    exportMarkdown: "Markdown herunterladen",
    exportPosition: "Enthält Wissen bis einschließlich Position",
    exportFailed: "Notizen konnten nicht exportiert werden.",
    exportNotesMarkdown: "Notizen als Markdown exportieren",
    exportedToPosition: "Notizen bis zu deiner Leseposition ({position}) exportiert.",
    exportedWholeBook: "Notizen zum ganzen Buch exportiert.",
    emptySearchQuery: "Bitte gib einen Namen oder Begriff ein.",
    exactMatchHelp: "Suche nach einem exakten Namen oder Alias.",
    searchEntity: "Figur, Ort oder Begriff",
    search: "Suchen",
    clearSearch: "Suche leeren",
    searchLoading: "Suche läuft …",
    noSearchMatches: "Keine passenden Einträge an dieser Leseposition.",
    searchFailed: "Die Suche ist fehlgeschlagen.",
    selectionAtPosition: "Markierter Text wird an Position {position} gesucht.",
    noFacts: "Für diesen Eintrag sind hier noch keine Fakten bekannt.",
    aliases: "Bekannte Namen",
    facts: "Fakten",
    relationships: "Beziehungen",
    source: "Textbeleg",
    jumpToSource: "Zur Stelle im Buch",
    enlargeImage: "Bild vergrößern",
    illustrations: "Abbildungen",
    sourceVisit: "Du siehst eine Textstelle. Deine Leseposition bleibt bei {position}.",
    volumeVisit: "Du siehst eine Textstelle aus {volume}. Deine Leseposition in „{title}“ bleibt bei {position}.",
    returnToVolume: "Zurück zu „{title}“",
    returnToReadingPosition: "Zurück zur Leseposition",
    resumeReadingHere: "Hier weiterlesen",
    positionLabel: "Position",
    volumeLabel: "Band {volume}",
    chapterLabel: "Kapitel",
    noLookupPosition: "Für die Suche ist keine Leseposition verfügbar.",
    knownEntities: "Bekannte Einträge",
    minorEntries: "Weitere Einträge",
    noKnownEntities: "Bis zu dieser Position sind keine Einträge bekannt.",
    noKnownRelationships: "Bis zu dieser Position sind keine Beziehungen bekannt.",
    errorTitle: "Fehler",
    dismissError: "Fehlermeldung schließen",
    recapTitle: "Was bisher geschah",
    noRecapEvents: "Bis zu dieser Position sind keine Ereignisse bekannt.",
    loadingRecap: "Rückblick wird geladen …",
    chapterOverview: "Kapitelübersicht",
    readerViews: "Ansichten",
    openLookup: "Nachschlagen",
    lookUpSelection: "Auswahl nachschlagen",
    readingSettings: "Darstellung",
    fontSize: "Schriftgröße",
    fontSizes: { small: "Klein", medium: "Standard", large: "Groß", xlarge: "Sehr groß" },
    lineSpacing: "Zeilenabstand",
    lineSpacings: { compact: "Eng", normal: "Standard", wide: "Weit" },
    textWidth: "Textbreite",
    textWidths: { narrow: "Schmal", medium: "Standard", wide: "Breit" },
    fontFamily: "Schriftart",
    fontFamilies: { serif: "Mit Serifen", sans: "Ohne Serifen" },
    readingBackground: "Lesehintergrund",
    readingBackgrounds: { app: "Wie die App", light: "Hell", sepia: "Sepia", dark: "Dunkel" },
    chapterNavigation: "Kapitelwechsel",
    previousChapter: "Voriges Kapitel",
    nextChapter: "Nächstes Kapitel",
    tabReader: "Lesen",
    tabChapters: "Kapitel",
    tabGlossary: "Glossar",
    tabPersons: "Personen",
    tabEvents: "Ereignisse",
    readerMenu: "Weitere Aktionen",
    positionChip: "Stand: {percent} %",
    manualChip: "Manuell: {percent} %",
    wholeBookChip: "Ganzes Buch",
    wholeBookActive: "Die Notizen zeigen das ganze Buch, unabhängig von der Leseposition.",
    wholeBookLookup: "Ganzes Buch nachschlagen",
    wholeBookLookupHelp: "Zeigt in allen Ansichten auch, was das Buch erst nach deiner Leseposition erklärt.",
    wholeBookLookupFailed: "Die Einstellung konnte nicht gespeichert werden.",
    wholeBookLookupNotAllowed: "Nur Sachbücher lassen sich im ganzen Buch nachschlagen.",
    close: "Schließen",
    loadingDiscoveredPersons: "Entdeckte Personen werden geladen …",
    noDiscoveredPersons: "Bis zu dieser Position wurden keine Personen entdeckt.",
    personAliases: "Bekannte Namen",
    linkedEntries: "Einträge aus der Reihe",
    mergedEntries: "Zusammengeführte Einträge",
    noLinkedEntries: "Dieser Eintrag ist mit keinem Eintrag eines anderen Bandes verknüpft.",
    currentVolume: "dieser Band",
    detachEntry: "Abtrennen",
    detachEntryLabel: "{name} abtrennen",
    entityCorrections: "Korrekturen",
    entityLinkMerged: "Zusammengeführt: {a} und {b}",
    entityLinkMergedFrom: "Ab {position} zusammengeführt: {a} und {b}",
    entityLinkSplit: "Getrennt: {a} und {b}",
    undoEntityLink: "Rückgängig",
    undoEntityLinkLabel: "Rückgängig machen – {link}",
    mergeWith: "Zusammenführen mit",
    chooseEntry: "Eintrag wählen…",
    mergeEntries: "Zusammenführen",
    mergeSuggestions: "Vielleicht doppelt",
    mergeSuggestionsHint: "Diese Einträge könnten zusammengehören. Du entscheidest.",
    mergeSuggestionPair: "{a} und {b}",
    keepEntriesApart: "Getrennt lassen",
    entityKeepApartFailed: "Die Einträge konnten nicht getrennt gehalten werden.",
    entityLinksLoadFailed: "Die manuellen Korrekturen konnten nicht geladen werden.",
    entityMergeFailed: "Die Einträge konnten nicht zusammengeführt werden.",
    entityDetachFailed: "Der Eintrag konnte nicht abgetrennt werden.",
    entityLinkUndoFailed: "Die Korrektur konnte nicht rückgängig gemacht werden.",
    entityLinkEntityNotFound: "Der Eintrag ist an dieser Leseposition nicht bekannt.",
    entityLinkTypeMismatch: "Nur Einträge derselben Art können zusammengeführt werden.",
    entityLinkSameEntry: "Die Einträge sind bereits zusammengeführt.",
    entityLinkSameBook: "Einträge desselben Bandes können nur bei einem Vorschlag zusammengeführt werden.",
    entityLinkNotLinked: "Der Eintrag ist mit keinem anderen verknüpft.",
    entityLinkNotFound: "Die Korrektur existiert an dieser Leseposition nicht mehr.",
    personFacts: "Bekannte Fakten",
    summaryUntil: "Stand: Ende von {chapter}",
    newSinceSummary: "Neu seit der Zusammenfassung",
    chapterSummaries: "Kapitelzusammenfassungen",
    nothingNewSinceSummary: "Seitdem nichts Neues.",
    showEvidence: "Textbelege anzeigen ({count})",
    showAllEntries: "Alle Einträge anzeigen ({count})",
    noPersonFacts: "Für diese Person sind bis zu dieser Position keine Fakten bekannt.",
    personRelationships: "Beziehungen zwischen Personen",
    noPersonRelationships: "Bis zu dieser Position sind keine Beziehungen zwischen Personen bekannt.",
    loadingChapterOverview: "Kapitelübersicht wird geladen …",
    noChapterOverview: "Bis zu dieser Position gibt es keine Kapitelübersicht.",
    keyPoints: "Kernaussagen",
    coveredSoFar: "Bisher behandelt",
    loadingGlossary: "Glossar wird geladen …",
    noGlossary: "Bis zu dieser Position enthält das Glossar keine Einträge.",
    viewPositionPrefix: "Stand bei Position",
    factKinds: {
      description: "Beschreibung",
      relationship: "Beziehung",
      event: "Ereignis",
      motivation: "Motivation",
      definition: "Definition",
      example: "Beispiel",
      claim: "Aussage des Autors",
    } satisfies Record<FactKind, string>,
    notesLoadFailed: "Notizen konnten nicht geladen werden.",
    entityTypes: {
      person: "Person",
      place: "Ort",
      group: "Gruppe",
      object: "Gegenstand",
      concept: "Begriff",
      term: "Begriff",
      tool: "Werkzeug",
      work: "Werk",
    } satisfies Record<EntityType, string>,
    /** Replaces the texts above that only suit a novel. */
    nonfiction: {
      tabPersons: "Personen & Organisationen",
      loadingDiscoveredPersons: "Personen und Organisationen werden geladen …",
      noDiscoveredPersons: "Bis zu dieser Position wurden keine Personen oder Organisationen entdeckt.",
      noPersonFacts: "Für diesen Eintrag sind bis zu dieser Position keine Fakten bekannt.",
      personRelationships: "Beziehungen zwischen Personen und Organisationen",
      noPersonRelationships: "Bis zu dieser Position sind keine Beziehungen zwischen Personen und Organisationen bekannt.",
      searchEntity: "Begriff, Werkzeug oder Person",
      recapTitle: "Ereignisse",
      nothingNewSinceSummary: "",
    },
    nonfictionEntityTypes: { group: "Organisation" },
  },
  en: {
    locale: "en-GB",
    heading: "Spoiler-Free Reading Assistant",
    description:
      "Your notes stay up to date with your current reading position.",
    offlineNotice:
      "You are offline. The app shell is available; your library and book data require a connection to the server.",
    theme: "Theme",
    themeSystem: "System",
    themeLight: "Light",
    themeDark: "Dark",
    language: "Language",
    readerContent: "Book text",
    settings: "Settings",
    addBook: "Add book",
    bookActions: "Actions for {title}",
    extractNotes: "Extract notes",
    reExtractNotes: "Extract again",
    reExtractConfirm: "The notes of the selected chapter range are discarded and extracted again. The range grows when earlier runs overlap it. The book text and reading position are kept. The new extraction incurs the cost of AI calls again.",
    reExtractSubmit: "Discard and extract again",
    reExtractFailed: "The notes could not be extracted again.",
    cancel: "Cancel",
    series: "Series",
    newSeries: "New series…",
    seriesName: "Name of the new series",
    seriesVolume: "Volume",
    seriesDialogTitle: "Series",
    bookKindNovel: "Novel",
    bookKindNonfiction: "Non-fiction",
    bookKindLabel: "Kind of book",
    bookSubject: "Subject",
    bookSubjectPlaceholder: "Choose a subject…",
    bookSubjects: { programming: "Programming", finance: "Finance", parenting: "Parenting" },
    changeBookKind: "Change kind of book…",
    bookKindDialogTitle: "Change kind of book",
    bookKindNeedsReExtraction: "This book already has notes. Changing its kind discards the notes and extracts the whole book again. The new extraction incurs the cost of AI calls again. The book text and reading position are kept.",
    bookKindSaveFailed: "The kind of book could not be changed.",
    bookKindJobActive: "The kind of book cannot be changed while an extraction is running.",
    bookKindSeriesMismatch: "A series only holds books of the same kind. Another volume of this series has the other kind; remove the book from the series first.",
    bookKindInvalid: "A non-fiction book needs a subject, and a novel must not have one.",
    bookKindNeedsWholeBook: "The kind of book can only change when the whole book is extracted again.",
    bookKindNotSupported: "Notes for non-fiction books on this subject are not available yet.",
    assignSeries: "Assign to series…",
    leaveSeries: "Remove from series",
    save: "Save",
    seriesBadge: "{name} · Volume {volume}",
    noSeries: "Without series",
    seriesLoadFailed: "The series could not be loaded.",
    seriesSaveFailed: "The series could not be saved.",
    seriesLeaveFailed: "The book could not be removed from the series.",
    seriesNameTaken: "A series with this name already exists.",
    seriesVolumeTaken: "This volume number is already taken in the series.",
    seriesNotFound: "The series no longer exists.",
    library: "Library",
    backupTitle: "Back up and restore library",
    backupHelp: "The backup contains all notes and short source excerpts, including future spoilers, but no EPUB files or complete book text. Keep it private and only restore trusted backups. Upload all original EPUB files again before restoring.",
    automaticBackupOff: "Automatic backups are not set up. The README describes how to choose a folder for them.",
    automaticBackupNone: "There is no automatic backup yet.",
    automaticBackupLast: "Last automatic backup: {time}. It contains the whole library including the book text.",
    automaticBackupFailed: "The automatic backup failed ({time}).",
    automaticBackupUnknown: "Could not load the state of the automatic backups.",
    automaticBackupDirectoryMissing: "The backup folder is missing. Check that the drive is connected.",
    automaticBackupNotWritable: "The app may not write to the backup folder. Check the permissions of the folder.",
    automaticBackupNoSpace: "There is not enough storage space.",
    automaticBackupDatabaseDamaged: "The database is damaged. Older backups are kept; restore the latest one.",
    automaticBackupFailedOther: "Check the server logs.",
    backupDownload: "Download backup",
    backupFile: "Choose a backup file",
    backupRestore: "Restore backup",
    backupWorking: "Processing backup …",
    backupConfirm: "Existing notes, extractions and reading positions for books in the backup will be replaced. Continue?",
    backupSuccess: "Backup restored.",
    backupDownloadFailed: "Could not create backup.",
    backupRestoreFailed: "Could not restore backup.",
    backupJobsActive: "Wait until all active processing jobs have finished. Paused extractions must be resumed or cancelled first.",
    backupBookMissing: "First upload the same EPUB files for all books in the backup.",
    backupLayoutMismatch: "The paragraph structure of the uploaded EPUB for {book} does not match the backup. Upload the EPUB edition the backup was made from.",
    backupInvalid: "The backup file is invalid or unsupported.",
    backupTooLarge: "The backup exceeds the allowed size.",
    backupUnsupported: "Backups are not supported with this database.",
    backupCheckpointIncompatible: "The extraction settings for {book} do not match the saved progress. Restore the original settings or extract the book again.",
    backupSkippedSummary: "The backup was created, but {count} book(s) are not part of it because their data cannot be restored safely:",
    backupSkippedMore: "… and {count} more",
    backupInconsistent: "Stored library data cannot be backed up or restored safely. Check the server logs.",
    backupUnrestorable: "The book {book} has no fully processed text. Upload the EPUB again or delete the book, then try again.",
    backupNotesMismatch: "The notes of {book} do not match the book text, for example evidence at another position. Use \"Extract again\" for the book, then back up again.",
    backupProgressInvalid: "The reading position of {book} lies outside the book text. Set the position again in the reader, then retry.",
    backupJobInconsistent: "The extraction jobs of {book} are inconsistent. Use \"Extract again\" for the book, then back up again.",
    upload: "Upload EPUB",
    chooseFile: "Choose an EPUB file",
    noFile: "No file selected",
    uploading: "Uploading …",
    uploadSuccess: "Book uploaded.",
    duplicateSuccess: "This book was already in your library.",
    retryFailedParsing: "Retry failed imports",
    previousParsingFailed: "The previous import failed. Select the checkbox to retry it.",
    uploadError: "The book could not be uploaded.",
    loadingBooks: "Loading books …",
    refreshingBooks: "Refreshing library …",
    retry: "Try again",
    linkedBookNotFound: "The linked book is not in the library. It may have been deleted.",
    linkedBookUnreadable: "The linked book could not be imported and cannot be opened.",
    emptyLibrary: "No books yet. Upload a DRM-free EPUB to get started.",
    openBook: "Read",
    deleteBook: "Delete book",
    deleteBookConfirm: "Delete the book including all extraction data and notes?",
    deleteBookSuccess: "The book was deleted.",
    deleteBookFailed: "The book could not be deleted.",
    deletingBook: "Deleting …",
    author: "Author",
    statuses: {
      uploaded: "Uploaded",
      parsing: "Processing",
      extracting: "Creating notes",
      parsed: "Ready to read",
      ready: "Ready",
      error: "Error",
    },
    backToLibrary: "Back to library",
    loadingReader: "Loading reader …",
    loadingChapter: "Loading chapter …",
    noChapters: "This book has no readable chapters.",
    chapter: "Chapter",
    selectChapter: "Select chapter",
    readingPosition: "Reading position",
    positionOf: "of",
    notesPosition: "Notes position",
    readerPositionActive: "Following the current position in the reader.",
    manualPositionActive: "Manual position active; saved reader progress is unchanged.",
    manualPosition: "Set position manually",
    positionMethod: "Input method",
    byChapter: "Chapter",
    byPercentage: "Book percentage",
    positionChapter: "Chapter for notes",
    percentage: "Book progress in percent",
    applyPosition: "Apply position",
    followReader: "Use reader position",
    positionRangeError: "Value must be between {min} and {max}.",
    invalidPositionValue: "Enter a valid number within the allowed range.",
    savePending: "Saving reading position …",
    saveFailed: "Could not save reading position.",
    apiError: "The request failed.",
    invalidPosition: "This reading position is invalid for the book.",
    uploadTooLarge: "The EPUB file exceeds the allowed size.",
    invalidEpub: "The file is not a valid, readable EPUB.",
    serverBookNotFound: "The book could not be found.",
    extractionCheck: "Checking extraction status …",
    extractionThrough: "Extract through",
    extractionFrom: "Extract from",
    extractionRangeWarning: "Existing notes remain outside the selected range; earlier known entities may still be used as context. The reader's book text is unchanged.",
    extractionResumeFrom: "Continue from",
    allChapters: "All chapters",
    chaptersAlreadyExtracted: "This range contains chapters that already have notes. Start at the first chapter without notes, or use “Extract again” to replace existing notes.",
    startExtraction: "Start extraction",
    retryExtraction: "Retry extraction",
    continueExtraction: "Continue extraction",
    resumeInterruptedExtraction: "Resume extraction",
    extractionInterrupted: "Interrupted",
    extractionStatus: "AI extraction",
    extractionProgress: "Extraction progress",
    extractionErrorReference: "Error reference",
    extractionFailed:
      "AI extraction failed. Completed text blocks remain saved.",
    extractionErrorConfig: "The credentials for the AI provider or its program are missing on the server.",
    extractionErrorAuthentication: "Signing in to the AI provider failed. Check the credentials on the server.",
    extractionErrorLimit: "An OpenAI rate limit or quota was reached. Check limits and billing.",
    extractionErrorConnection: "The connection to the AI provider failed or timed out.",
    extractionErrorResponse: "The AI did not produce a valid response after multiple attempts.",
    extractionErrorProcessing: "An error occurred while processing or validating extraction. The backend log identifies the failure location.",
    extractionErrorProvider: "The AI provider could not process the request. Check the backend log.",
    extractionRequestFailed: "AI extraction could not be started.",
    extractionStatusFailed: "Extraction status could not be loaded.",
    pauseExtraction: "Pause extraction",
    resumeExtraction: "Resume extraction",
    cancelExtraction: "Cancel extraction…",
    cancelExtractionTitle: "Cancel extraction?",
    cancelExtractionText: "A running extraction ends after the current text block. Kept notes stay usable and the extraction can be resumed later. Discarded notes are deleted; the book text and reading position are kept.",
    cancelKeepNotes: "Keep notes",
    cancelDiscardNotes: "Discard notes",
    cancelBack: "Back",
    extractionCoverage: "Extracted: {done} of {total} chapters",
    extractionCoveragePartialCount: "{count} partly",
    showExtractionCoverage: "Show chapters",
    extractionCoverageTitle: "Extracted chapters",
    extractionCoverageDone: "Extracted",
    extractionCoveragePartial: "Partly ({percent}%)",
    extractionCoverageOpen: "Not yet",
    extractionCoverageFailed: "The extracted chapters could not be loaded.",
    extractionSkippedBlocks: "{count} text blocks skipped",
    extractionBlocksWithoutFacts: "Text blocks without facts: {count}",
    extractionSkippedSummaries: "Summary skipped for {count} chapters",
    retrySkipped: "Retry missing work",
    extractionJobNotRetryable: "Skipped blocks can only be retried once the extraction has finished.",
    rewriteSummaries: "Rewrite summaries",
    rewriteSummariesConfirm: "All summaries of this book are discarded and written again from the existing notes, including glossary entries and chapter summaries. Until this is done, some of them are missing. The notes themselves are kept, and the book text is not extracted again. This incurs the cost of AI calls.",
    rewriteSummariesSubmit: "Rewrite",
    extractionJobNotFinished: "Summaries can only be rewritten once the extraction has finished.",
    extractionJobNoSkippedBlocks: "The extraction has no skipped blocks or summaries.",
    extractionPaused: "Paused",
    extractionWaitingForLimit: "AI usage limit reached, continues from {time}",
    extractionPausing: "Pausing …",
    extractionCancelling: "Cancelling …",
    extractionCancelled: "Cancelled, notes so far are kept",
    extractionControlFailed: "The extraction could not be changed.",
    extractionJobNotPausable: "Only waiting or running extractions can be paused.",
    extractionJobNotPaused: "The extraction is not paused.",
    extractionJobNotCancellable: "This extraction can no longer be cancelled.",
    extractionJobCancelling: "The extraction is being cancelled.",
    extractionJobChanged: "The extraction has changed in the meantime. Reload the page.",
    extractionStatuses: {
      pending: "Waiting",
      running: "Running",
      completed: "Completed",
      error: "Error",
    },
    notesPanel: "Notes and lookup",
    exportNotes: "Export notes",
    exportingNotes: "Preparing export …",
    exportJson: "Download JSON",
    exportMarkdown: "Download Markdown",
    exportPosition: "Includes knowledge through position",
    exportFailed: "Notes could not be exported.",
    exportNotesMarkdown: "Export notes as Markdown",
    exportedToPosition: "Exported the notes up to your reading position ({position}).",
    exportedWholeBook: "Exported the notes of the whole book.",
    emptySearchQuery: "Enter a name or concept to search.",
    exactMatchHelp: "Search for an exact name or alias.",
    searchEntity: "Character, place, or concept",
    search: "Search",
    clearSearch: "Clear search",
    searchLoading: "Searching …",
    noSearchMatches: "No matching entries at this reading position.",
    searchFailed: "The search failed.",
    selectionAtPosition: "Selected text will be searched at position {position}.",
    noFacts: "No facts are known for this entry at this position.",
    aliases: "Known names",
    facts: "Facts",
    relationships: "Relationships",
    source: "Source excerpt",
    jumpToSource: "Jump to passage",
    enlargeImage: "Enlarge image",
    illustrations: "Figures",
    sourceVisit: "You are viewing a passage. Your reading position stays at {position}.",
    volumeVisit: "You are viewing a passage from {volume}. Your reading position in “{title}” stays at {position}.",
    returnToVolume: "Back to “{title}”",
    returnToReadingPosition: "Back to reading position",
    resumeReadingHere: "Continue reading here",
    positionLabel: "Position",
    volumeLabel: "Volume {volume}",
    chapterLabel: "Chapter",
    noLookupPosition: "No reading position is available for lookup.",
    knownEntities: "Known entries",
    minorEntries: "More entries",
    noKnownEntities: "No entries are known up to this position.",
    noKnownRelationships: "No relationships are known up to this position.",
    errorTitle: "Error",
    dismissError: "Dismiss error",
    recapTitle: "What has happened so far",
    noRecapEvents: "No events are known up to this position.",
    loadingRecap: "Loading recap …",
    chapterOverview: "Chapter overview",
    readerViews: "Views",
    openLookup: "Look up",
    lookUpSelection: "Look up selection",
    readingSettings: "Reading settings",
    fontSize: "Font size",
    fontSizes: { small: "Small", medium: "Default", large: "Large", xlarge: "Extra large" },
    lineSpacing: "Line spacing",
    lineSpacings: { compact: "Compact", normal: "Default", wide: "Wide" },
    textWidth: "Text width",
    textWidths: { narrow: "Narrow", medium: "Default", wide: "Wide" },
    fontFamily: "Font",
    fontFamilies: { serif: "Serif", sans: "Sans-serif" },
    readingBackground: "Reading background",
    readingBackgrounds: { app: "Match the app", light: "Light", sepia: "Sepia", dark: "Dark" },
    chapterNavigation: "Chapter navigation",
    previousChapter: "Previous chapter",
    nextChapter: "Next chapter",
    tabReader: "Read",
    tabChapters: "Chapters",
    tabGlossary: "Glossary",
    tabPersons: "Persons",
    tabEvents: "Events",
    readerMenu: "More actions",
    positionChip: "As of: {percent}%",
    manualChip: "Manual: {percent}%",
    wholeBookChip: "Whole book",
    wholeBookActive: "The notes cover the whole book, whatever the reading position.",
    wholeBookLookup: "Look up the whole book",
    wholeBookLookupHelp: "All views also show what the book explains only after your reading position.",
    wholeBookLookupFailed: "The setting could not be saved.",
    wholeBookLookupNotAllowed: "Only non-fiction books can be looked up as a whole.",
    close: "Close",
    loadingDiscoveredPersons: "Loading discovered persons …",
    noDiscoveredPersons: "No persons have been discovered up to this position.",
    personAliases: "Known names",
    linkedEntries: "Entries from the series",
    mergedEntries: "Merged entries",
    noLinkedEntries: "This entry is not linked to an entry of another volume.",
    currentVolume: "this volume",
    detachEntry: "Detach",
    detachEntryLabel: "Detach {name}",
    entityCorrections: "Corrections",
    entityLinkMerged: "Merged: {a} and {b}",
    entityLinkMergedFrom: "Merged from {position}: {a} and {b}",
    entityLinkSplit: "Separated: {a} and {b}",
    undoEntityLink: "Undo",
    undoEntityLinkLabel: "Undo – {link}",
    mergeWith: "Merge with",
    chooseEntry: "Choose an entry…",
    mergeEntries: "Merge",
    mergeSuggestions: "Possibly duplicates",
    mergeSuggestionsHint: "These entries might belong together. You decide.",
    mergeSuggestionPair: "{a} and {b}",
    keepEntriesApart: "Keep apart",
    entityKeepApartFailed: "The entries could not be kept apart.",
    entityLinksLoadFailed: "The manual corrections could not be loaded.",
    entityMergeFailed: "The entries could not be merged.",
    entityDetachFailed: "The entry could not be detached.",
    entityLinkUndoFailed: "The correction could not be undone.",
    entityLinkEntityNotFound: "The entry is not known at this reading position.",
    entityLinkTypeMismatch: "Only entries of the same kind can be merged.",
    entityLinkSameEntry: "The entries are already merged.",
    entityLinkSameBook: "Entries of the same volume can only be merged where this is suggested.",
    entityLinkNotLinked: "The entry is not linked to another one.",
    entityLinkNotFound: "The correction no longer exists at this reading position.",
    personFacts: "Known facts",
    summaryUntil: "As of the end of {chapter}",
    newSinceSummary: "New since the summary",
    chapterSummaries: "Chapter summaries",
    nothingNewSinceSummary: "Nothing new since then.",
    showEvidence: "Show text evidence ({count})",
    showAllEntries: "Show all entries ({count})",
    noPersonFacts: "No facts are known for this person up to this position.",
    personRelationships: "Relationships between persons",
    noPersonRelationships: "No relationships between persons are known up to this position.",
    loadingChapterOverview: "Loading chapter overview …",
    noChapterOverview: "No chapter overview is available up to this position.",
    keyPoints: "Key takeaways",
    coveredSoFar: "Covered so far",
    loadingGlossary: "Loading glossary …",
    noGlossary: "The glossary has no entries up to this position.",
    viewPositionPrefix: "As of position",
    factKinds: {
      description: "Description",
      relationship: "Relationship",
      event: "Event",
      motivation: "Motivation",
      definition: "Definition",
      example: "Example",
      claim: "Author's claim",
    } satisfies Record<FactKind, string>,
    notesLoadFailed: "Notes could not be loaded.",
    entityTypes: {
      person: "Person",
      place: "Place",
      group: "Group",
      object: "Object",
      concept: "Concept",
      term: "Term",
      tool: "Tool",
      work: "Work",
    } satisfies Record<EntityType, string>,
    /** Replaces the texts above that only suit a novel. */
    nonfiction: {
      tabPersons: "People & organizations",
      loadingDiscoveredPersons: "Loading people and organizations …",
      noDiscoveredPersons: "No people or organizations have been discovered up to this position.",
      noPersonFacts: "No facts are known for this entry up to this position.",
      personRelationships: "Relationships between people and organizations",
      noPersonRelationships: "No relationships between people and organizations are known up to this position.",
      searchEntity: "Term, tool, or person",
      recapTitle: "Events",
      nothingNewSinceSummary: "",
    },
    nonfictionEntityTypes: { group: "Organization" },
  },
} as const;

export type Language = keyof typeof translations;
type Texts<T> = T extends string ? string : { readonly [K in keyof T]: Texts<T[K]> };

export type Copy = Texts<(typeof translations)[Language]>;

/** The texts for the views of a book: non-fiction words some labels differently. */
export function copyForBookKind(copy: Copy, kind: BookKind): Copy {
  if (kind === "fiction") {
    return copy;
  }
  return {
    ...copy,
    ...copy.nonfiction,
    entityTypes: { ...copy.entityTypes, ...copy.nonfictionEntityTypes },
  };
}
export type ExtractionStatusCopy = Record<ExtractionJobStatus, string>;

export function isLanguage(value: string): value is Language {
  return Object.prototype.hasOwnProperty.call(translations, value);
}

export function getExtractionErrorMessage(code: string | null, copy: Copy): string {
  switch (code) {
    case "ExtractionConfigurationError":
      return copy.extractionErrorConfig;
    case "AuthenticationError":
    case "PermissionDeniedError":
    case "ClaudeAuthenticationError":
      return copy.extractionErrorAuthentication;
    case "RateLimitError":
      return copy.extractionErrorLimit;
    case "APIConnectionError":
    case "APITimeoutError":
    case "ClaudeConnectionError":
      return copy.extractionErrorConnection;
    case "InvalidExtractionOutputError":
      return copy.extractionErrorResponse;
    case "UnsupportedBookKindError":
      return copy.bookKindNotSupported;
    case "ValueError":
    case "ValidationError":
    case "ExtractionBookNotReadyError":
      return copy.extractionErrorProcessing;
    case "APIError":
    case "APIStatusError":
    case "BadRequestError":
    case "InternalServerError":
    case "OpenAIError":
    case "ClaudeError":
      return copy.extractionErrorProvider;
    default:
      return copy.extractionErrorProcessing;
  }
}

function formatBook(template: string, error: ApiError): string {
  return template.replace("{book}", `„${error.bookTitle ?? "?"}“`);
}

export function getAutomaticBackupError(code: AutomaticBackupErrorCode, copy: Copy): string {
  switch (code) {
    case "directory_missing":
      return copy.automaticBackupDirectoryMissing;
    case "not_writable":
      return copy.automaticBackupNotWritable;
    case "no_space":
      return copy.automaticBackupNoSpace;
    case "database_damaged":
      return copy.automaticBackupDatabaseDamaged;
    case "unsupported_database":
      return copy.backupUnsupported;
    case "failed":
      return copy.automaticBackupFailedOther;
  }
}

/** Why a book was left out of a backup; the same reasons as for a refused backup. */
export function getSkippedBookMessage(
  book: { book_title: string; code: string },
  copy: Copy,
): string {
  return getErrorMessage(new ApiError("", book.code, book.book_title), copy);
}

export function getErrorMessage(error: unknown, copy: Copy): string {
  if (error instanceof ApiError) {
    switch (error.code) {
      case "invalid_reading_position":
        return copy.invalidPosition;
      case "upload_too_large":
        return copy.uploadTooLarge;
      case "invalid_epub":
        return copy.invalidEpub;
      case "book_not_found":
        return copy.serverBookNotFound;
      case "extraction_job_not_pausable":
        return copy.extractionJobNotPausable;
      case "extraction_job_not_paused":
        return copy.extractionJobNotPaused;
      case "extraction_job_not_retryable":
        return copy.extractionJobNotRetryable;
      case "extraction_job_not_finished":
        return copy.extractionJobNotFinished;
      case "extraction_job_no_skipped_blocks":
        return copy.extractionJobNoSkippedBlocks;
      case "extraction_job_not_cancellable":
        return copy.extractionJobNotCancellable;
      case "extraction_job_cancelling":
        return copy.extractionJobCancelling;
      case "extraction_job_busy":
      case "job_not_found":
        return copy.extractionJobChanged;
      case "chapters_already_extracted":
        return copy.chaptersAlreadyExtracted;
      case "extraction_job_active":
        return copy.bookKindJobActive;
      case "series_kind_mismatch":
        return copy.bookKindSeriesMismatch;
      case "invalid_book_kind":
        return copy.bookKindInvalid;
      case "kind_change_needs_whole_book":
        return copy.bookKindNeedsWholeBook;
      case "book_kind_not_supported":
        return copy.bookKindNotSupported;
      case "series_name_taken":
        return copy.seriesNameTaken;
      case "series_volume_taken":
        return copy.seriesVolumeTaken;
      case "series_not_found":
        return copy.seriesNotFound;
      case "entity_link_entity_not_found":
        return copy.entityLinkEntityNotFound;
      case "entity_link_type_mismatch":
        return copy.entityLinkTypeMismatch;
      case "entity_link_same_entry":
        return copy.entityLinkSameEntry;
      case "entity_link_same_book":
        return copy.entityLinkSameBook;
      case "entity_link_not_linked":
        return copy.entityLinkNotLinked;
      case "entity_link_not_found":
        return copy.entityLinkNotFound;
      case "whole_book_lookup_not_allowed":
        return copy.wholeBookLookupNotAllowed;
      case "backup_jobs_active":
        return copy.backupJobsActive;
      case "backup_book_missing":
        return copy.backupBookMissing;
      case "backup_layout_mismatch":
        return formatBook(copy.backupLayoutMismatch, error);
      case "invalid_backup":
        return copy.backupInvalid;
      case "backup_too_large":
        return copy.backupTooLarge;
      case "backup_unsupported_database":
        return copy.backupUnsupported;
      case "backup_checkpoint_incompatible":
        return formatBook(copy.backupCheckpointIncompatible, error);
      case "backup_inconsistent_data":
        return copy.backupInconsistent;
      case "backup_unrestorable_book":
        return formatBook(copy.backupUnrestorable, error);
      case "backup_notes_mismatch":
        return formatBook(copy.backupNotesMismatch, error);
      case "backup_progress_invalid":
        return formatBook(copy.backupProgressInvalid, error);
      case "backup_job_inconsistent":
        return formatBook(copy.backupJobInconsistent, error);
      default:
        return error.code ? error.message || copy.apiError : copy.apiError;
    }
  }
  return copy.apiError;
}

export function getStatusLabel(status: string, copy: Copy): string {
  return (
    Object.entries(copy.statuses).find(([key]) => key === status)?.[1] ??
    status
  );
}

export function getEntityTypeLabel(type: EntityType, copy: Copy): string {
  return copy.entityTypes[type];
}

export function getSavedLanguage(): Language {
  const savedLanguage = window.localStorage.getItem("ui-language");
  return savedLanguage && isLanguage(savedLanguage) ? savedLanguage : "de";
}
