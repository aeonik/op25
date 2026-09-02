import importlib.machinery
import importlib.util
import json
import pathlib
import tempfile
import unittest

SCRIPT = pathlib.Path(__file__).parents[1] / "op25-call-recorder"
LOADER = importlib.machinery.SourceFileLoader("op25_call_recorder", str(SCRIPT))
SPEC = importlib.util.spec_from_loader(LOADER.name, LOADER)
recorder = importlib.util.module_from_spec(SPEC)
LOADER.exec_module(recorder)


class FakeTracker:
    def __init__(self):
        self.observations = []

    def observe(self, meta):
        self.observations.append(meta)


class RecorderTests(unittest.TestCase):
    def test_parse_ws_instances_returns_every_audio_channel(self):
        messages = [{
            "json_type": "ws_instances",
            "uuid": "request-id",
            "0": "ws://127.0.0.1:19000",
            "1": "ws://127.0.0.1:19001",
            "2": "wss://radio.example.test:19002",
            "4": None,
        }]

        self.assertEqual(
            recorder.parse_ws_instances(messages),
            {
                0: "ws://127.0.0.1:19000",
                1: "ws://127.0.0.1:19001",
                2: "wss://radio.example.test:19002",
            },
        )

    def test_channel_update_isolated_to_requested_channel(self):
        tracker = FakeTracker()
        messages = [{
            "json_type": "channel_update",
            "channels": [0, 1],
            "0": {"tgid": 100, "freq": 769618750},
            "1": {"tgid": 200, "freq": 774668750},
        }]

        count = recorder.track_channel_updates(messages, 1, tracker)

        self.assertEqual(count, 1)
        self.assertEqual(
            tracker.observations,
            [{"tgid": 200, "freq": 774668750}],
        )

    def test_one_status_response_updates_every_channel_tracker(self):
        trackers = {0: FakeTracker(), 1: FakeTracker()}
        messages = [{
            "json_type": "channel_update",
            "channels": ["0", "1"],
            "0": {"tgid": 100, "freq": 769618750},
            "1": {"tgid": 200, "freq": 774668750},
        }]

        count = recorder.track_all_channel_updates(messages, trackers)

        self.assertEqual(count, 2)
        self.assertEqual(trackers[0].observations[0]["tgid"], 100)
        self.assertEqual(trackers[1].observations[0]["tgid"], 200)

    def test_sidecar_keeps_writer_channel_id(self):
        with tempfile.TemporaryDirectory() as outdir:
            writer = recorder.CallWriter(
                outdir, channel=3, min_call_sec=0.0, target_rms=0)
            writer.add_audio((1000).to_bytes(2, "little", signed=True) * 8000)
            writer.started = 1_788_366_400.125
            writer.last_audio = writer.started + 1.0
            writer.close_reason = "idle"

            wav_path = writer.finalize({
                "tgid": 32150,
                "freq": 773168750,
                "srcaddr": 10637236,
                "tag": "Dispatch",
                "system": "MPSCS Oakland Simulcast",
            })

            sidecar_path = pathlib.Path(wav_path).with_suffix(".json")
            sidecar = json.loads(sidecar_path.read_text(encoding="utf-8"))
            self.assertEqual(sidecar["channel"], 3)
            self.assertEqual(sidecar["talkgroup"], 32150)
            self.assertEqual(sidecar["frequency"], 773168750)

    def test_control_frequency_never_wins_over_voice_observation(self):
        tracker = recorder.MetaTracker({860762500})
        tracker.history.extend([
            (100.0, {"tgid": 32150, "freq": 773168750}),
            (101.0, {"tgid": 32150, "freq": 860762500}),
        ])

        self.assertEqual(
            tracker.best_for(99.5, 101.0)["freq"],
            773168750,
        )


if __name__ == "__main__":
    unittest.main()
