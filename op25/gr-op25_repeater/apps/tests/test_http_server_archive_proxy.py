from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
from pathlib import Path


SCRIPT = Path(__file__).parents[1] / "http_server.py"
LOADER = SourceFileLoader("op25_http_server", str(SCRIPT))
SPEC = spec_from_loader(LOADER.name, LOADER)
MODULE = module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class FakeResponse:
    def __init__(self, body, status=200, reason="OK", headers=None):
        self.body = body
        self.status = status
        self.reason = reason
        self.headers = headers or {}
        self.closed = False

    def read(self):
        return self.body

    def close(self):
        self.closed = True


def run_application(path, query="", range_header=None):
    captured = {}
    environ = {
        "REQUEST_METHOD": "GET",
        "PATH_INFO": path,
        "QUERY_STRING": query,
    }
    if range_header:
        environ["HTTP_RANGE"] = range_header

    def start_response(status, headers):
        captured["status"] = status
        captured["headers"] = dict(headers)

    captured["body"] = b"".join(MODULE.application(environ, start_response))
    return captured


def test_archive_history_is_proxied_with_its_query(monkeypatch):
    upstream = FakeResponse(
        b"[]",
        headers={"Content-Type": "application/json", "Content-Length": "2"},
    )
    requests = []

    def urlopen(request, timeout):
        requests.append((request, timeout))
        return upstream

    monkeypatch.setattr(MODULE, "urlopen", urlopen)

    result = run_application("/archive/api/history", "limit=25")

    assert result == {
        "status": "200 OK",
        "headers": {"Content-Type": "application/json", "Content-Length": "2"},
        "body": b"[]",
    }
    assert requests[0][0].full_url == (
        "http://127.0.0.1:18081/api/history?limit=25"
    )
    assert requests[0][1] == 5
    assert upstream.closed


def test_archive_audio_range_and_partial_headers_are_preserved(monkeypatch):
    upstream = FakeResponse(
        b"RIFF",
        status=206,
        reason="Partial Content",
        headers={
            "Content-Type": "audio/wav",
            "Content-Length": "4",
            "Content-Range": "bytes 0-3/100",
            "Accept-Ranges": "bytes",
        },
    )
    requests = []
    monkeypatch.setattr(
        MODULE,
        "urlopen",
        lambda request, timeout: requests.append(request) or upstream,
    )

    result = run_application(
        "/archive/audio/2026-09-02/example.wav", range_header="bytes=0-3"
    )

    assert result["status"] == "206 Partial Content"
    assert result["headers"]["Content-Range"] == "bytes 0-3/100"
    assert result["headers"]["Accept-Ranges"] == "bytes"
    assert result["body"] == b"RIFF"
    assert requests[0].get_header("Range") == "bytes=0-3"
    assert upstream.closed
