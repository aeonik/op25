import json
import wave
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
from pathlib import Path

SCRIPT = Path(__file__).parents[1] / "op25-export-reviews"
LOADER = SourceFileLoader("op25_export_reviews", str(SCRIPT))
SPEC = spec_from_loader(LOADER.name, LOADER)
MODULE = module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def write_silence(path, frames=8000):
    with wave.open(str(path), "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(8000)
        audio.writeframes(b"\0\0" * frames)


def test_export_reviews_cuts_audio_and_writes_jsonl(tmp_path):
    rec_dir = tmp_path / "recordings"
    output_dir = tmp_path / "dataset"
    day = rec_dir / "2026-09-02"
    day.mkdir(parents=True)
    write_silence(day / "1000_tg32150.wav")
    sidecar = {
        "talkgroup": 32150,
        "talkgroupLabel": "Auburn Hills Fire 1",
        "source": 10634013,
        "transcriptReviews": [
            {
                "startWord": 0,
                "endWord": 2,
                "start": 0.2,
                "end": 0.4,
                "original": "Dis p atch",
                "replacement": "Dispatch",
                "status": "corrected",
                "updatedAt": "2026-09-02T16:00:00+00:00",
            }
        ],
    }
    (day / "1000_tg32150.json").write_text(json.dumps(sidecar), encoding="utf-8")

    result = MODULE.export_reviews(str(rec_dir), str(output_dir), padding=0)

    manifest = [
        json.loads(line)
        for line in (output_dir / "manifest.jsonl").read_text().splitlines()
    ]
    assert result["exported"] == 1
    assert manifest[0]["text"] == "Dispatch"
    assert manifest[0]["callId"] == "2026-09-02/1000_tg32150"
    assert manifest[0]["audio"] == "clips/2026-09-02_1000_tg32150_w0-2.wav"
    with wave.open(str(output_dir / manifest[0]["audio"]), "rb") as clip:
        assert clip.getnframes() == 1600
    assert (output_dir / "prompt.txt").read_text() == (
        "Corrected radio vocabulary: Dispatch\n"
    )


def test_export_ignores_removed_and_zero_timestamp_reviews(tmp_path):
    rec_dir = tmp_path / "recordings"
    output_dir = tmp_path / "dataset"
    day = rec_dir / "2026-09-02"
    day.mkdir(parents=True)
    write_silence(day / "1000_tg32150.wav")
    sidecar = {
        "transcriptReviews": [
            {
                "startWord": 0,
                "endWord": 0,
                "start": 0,
                "end": 0,
                "replacement": "Dispatch",
                "status": "verified",
            },
            {
                "startWord": 1,
                "endWord": 1,
                "start": 0.2,
                "end": 0.4,
                "replacement": "Rescue",
                "status": "removed",
            },
        ]
    }
    (day / "1000_tg32150.json").write_text(json.dumps(sidecar), encoding="utf-8")

    result = MODULE.export_reviews(str(rec_dir), str(output_dir))

    assert result["exported"] == 0
    assert (output_dir / "manifest.jsonl").read_text() == ""
