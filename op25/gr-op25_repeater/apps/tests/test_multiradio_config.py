import json
import pathlib
import unittest

CONFIG_PATH = pathlib.Path(__file__).parents[1] / "op25-bladerf-newui.json"


class MultiRadioConfigTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        cls.devices = {
            device["name"]: device for device in cls.config["devices"]
        }

    def test_roles_are_split_across_radios(self):
        voice = [channel for channel in self.config["channels"]
                 if channel.get("receiver_role") == "voice"]
        control = [channel for channel in self.config["channels"]
                   if channel.get("receiver_role") == "control"]

        self.assertEqual(len(voice), 4)
        self.assertEqual(len(control), 1)
        self.assertTrue(all(channel["device"] == "sdr0" for channel in voice))
        self.assertEqual(control[0]["device"], "sdr1")
        self.assertEqual(control[0]["destination"], "")

    def test_voice_websockets_are_unique(self):
        endpoints = [channel["destination"]
                     for channel in self.config["channels"]
                     if channel.get("receiver_role") == "voice"]

        self.assertEqual(len(endpoints), len(set(endpoints)))
        self.assertEqual(endpoints, [
            "ws://127.0.0.1:19000",
            "ws://127.0.0.1:19001",
            "ws://127.0.0.1:19002",
            "ws://127.0.0.1:19003",
        ])

    def test_both_devices_are_fixed_wideband_receivers(self):
        self.assertFalse(self.devices["sdr0"]["tunable"])
        self.assertFalse(self.devices["sdr1"]["tunable"])
        self.assertEqual(self.devices["sdr0"]["frequency"], 772143750)
        self.assertEqual(self.devices["sdr0"]["rate"], 6144000)
        self.assertEqual(self.devices["sdr1"]["frequency"], 857587500)
        self.assertEqual(self.devices["sdr1"]["rate"], 8000000)

    def test_requested_bands_fit_usable_device_bandwidth(self):
        bands = {
            "sdr0": (769618750, 774668750),
            "sdr1": (854412500, 860762500),
        }
        half_channel = 6250
        for name, (low, high) in bands.items():
            device = self.devices[name]
            lo = device["frequency"] + device.get("offset", 0)
            usable_half_width = (
                device["rate"] * device["usable_bw_pct"] / 2)
            self.assertLessEqual(
                abs(lo - low) + half_channel, usable_half_width)
            self.assertLessEqual(
                abs(high - lo) + half_channel, usable_half_width)

    def test_control_channel_list_is_preserved(self):
        trunk = self.config["trunking"]["chans"][0]
        self.assertEqual(
            trunk["control_channel_list"],
            "860.7625,855.0125,855.6625",
        )


if __name__ == "__main__":
    unittest.main()
