import json
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
from pathlib import Path

SCRIPT = Path(__file__).parents[1] / "op25-transcribe"
LOADER = SourceFileLoader("op25_transcribe", str(SCRIPT))
SPEC = spec_from_loader(LOADER.name, LOADER)
MODULE = module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


def test_inference_fields_enable_token_timestamps():
    fields = MODULE.inference_fields("Oakland County")

    assert fields["response_format"] == "verbose_json"
    assert fields["no_timestamps"] == "false"
    assert fields["token_timestamps"] == "true"
    assert fields["prompt"] == "Oakland County"


def test_effective_prompt_loads_human_feedback_at_inference_time(tmp_path):
    feedback = tmp_path / "prompt.txt"
    feedback.write_text(
        "Corrected radio vocabulary: Corewell Troy\n", encoding="utf-8"
    )

    prompt = MODULE.effective_prompt("Oakland County dispatch.", str(feedback))

    assert prompt == (
        "Oakland County dispatch. Corrected radio vocabulary: Corewell Troy"
    )


def test_effective_prompt_tolerates_a_missing_export(tmp_path):
    assert MODULE.effective_prompt("base", str(tmp_path / "missing")) == "base"


def test_parse_verbose_response_preserves_boundaries_and_timestamps():
    result = MODULE.parse_verbose_response(
        {
            "text": " Dispatch,  Rescue 3.\n",
            "segments": [
                {
                    "words": [
                        {"word": " Dis", "start": 0.01, "end": 0.48, "probability": 0.6},
                        {"word": "p", "start": 0.60, "end": 0.65, "probability": 0.99},
                        {"word": "atch", "start": 1.05, "end": 1.29, "probability": 1.0},
                        {"word": ",", "start": 1.33, "end": 1.64, "probability": 0.45},
                        {"word": " Rescue", "start": 1.64, "end": 1.98, "probability": 0.49},
                    ]
                }
            ],
        }
    )

    assert result["text"] == "Dispatch, Rescue 3."
    assert [word["w"] for word in result["words"]] == [
        "Dis",
        "p",
        "atch",
        ",",
        "Rescue",
    ]
    assert [word["leading"] for word in result["words"]] == [
        True,
        False,
        False,
        False,
        True,
    ]
    assert result["words"][0]["s"] == 0.01
    assert result["words"][3]["e"] == 1.64


def test_old_zero_timestamp_tokens_need_repair():
    old = {
        "transcript": "Dispatch",
        "transcriptWords": [{"w": "Dis", "p": 0.6, "s": 0.0, "e": 0.0}],
    }
    repaired = {
        "transcript": "Dispatch",
        "transcriptWords": [
            {"w": "Dis", "leading": True, "p": 0.6, "s": 0.01, "e": 0.48}
        ],
    }

    assert MODULE.needs_word_metadata(old)
    assert not MODULE.needs_word_metadata(repaired)


def test_transcript_update_preserves_review_written_after_inference(tmp_path):
    day = tmp_path / "2026-09-02"
    day.mkdir()
    sidecar_path = day / "1000_tg32150.json"
    current = {
        "talkgroup": 32150,
        "transcript": "old guess",
        "transcriptReviews": [{"replacement": "Dispatch", "status": "corrected"}],
    }
    sidecar_path.write_text(json.dumps(current), encoding="utf-8")
    stale_inference_copy = {
        "talkgroup": 32150,
        "transcript": "new guess",
        "transcriptStatus": "ok",
        "transcriptWords": [{"w": "new", "s": 0.1, "e": 0.3}],
    }

    MODULE.write_transcript_update(str(sidecar_path), stale_inference_copy)

    stored = json.loads(sidecar_path.read_text(encoding="utf-8"))
    assert stored["transcript"] == "new guess"
    assert stored["transcriptReviews"] == current["transcriptReviews"]
    assert stored["talkgroup"] == 32150
