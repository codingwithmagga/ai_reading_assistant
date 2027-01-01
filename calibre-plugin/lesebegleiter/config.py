"""Settings of the plugin and the widget that edits them."""

from calibre.utils.config import JSONConfig
from qt.core import QFormLayout, QLabel, QLineEdit, QWidget

from calibre_plugins.lesebegleiter.api_client import (
    DEFAULT_BASE_URL,
    LesebegleiterError,
    normalize_base_url,
)

prefs = JSONConfig("plugins/lesebegleiter")
prefs.defaults["base_url"] = DEFAULT_BASE_URL


class ConfigWidget(QWidget):
    def __init__(self):
        super().__init__()
        layout = QFormLayout(self)
        self.base_url = QLineEdit(prefs["base_url"], self)
        self.base_url.setPlaceholderText(DEFAULT_BASE_URL)
        self.base_url.setMinimumWidth(320)
        layout.addRow("Adresse des Lesebegleiters:", self.base_url)
        hint = QLabel("Die Adresse, unter der du den Lesebegleiter im Browser öffnest.")
        hint.setWordWrap(True)
        layout.addRow(hint)

    def validate(self):
        """calibre keeps the dialog open and shows the message unless this returns True."""
        try:
            normalize_base_url(self.base_url.text())
        except LesebegleiterError as error:
            return str(error), None
        return True

    def save_settings(self):
        prefs["base_url"] = normalize_base_url(self.base_url.text())
