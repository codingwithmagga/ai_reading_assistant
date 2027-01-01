"""Asks whether a book is a novel or non-fiction before it is uploaded."""

from qt.core import QComboBox, QDialog, QDialogButtonBox, QLabel, QRadioButton, Qt, QVBoxLayout

from calibre_plugins.lesebegleiter.api_client import SUBJECTS


class KindDialog(QDialog):
    def __init__(self, parent, title):
        super().__init__(parent)
        self.setWindowTitle("In den Lesebegleiter hochladen")
        layout = QVBoxLayout(self)
        text = QLabel(
            f"„{title}“ ist noch nicht im Lesebegleiter. Ist es ein Roman oder ein Sachbuch?"
        )
        # A book title is not markup.
        text.setTextFormat(Qt.TextFormat.PlainText)
        text.setWordWrap(True)
        layout.addWidget(text)

        self.fiction = QRadioButton("Roman", self)
        self.nonfiction = QRadioButton("Sachbuch", self)
        self.fiction.setChecked(True)
        layout.addWidget(self.fiction)
        layout.addWidget(self.nonfiction)

        self.subject = QComboBox(self)
        self.subject.addItem("Thema auswählen …", None)
        for value, label in SUBJECTS:
            self.subject.addItem(label, value)
        layout.addWidget(self.subject)

        note = QLabel("Das Buch wird nur hochgeladen. Notizen werden dabei nicht erstellt.")
        note.setWordWrap(True)
        layout.addWidget(note)

        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel, self)
        self.upload = self.buttons.addButton(
            "Hochladen und öffnen", QDialogButtonBox.ButtonRole.AcceptRole
        )
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)

        self.nonfiction.toggled.connect(self._update_state)
        self.subject.currentIndexChanged.connect(self._update_state)
        self._update_state()

    def _update_state(self, *_args):
        needs_subject = self.nonfiction.isChecked()
        self.subject.setEnabled(needs_subject)
        self.upload.setEnabled(not needs_subject or self.subject.currentData() is not None)

    def choice(self):
        """The kind and subject as the API expects them; a novel has no subject."""
        if self.nonfiction.isChecked():
            return "nonfiction", self.subject.currentData()
        return "fiction", None
