#!/bin/sh

set -eu

cd "$(dirname "$0")"

if [ "$#" -ne 1 ]; then
    echo "Usage: $0 <control-channel-mhz>[,<control-channel-mhz>...]" >&2
    echo "Example: $0 860.7625,855.0125,855.6625" >&2
    echo "Optional: BLADERF_SERIAL=... HACKRF_SERIAL=... $0 ..." >&2
    exit 2
fi

cc_list="$1"
bladerf_args="${BLADERF_ARGS:-bladerf${BLADERF_SERIAL:+=$BLADERF_SERIAL}}"
hackrf_args="${HACKRF_ARGS:-hackrf${HACKRF_SERIAL:+=$HACKRF_SERIAL}}"

python - "$cc_list" "$bladerf_args" "$hackrf_args" <<'PY'
import json
import sys

cc_list = sys.argv[1]
bladerf_args = sys.argv[2]
hackrf_args = sys.argv[3]
first_cc = cc_list.split(",", 1)[0]
freq_hz = int(round(float(first_cc) * 1000000))

with open("op25-bladerf-newui.json", "r", encoding="utf-8") as f:
    config = json.load(f)

devices = {device["name"]: device for device in config["devices"]}
devices["sdr0"]["args"] = bladerf_args
devices["sdr1"]["args"] = hackrf_args
for channel in config["channels"]:
    if channel.get("receiver_role") == "control":
        channel["frequency"] = freq_hz
config["trunking"]["chans"][0]["control_channel_list"] = cc_list

with open("op25-bladerf-newui.active.json", "w", encoding="utf-8") as f:
    json.dump(config, f, indent=4)
    f.write("\n")
PY

if [ "${OP25_CONFIG_ONLY:-0}" = "1" ]; then
    exit 0
fi

if [ "${OP25_LOG_TARGET:-file}" = "journal" ]; then
    exec ./multi_rx.py -v 2 -c op25-bladerf-newui.active.json
fi

exec ./multi_rx.py -v 2 -c op25-bladerf-newui.active.json 2> stderr-bladerf-newui.2
