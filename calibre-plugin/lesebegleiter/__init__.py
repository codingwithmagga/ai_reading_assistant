"""calibre plugin that opens the selected book in the Lesebegleiter.

calibre's command line tools load this module too, so it must not import GUI code.
"""

from calibre.customize import InterfaceActionBase


class LesebegleiterPlugin(InterfaceActionBase):
    name = "Lesebegleiter"
    description = (
        "Öffnet das ausgewählte Buch im Lesebegleiter, lädt es bei Bedarf hoch und zeigt an, "
        "welche Bücher schon dort sind."
    )
    supported_platforms = ["windows", "osx", "linux"]
    author = "codingwithmagga"
    version = (1, 0, 0)
    minimum_calibre_version = (7, 0, 0)
    actual_plugin = "calibre_plugins.lesebegleiter.ui:LesebegleiterAction"

    def is_customizable(self):
        return True

    def config_widget(self):
        from calibre_plugins.lesebegleiter.config import ConfigWidget

        return ConfigWidget()

    def save_settings(self, config_widget):
        config_widget.save_settings()
