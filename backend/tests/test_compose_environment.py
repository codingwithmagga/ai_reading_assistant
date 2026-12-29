import re

import pytest

from app.config import PROJECT_ROOT, Settings

# Keys whose Compose value deliberately differs from the local default:
# the container keeps its database and its log files on the mounted volume, brings its own
# Claude Code program, and sees the backup folder of the host under a fixed path.
CONTAINER_SPECIFIC_DEFAULTS = {"DATABASE_URL", "LOG_DIR", "CLAUDE_EXECUTABLE", "BACKUP_DIR"}
SECRET_SETTINGS = {"OPENAI_API_KEY", "CLAUDE_CODE_OAUTH_TOKEN"}

_ENTRY = re.compile(r"^      (?P<key>[A-Z_]+): (?P<value>.*)$")
_SAME_NAME_DEFAULT = re.compile(r"^\$\{(?P<name>[A-Z_]+):-(?P<default>.*)\}$")


def _backend_environment() -> dict[str, str]:
    lines = (PROJECT_ROOT / "compose.yaml").read_text(encoding="utf-8").splitlines()
    start = lines.index("  backend:")
    block = lines[start + 1 :]
    environment_start = block.index("    environment:")
    entries: dict[str, str] = {}
    for line in block[environment_start + 1 :]:
        match = _ENTRY.match(line)
        if match is None:
            break
        entries[match["key"]] = match["value"]
    return entries


SETTING_KEYS = sorted(name.upper() for name in Settings.model_fields)


@pytest.mark.parametrize("key", SETTING_KEYS)
def test_compose_passes_every_setting_to_the_backend(key: str) -> None:
    assert key in _backend_environment()


@pytest.mark.parametrize(
    "key", [key for key in SETTING_KEYS if key not in CONTAINER_SPECIFIC_DEFAULTS | SECRET_SETTINGS]
)
def test_compose_default_matches_the_settings_default(key: str) -> None:
    value = _SAME_NAME_DEFAULT.match(_backend_environment()[key])
    assert value is not None and value["name"] == key
    field = key.lower()

    from_compose = getattr(Settings(_env_file=None, **{field: value["default"]}), field)

    assert from_compose == Settings.model_fields[field].get_default()
