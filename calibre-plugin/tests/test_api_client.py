import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from api_client import (
    SUBJECTS,
    LesebegleiterError,
    book_url,
    encode_multipart,
    list_books,
    normalize_base_url,
    upload_book,
)
from app.schemas import BookSubject

BOOK = {
    "id": "b1",
    "title": "Buch",
    "status": "parsed",
    "source_hash": "h1",
    "kind": "fiction",
    "subject": None,
}


@pytest.fixture
def serve():
    """Start a server that gives one fixed answer and records the requests."""
    servers = []

    def start(status: int, answer: object):
        body = answer if isinstance(answer, bytes) else json.dumps(answer).encode()
        requests = []

        class Handler(BaseHTTPRequestHandler):
            def _answer(self) -> None:
                length = int(self.headers.get("Content-Length", 0))
                requests.append((self.command, self.path, self.rfile.read(length)))
                self.send_response(status)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            do_GET = do_POST = _answer

            def log_message(self, *args: object) -> None:
                pass

        server = HTTPServer(("127.0.0.1", 0), Handler)
        servers.append(server)
        threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
        return f"http://127.0.0.1:{server.server_port}", requests

    yield start
    for server in servers:
        server.shutdown()
        server.server_close()


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("http://127.0.0.1:8080", "http://127.0.0.1:8080"),
        (" http://127.0.0.1:8080/ ", "http://127.0.0.1:8080"),
        ("localhost:8080", "http://localhost:8080"),
        ("https://buch.example/lesen/api/", "https://buch.example/lesen"),
    ],
)
def test_normalizes_the_address(text: str, expected: str) -> None:
    assert normalize_base_url(text) == expected


@pytest.mark.parametrize(
    "text", ["", "ftp://host", "http://", "http://host:port", "http://host/?book=1"]
)
def test_refuses_an_unusable_address(text: str) -> None:
    with pytest.raises(LesebegleiterError, match="keine gültige Adresse"):
        normalize_base_url(text)


def test_book_url_escapes_the_id() -> None:
    assert book_url("http://host", "a b&c") == "http://host/?book=a%20b%26c"


def test_subjects_are_those_of_the_backend() -> None:
    assert [value for value, _label in SUBJECTS] == [subject.value for subject in BookSubject]


def test_lists_books(serve) -> None:
    base_url, requests = serve(200, [BOOK, {**BOOK, "id": "b2", "status": "error"}])

    books = list_books(base_url)

    assert [(book.id, book.readable) for book in books] == [("b1", True), ("b2", False)]
    assert requests == [("GET", "/api/books", b"")]


def test_names_an_app_without_file_hashes_as_too_old(serve) -> None:
    base_url, _ = serve(200, [{key: BOOK[key] for key in BOOK if key != "source_hash"}])

    with pytest.raises(LesebegleiterError, match="zu alt"):
        list_books(base_url)


@pytest.mark.parametrize(
    ("status", "answer"),
    [(200, b"<html>"), (200, [{**BOOK, "title": 3}]), (502, b"bad"), (200, {})],
)
def test_reports_an_unexpected_answer(serve, status: int, answer: object) -> None:
    base_url, _ = serve(status, answer)

    with pytest.raises(LesebegleiterError, match="unerwartete Antwort"):
        list_books(base_url)


def test_reports_an_unreachable_app() -> None:
    # Port 1 is reserved and has no server.
    with pytest.raises(LesebegleiterError, match="nicht erreichbar"):
        list_books("http://127.0.0.1:1")


def test_uploads_kind_subject_and_file(serve) -> None:
    base_url, requests = serve(201, {**BOOK, "kind": "nonfiction", "subject": "finance"})

    book = upload_book(base_url, "Buch.epub", b"PK\r\n\x00", "nonfiction", "finance")

    assert book.id == "b1"
    method, path, body = requests[0]
    assert (method, path) == ("POST", "/api/books")
    assert b'name="kind"\r\n\r\nnonfiction\r\n' in body
    assert b'name="subject"\r\n\r\nfinance\r\n' in body
    assert b'filename="Buch.epub"' in body
    assert b"\r\n\r\nPK\r\n\x00\r\n--" in body


def test_a_novel_is_sent_without_a_subject(serve) -> None:
    base_url, requests = serve(200, BOOK)

    upload_book(base_url, "Buch.epub", b"x", "fiction", None)

    assert b'name="subject"' not in requests[0][2]


@pytest.mark.parametrize(
    ("status", "answer", "message"),
    [
        (413, {"detail": {"code": "upload_too_large", "message": "Größer als 50 MB."}}, "50 MB"),
        (413, b"<html>413</html>", "größer, als der Lesebegleiter erlaubt"),
        (422, {"detail": {"code": "invalid_epub", "message": "DRM-geschützt."}}, "DRM-geschützt"),
        (200, {**BOOK, "status": "error", "error": "Kaputt."}, "Kaputt"),
        (422, {"detail": {"code": "invalid_book_kind", "message": "Thema fehlt."}}, "Thema fehlt"),
        (500, b"Internal Server Error", "HTTP 500"),
    ],
)
def test_explains_a_refused_upload(serve, status: int, answer: object, message: str) -> None:
    base_url, _ = serve(status, answer)

    with pytest.raises(LesebegleiterError, match=message):
        upload_book(base_url, "Buch.epub", b"x", "fiction", None)


def test_file_name_cannot_break_out_of_its_header() -> None:
    _, body = encode_multipart({}, 'a"\r\nX: 1\\ö.epub', b"")

    assert 'filename="a___X: 1_ö.epub"'.encode() in body
