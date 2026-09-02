import json
import threading
from http.client import HTTPConnection
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[1] / "op25-archive"
LOADER = SourceFileLoader("op25_archive", str(SCRIPT))
SPEC = spec_from_loader(LOADER.name, LOADER)
MODULE = module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


WORDS = [
    {"w": "Dis", "s": 0.01, "e": 0.48, "p": 0.60},
    {"w": "p", "s": 0.60, "e": 0.65, "p": 0.99},
    {"w": "atch", "s": 1.05, "e": 1.29, "p": 1.0},
    {"w": ",", "s": 1.33, "e": 1.64, "p": 0.45},
    {"w": "Rescue", "s": 1.64, "e": 1.98, "p": 0.49},
]


def make_call(tmp_path):
    day = tmp_path / "2026-09-02"
    day.mkdir()
    sidecar_path = day / "1000_tg32150.json"
    sidecar = {
        "timestamp": 1000,
        "dateTime": "2026-09-02T11:40:00-04:00",
        "talkgroup": 32150,
        "talkgroupLabel": "Auburn Hills Fire 1",
        "durationSec": 2.0,
        "transcript": "Dispatch, Rescue",
        "transcriptWords": WORDS,
    }
    sidecar_path.write_text(json.dumps(sidecar), encoding="utf-8")
    (day / "1000_tg32150.wav").write_bytes(b"RIFF")
    return sidecar_path


def test_token_spans_join_subtokens_and_punctuation():
    assert MODULE.token_spans("Dispatch, Rescue", WORDS) == [
        (0, 3),
        (3, 4),
        (4, 8),
        (8, 9),
        (10, 16),
    ]


def test_load_areas_reuses_and_merges_scan_group_whitelists(tmp_path):
    (tmp_path / "scan-groups").mkdir()
    (tmp_path / "scan-groups" / "oakland.tsv").write_text(
        "# Northeast Oakland\n32150\tAuburn Hills Fire\n32250\tOrion Fire\n",
        encoding="utf-8",
    )
    (tmp_path / "scan-groups" / "extra.tsv").write_text(
        "32250\tOrion Fire\n32262\tRochester Hills Fire\n", encoding="utf-8"
    )
    base = {
        "trunking": {
            "chans": [
                {
                    "scan_groups": [
                        {"id": 0, "label": "All Talkgroups", "whitelist": ""},
                        {
                            "id": 1,
                            "label": "NE Oakland / Lake Orion",
                            "whitelist": "scan-groups/oakland.tsv",
                        },
                    ]
                }
            ]
        }
    }
    duplicate = json.loads(json.dumps(base))
    duplicate["trunking"]["chans"][0]["scan_groups"][1]["whitelist"] = (
        "scan-groups/extra.tsv"
    )
    (tmp_path / "receiver-a.json").write_text(json.dumps(base), encoding="utf-8")
    (tmp_path / "receiver-b.json").write_text(
        json.dumps(duplicate), encoding="utf-8"
    )

    assert MODULE.load_areas(str(tmp_path)) == [
        {
            "id": "ne-oakland-lake-orion",
            "label": "NE Oakland / Lake Orion",
            "talkgroups": [32150, 32250, 32262],
        }
    ]


def test_recent_recordings_is_compact_and_keeps_replay_metadata(tmp_path):
    sidecar_path = make_call(tmp_path)
    sidecar = json.loads(sidecar_path.read_text(encoding="utf-8"))
    sidecar.update(
        {
            "channel": 2,
            "tdma": 1,
            "srctag": "Engine 2",
            "frequency": 770768750,
        }
    )
    sidecar_path.write_text(json.dumps(sidecar), encoding="utf-8")
    MODULE.invalidate_cache()

    history = MODULE.recent_recordings(str(tmp_path), limit=1)

    assert history == [
        {
            "id": "2026-09-02/1000_tg32150",
            "audio": "/audio/2026-09-02/1000_tg32150.wav",
            "timestamp": 1000,
            "dateTime": "2026-09-02T11:40:00-04:00",
            "talkgroup": 32150,
            "label": "Auburn Hills Fire 1",
            "system": "",
            "unit": 0,
            "sourceLabel": "Engine 2",
            "channel": 2,
            "slot": 1,
            "freq": 770768750,
            "dur": 2.0,
            "enc": 0,
            "emerg": 0,
            "reviewedText": "Dispatch, Rescue",
        }
    ]
    assert "words" not in history[0]


def test_apply_reviews_replaces_a_token_range_without_adding_spaces():
    reviews = [{"startWord": 0, "endWord": 3, "replacement": "Dispatcher"}]

    assert (
        MODULE.apply_reviews("Dispatch, Rescue", WORDS, reviews)
        == "Dispatcher Rescue"
    )


def test_save_review_persists_correction_and_audit_history(tmp_path):
    sidecar_path = make_call(tmp_path)

    call = MODULE.save_review(
        str(tmp_path),
        {
            "callId": "2026-09-02/1000_tg32150",
            "startWord": 0,
            "endWord": 3,
            "replacement": "Dispatcher",
            "status": "corrected",
        },
    )

    stored = json.loads(sidecar_path.read_text(encoding="utf-8"))
    assert call["reviewedText"] == "Dispatcher Rescue"
    assert stored["transcriptReviews"][0]["original"] == "Dispatch,"
    assert stored["transcriptReviews"][0]["start"] == 0.01
    assert stored["transcriptReviews"][0]["end"] == 1.64
    assert stored["transcriptReviewHistory"] == stored["transcriptReviews"]


def test_new_overlapping_review_replaces_active_one_but_keeps_history(tmp_path):
    sidecar_path = make_call(tmp_path)
    base = {
        "callId": "2026-09-02/1000_tg32150",
        "startWord": 0,
        "endWord": 3,
        "replacement": "Dispatcher",
        "status": "corrected",
    }
    MODULE.save_review(str(tmp_path), base)
    MODULE.save_review(str(tmp_path), {**base, "replacement": "Dispatch"})

    stored = json.loads(sidecar_path.read_text(encoding="utf-8"))
    assert len(stored["transcriptReviews"]) == 1
    assert stored["transcriptReviews"][0]["replacement"] == "Dispatch"
    assert len(stored["transcriptReviewHistory"]) == 2


def test_save_review_rejects_out_of_range_token(tmp_path):
    make_call(tmp_path)

    with pytest.raises(MODULE.ReviewError, match="outside"):
        MODULE.save_review(
            str(tmp_path),
            {
                "callId": "2026-09-02/1000_tg32150",
                "startWord": 0,
                "endWord": 99,
                "replacement": "Dispatch",
            },
        )


def test_review_http_endpoint_returns_updated_call(tmp_path):
    make_call(tmp_path)
    MODULE.Handler.rec_dir = str(tmp_path)
    server = MODULE.ThreadingHTTPServer(("127.0.0.1", 0), MODULE.Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        connection = HTTPConnection("127.0.0.1", server.server_port, timeout=2)
        payload = json.dumps(
            {
                "callId": "2026-09-02/1000_tg32150",
                "startWord": 0,
                "endWord": 3,
                "replacement": "Dispatch",
                "status": "verified",
            }
        )
        connection.request(
            "POST",
            "/api/review",
            body=payload,
            headers={"Content-Type": "application/json"},
        )
        response = connection.getresponse()
        result = json.loads(response.read())
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)

    assert response.status == 200
    assert result["reviewedText"] == "Dispatch Rescue"
    assert result["reviews"][0]["status"] == "verified"
