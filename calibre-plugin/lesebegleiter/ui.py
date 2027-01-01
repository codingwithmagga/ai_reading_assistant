"""The toolbar button and its menu. Runs in the GUI thread; slow work goes to jobs."""

from functools import partial
from html import escape

from calibre.gui2 import Dispatcher, error_dialog, info_dialog, open_url, question_dialog
from calibre.gui2.actions import InterfaceAction
from calibre.gui2.threaded_jobs import ThreadedJob

from calibre_plugins.lesebegleiter import jobs, library
from calibre_plugins.lesebegleiter.api_client import (
    LesebegleiterError,
    book_url,
    normalize_base_url,
)
from calibre_plugins.lesebegleiter.config import prefs
from calibre_plugins.lesebegleiter.kind_dialog import KindDialog
from calibre_plugins.lesebegleiter.matching import Link

TITLE = "Lesebegleiter"


class LesebegleiterAction(InterfaceAction):
    name = "Lesebegleiter"
    action_spec = (TITLE, None, "Das ausgewählte Buch im Lesebegleiter öffnen", ())
    action_type = "current"
    action_add_menu = True

    def genesis(self):
        self.job = None
        self.qaction.setIcon(get_icons("images/icon.png", "Lesebegleiter"))
        self.qaction.triggered.connect(self.open_selected)
        menu = self.qaction.menu()
        for unique_name, text, callback in (
            ("open", "Im Lesebegleiter öffnen", self.open_selected),
            ("sync", "Abgleichen", self.start_sync),
            ("column", "Spalte „Lesebegleiter“ anlegen …", self.offer_column),
            ("settings", "Einstellungen …", self.show_settings),
        ):
            self.create_menu_action(menu, unique_name, text, triggered=callback)

    def initialization_complete(self):
        self._refresh_column()

    def library_changed(self, db):
        self._refresh_column()

    def show_settings(self, *_args):
        self.interface_action_base_plugin.do_user_config(self.gui)

    # Opening and uploading

    def open_selected(self, *_args):
        calibre_ids = (
            self.gui.library_view.get_selected_ids()
            if self.gui.current_view() is self.gui.library_view
            else []
        )
        if not calibre_ids:
            self._show_error("Es ist kein Buch ausgewählt.")
            return
        if len(calibre_ids) > 1:
            self._show_error("Bitte wähle genau ein Buch aus.")
            return
        api = self.gui.current_db.new_api
        calibre_id = calibre_ids[0]
        title = api.field_for("title", calibre_id)
        self._run(
            f"„{title}“ im Lesebegleiter suchen",
            jobs.find_book,
            (api, calibre_id),
            partial(self._book_searched, api, calibre_id, title),
        )

    def _book_searched(self, api, calibre_id, title, base_url, result):
        if result.link is not None:
            self._store_links(api, {calibre_id: result.link})
            open_url(book_url(base_url, result.link.app_book_id))
            return
        if result.was_linked:
            self._store_links(api, {}, {calibre_id})
        if not result.has_epub:
            self._show_error(
                f"„{title}“ hat in calibre kein EPUB. Der Lesebegleiter braucht dieses Format; "
                "calibre kann das Buch umwandeln."
            )
            return
        dialog = KindDialog(self.gui, title)
        if dialog.exec() != KindDialog.DialogCode.Accepted:
            return
        kind, subject = dialog.choice()
        self._run(
            f"„{title}“ in den Lesebegleiter hochladen",
            jobs.upload,
            (api, calibre_id, title, kind, subject),
            partial(self._book_uploaded, api, calibre_id, kind, subject),
        )

    def _book_uploaded(self, api, calibre_id, kind, subject, base_url, book):
        self._store_links(api, {calibre_id: Link(book.id, book.source_hash)})
        open_url(book_url(base_url, book.id))
        if (book.kind, book.subject) != (kind, subject):
            info_dialog(
                self.gui,
                TITLE,
                "Das Buch war dort schon mit einer anderen Buchart angelegt. Du kannst sie in der "
                "Bibliothek des Lesebegleiters im Menü des Buches ändern.",
                show=True,
            )

    # Showing which books are in the app

    def start_sync(self, *_args):
        api = self.gui.current_db.new_api
        self._run(
            "Bibliothek mit dem Lesebegleiter abgleichen",
            jobs.sync,
            (api,),
            partial(self._synced, api),
        )

    def _synced(self, api, _base_url, result):
        if not self._store_links(api, result.links, result.removed):
            self._show_error(
                "Die calibre-Bibliothek wurde während des Abgleichs gewechselt. "
                "Bitte gleiche noch einmal ab."
            )
            return
        lines = [
            f"Im Lesebegleiter gefunden: {len(result.links)}",
            f"Davon neu erkannt: {len(result.added)}",
            f"Dort nicht mehr vorhanden: {len(result.removed)}",
        ]
        if result.unreadable:
            lines.append(f"EPUB-Datei nicht lesbar: {len(result.unreadable)}")
        info_dialog(self.gui, TITLE, "<br>".join(lines), show=True)
        db = self.gui.current_db
        if library.column_metadata(db) is None and not library.column_declined(db):
            self.offer_column()

    def offer_column(self, *_args):
        db = self.gui.current_db
        if library.column_usable(db):
            info_dialog(self.gui, TITLE, "Die Spalte gibt es schon.", show=True)
            return
        if library.column_metadata(db) is not None:
            self._show_error(
                f"Es gibt schon eine Spalte {library.COLUMN}, aber sie ist keine Ja/Nein-Spalte. "
                "Das Plugin ändert sie nicht."
            )
            return
        if self.gui.must_restart_before_config:
            self._show_error("Bitte starte calibre zuerst neu, um die Spalten zu ändern.")
            return
        wanted = question_dialog(
            self.gui,
            TITLE,
            f"Soll in dieser calibre-Bibliothek die Spalte „{library.COLUMN_HEADING}“ "
            f"({library.COLUMN}) angelegt werden? Sie zeigt mit einem Haken, welche Bücher im "
            "Lesebegleiter sind.",
        )
        library.set_column_declined(db, not wanted)
        if not wanted:
            return
        library.create_column(db)
        self.gui.must_restart_before_config = True
        if question_dialog(
            self.gui,
            TITLE,
            "Die Spalte ist angelegt und erscheint nach einem Neustart von calibre. "
            "Jetzt neu starten?",
        ):
            self.gui.quit(restart=True)

    # Shared helpers

    def _run(self, description, function, args, on_success):
        """Run a job function and call `on_success(base_url, result)` in the GUI thread."""
        if self.job is not None and not self.job.is_finished:
            self.gui.status_bar.show_message("Der Lesebegleiter arbeitet noch …", 3000)
            return
        try:
            base_url = normalize_base_url(prefs["base_url"])
        except LesebegleiterError as error:
            self._show_error(str(error))
            return
        self.job = ThreadedJob(
            "lesebegleiter",
            description,
            function,
            (base_url, *args),
            {},
            Dispatcher(partial(self._job_done, base_url, on_success), parent=self),
            # A stopped job keeps its thread until its request ends; the next must not wait for it.
            max_concurrent_count=3,
        )
        self.gui.job_manager.run_threaded_job(self.job)
        self.gui.status_bar.show_message(f"{description} …", 3000)

    def _job_done(self, base_url, on_success, job):
        self.job = None
        if job.killed:
            return
        if not job.failed:
            on_success(base_url, job.result)
        elif isinstance(job.exception, LesebegleiterError):
            self._show_error(str(job.exception))
        else:
            self.gui.job_exception(job, dialog_title=TITLE)

    def _store_links(self, api, links, removed=()):
        """Store links unless the user switched the calibre library in the meantime."""
        if self.gui.current_db.new_api is not api:
            return False
        library.update_links(api, links, removed)
        self._refresh_column()
        return True

    def _refresh_column(self):
        changed = library.refresh_column(self.gui.current_db)
        if changed:
            self.gui.library_view.model().refresh_ids(changed)
            self.gui.tags_view.recount()

    def _show_error(self, message):
        # The dialog shows HTML, but the message can hold a book title or an answer of the server.
        error_dialog(self.gui, TITLE, escape(message).replace("\n", "<br>"), show=True)
