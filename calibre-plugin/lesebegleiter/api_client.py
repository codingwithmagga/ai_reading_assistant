"""Client for the Lesebegleiter API; free of calibre and Qt so it can be unit tested."""

import http.client
import json
from dataclasses import dataclass
from urllib.parse import quote, urlsplit
from uuid import uuid4

DEFAULT_BASE_URL = "http://127.0.0.1:8080"

# The subjects of the backend enum BookSubject with the names the web app shows.
SUBJECTS = (
    ("programming", "Programmierung"),
    ("finance", "Finanzen"),
    ("parenting", "Kindererziehung"),
)

CONNECT_TIMEOUT_SECONDS = 10
LIST_TIMEOUT_SECONDS = 30
# The backend parses the whole EPUB before it answers.
UPLOAD_TIMEOUT_SECONDS = 300


class LesebegleiterError(Exception):
    """A failure whose German message can be shown to the user as it is."""


@dataclass(frozen=True)
class AppBook:
    id: str
    title: str
    status: str
    source_hash: str
    kind: str
    subject: str | None

    @property
    def readable(self) -> bool:
        """Whether the app can open the book; a failed import stays listed as an error."""
        return self.status != "error"


def normalize_base_url(text: str) -> str:
    """Return the address without a trailing slash or raise for an unusable one."""
    url = text.strip()
    if "://" not in url:
        url = f"http://{url}"
    message = f"„{text.strip()}“ ist keine gültige Adresse. Beispiel: {DEFAULT_BASE_URL}"
    try:
        parts = urlsplit(url)
        valid = parts.scheme in ("http", "https") and bool(parts.hostname)
        _ = parts.port
    except ValueError as error:
        raise LesebegleiterError(message) from error
    if not valid or parts.query or parts.fragment or parts.username is not None:
        raise LesebegleiterError(message)
    path = parts.path.rstrip("/").removesuffix("/api")
    return f"{parts.scheme}://{parts.netloc}{path}"


def book_url(base_url: str, app_book_id: str) -> str:
    """The address that opens a book directly in the reader."""
    return f"{base_url}/?book={quote(app_book_id, safe='')}"


def list_books(base_url: str) -> list[AppBook]:
    status, body = _request(base_url, "GET", timeout=LIST_TIMEOUT_SECONDS)
    payload = _json(body)
    if status != 200 or not isinstance(payload, list):
        raise _unexpected_answer(base_url, status)
    return [_parse_book(item, base_url, status) for item in payload]


def upload_book(
    base_url: str, file_name: str, content: bytes, kind: str, subject: str | None
) -> AppBook:
    """Import an EPUB. An identical file returns the book that is already there."""
    # A file whose import failed before is tried again; this changes no readable book.
    fields = {"kind": kind, "retry_failed": "true"}
    if subject is not None:
        fields["subject"] = subject
    content_type, request_body = encode_multipart(fields, file_name, content)
    status, body = _request(
        base_url,
        "POST",
        body=request_body,
        content_type=content_type,
        timeout=UPLOAD_TIMEOUT_SECONDS,
    )
    payload = _json(body)
    if status == 413:
        # The web server in front of the backend answers with a page instead of JSON.
        reason = _detail(payload).get("message") or (
            "Die EPUB-Datei ist größer, als der Lesebegleiter erlaubt."
        )
        raise LesebegleiterError(
            f"{reason} Die Grenze steht in der Einstellung EPUB_MAX_UPLOAD_MB."
        )
    if status == 422 and _detail(payload).get("code") == "invalid_epub":
        raise _invalid_epub(_detail(payload).get("message"))
    if status not in (200, 201):
        raise _unexpected_answer(base_url, status, _detail(payload).get("message"))
    book = _parse_book(payload, base_url, status)
    if not book.readable:
        raise _invalid_epub(payload.get("error"))
    return book


def encode_multipart(fields: dict[str, str], file_name: str, content: bytes) -> tuple[str, bytes]:
    """Encode form fields and the EPUB, which the API expects in the field "file"."""
    boundary = uuid4().hex
    safe_name = "".join(
        "_" if char in '"\\' or not char.isprintable() else char for char in file_name
    )
    lines: list[bytes] = []
    for name, value in fields.items():
        lines += [
            f"--{boundary}".encode(),
            f'Content-Disposition: form-data; name="{name}"'.encode(),
            b"",
            value.encode(),
        ]
    lines += [
        f"--{boundary}".encode(),
        f'Content-Disposition: form-data; name="file"; filename="{safe_name}"'.encode(),
        b"Content-Type: application/epub+zip",
        b"",
        content,
        f"--{boundary}--".encode(),
        b"",
    ]
    return f"multipart/form-data; boundary={boundary}", b"\r\n".join(lines)


def _request(
    base_url: str,
    method: str,
    *,
    timeout: int,
    body: bytes | None = None,
    content_type: str | None = None,
) -> tuple[int, bytes]:
    parts = urlsplit(base_url)
    connection_class = (
        http.client.HTTPSConnection if parts.scheme == "https" else http.client.HTTPConnection
    )
    connection = connection_class(parts.hostname, parts.port, timeout=CONNECT_TIMEOUT_SECONDS)
    headers = {"Accept": "application/json"}
    if content_type is not None:
        headers["Content-Type"] = content_type
    try:
        connection.connect()
        connection.sock.settimeout(timeout)
        try:
            connection.request(method, f"{parts.path}/api/books", body=body, headers=headers)
        except (BrokenPipeError, ConnectionResetError):
            # A server may refuse a large upload before it has read all of it.
            pass
        response = connection.getresponse()
        return response.status, response.read()
    except (OSError, http.client.HTTPException) as error:
        raise LesebegleiterError(
            f"Der Lesebegleiter ist unter {base_url} nicht erreichbar. Läuft er, und stimmt die "
            f"Adresse in den Einstellungen des Plugins? ({error or type(error).__name__})"
        ) from error
    finally:
        connection.close()


def _json(body: bytes) -> object:
    """The decoded body, or None for a body that is not JSON."""
    try:
        return json.loads(body)
    except ValueError:
        return None


def _detail(payload: object) -> dict[str, str]:
    detail = payload.get("detail") if isinstance(payload, dict) else None
    if not isinstance(detail, dict):
        return {}
    return {key: value for key, value in detail.items() if isinstance(value, str)}


def _parse_book(item: object, base_url: str, status: int) -> AppBook:
    if not isinstance(item, dict):
        raise _unexpected_answer(base_url, status)
    if "id" in item and "source_hash" not in item:
        raise LesebegleiterError(
            "Diese Version des Lesebegleiters ist zu alt für das Plugin. "
            "Bitte aktualisiere den Lesebegleiter."
        )
    required = [item.get(key) for key in ("id", "title", "status", "source_hash", "kind")]
    subject = item.get("subject")
    if not all(isinstance(value, str) for value in required) or not (
        subject is None or isinstance(subject, str)
    ):
        raise _unexpected_answer(base_url, status)
    return AppBook(*required, subject)


def _invalid_epub(reason: object) -> LesebegleiterError:
    text = reason if isinstance(reason, str) else "Die Datei ist kein lesbares EPUB."
    return LesebegleiterError(
        f"Der Lesebegleiter konnte das EPUB nicht einlesen: {text}\n\n"
        "Möglich sind nur gültige EPUB-Dateien ohne Kopierschutz (DRM)."
    )


def _unexpected_answer(base_url: str, status: int, reason: str | None = None) -> LesebegleiterError:
    return LesebegleiterError(
        f"Unter {base_url} kam eine unerwartete Antwort (HTTP {status}). "
        + (reason or "Stimmt die Adresse in den Einstellungen des Plugins?")
    )
