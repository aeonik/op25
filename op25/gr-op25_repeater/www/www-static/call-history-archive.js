/* Restore OP25 replay rows from the server recording archive after refresh. */
(function() {
    "use strict";

    var base = (location.hostname ? "http://" + location.hostname : "http://127.0.0.1") + ":18081";
    var historyCache = {at: 0, calls: null, inflight: null};
    var cacheMs = 2000;
    var matchMs = 15000;

    function loadHistory(force) {
        var now = Date.now();
        if (!force && historyCache.calls && now - historyCache.at < cacheMs)
            return Promise.resolve(historyCache.calls);
        if (historyCache.inflight)
            return historyCache.inflight;
        historyCache.inflight = fetch(base + "/api/history?limit=1000", {cache: "no-store"})
            .then(function(response) {
                if (!response.ok)
                    throw new Error("archive history HTTP " + response.status);
                return response.json();
            })
            .then(function(calls) {
                historyCache.calls = calls;
                historyCache.at = Date.now();
                historyCache.inflight = null;
                return calls;
            })
            .catch(function(error) {
                historyCache.inflight = null;
                console.log("archive history unavailable:", error);
                return historyCache.calls || [];
            });
        return historyCache.inflight;
    }

    function asRecording(call) {
        var startedAt = Number(call.timestamp) || 0;
        return {
            recKey: call.audio,
            url: base + call.audio,
            channel: call.channel == null ? "-" : String(call.channel),
            channelName: "recorded",
            system: call.system || "",
            sysid: "-",
            tgid: Number(call.talkgroup) || 0,
            tag: call.label || ("Talkgroup " + call.talkgroup),
            rid: Number(call.unit) || 0,
            rtag: call.sourceLabel || "",
            freq: Number(call.freq) || 0,
            slot: call.slot == null ? "" : String(call.slot),
            prio: "",
            startedAt: startedAt,
            endedAt: startedAt + (Number(call.dur) || 0) * 1000,
            sampleRate: 8000,
            chunks: 1,
            samples: Math.round((Number(call.dur) || 0) * 8000),
            text: call.reviewedText || ""
        };
    }

    function recordingForRow(calls, row) {
        if (!row)
            return null;
        var recKey = row.dataset.recKey || "";
        var wantTgid = Number(row.dataset.recTgid || 0);
        var wantFreq = Number(row.dataset.recFreq || 0);
        var wantTime = Number(row.dataset.recTime || 0);
        var best = null;
        var bestScore = Infinity;
        for (var i = 0; i < calls.length; i++) {
            var call = calls[i];
            if (recKey && call.audio === recKey)
                return asRecording(call);
            if (wantTgid && Number(call.talkgroup) !== wantTgid)
                continue;
            if (wantFreq && call.freq && Math.abs(wantFreq - Number(call.freq)) > 25000)
                continue;
            var start = Number(call.timestamp) || 0;
            var end = start + (Number(call.dur) || 0) * 1000;
            var score = wantTime
                ? Math.min(Math.abs(wantTime - start), Math.abs(wantTime - end))
                : -start;
            if (wantTime >= start - matchMs && wantTime <= end + matchMs)
                score = 0;
            if (score < bestScore) {
                best = call;
                bestScore = score;
            }
        }
        if (!best || (wantTime && bestScore > matchMs))
            return null;
        return asRecording(best);
    }

    function attach(row, rec) {
        if (typeof window.attach_recording_to_row === "function")
            window.attach_recording_to_row(row, rec);
        else {
            row.dataset.recKey = rec.recKey;
            row.classList.add("call-recording-ready");
        }
        if (rec.text)
            row.dataset.recTranscript = rec.text;
    }

    function matchingRow(rec) {
        var rows = document.querySelectorAll("#callHistoryBody tr");
        for (var i = 0; i < rows.length; i++) {
            var row = rows[i];
            if (row.dataset.recKey === rec.recKey)
                return row;
            if (Number(row.dataset.recTgid || 0) !== rec.tgid)
                continue;
            var rowFreq = Number(row.dataset.recFreq || 0);
            if (rowFreq && rec.freq && Math.abs(rowFreq - rec.freq) > 25000)
                continue;
            var rowTime = Number(row.dataset.recTime || 0);
            if (rowTime && Math.abs(rowTime - rec.startedAt) <= matchMs)
                return row;
        }
        return null;
    }

    window.find_audio_recording_for_row = function(row) {
        return loadHistory(false).then(function(calls) {
            var rec = recordingForRow(calls, row);
            if (rec)
                return rec;
            return loadHistory(true).then(function(freshCalls) {
                return recordingForRow(freshCalls, row);
            });
        });
    };

    window.replay_call_recording_from_row = function(row) {
        window.find_audio_recording_for_row(row).then(function(rec) {
            if (!rec) {
                row.classList.add("call-recording-missing");
                row.title = "No recording found for this call yet";
                return;
            }
            attach(row, rec);
            if (window.activeReplaySource) {
                try { window.activeReplaySource.pause(); } catch (error) {}
                try { window.activeReplaySource.stop(); } catch (error) {}
            }
            var audio = new Audio(rec.url);
            audio.preload = "auto";
            window.activeReplaySource = audio;
            row.classList.add("call-recording-playing");
            var done = function() {
                if (window.activeReplaySource === audio)
                    window.activeReplaySource = null;
                row.classList.remove("call-recording-playing");
            };
            audio.addEventListener("ended", done);
            audio.addEventListener("error", function() {
                done();
                row.classList.add("call-recording-missing");
                row.title = "Could not replay this recording";
            });
            row.title = rec.text || "Click to replay recorded audio";
            audio.play().catch(function(error) {
                done();
                console.log("Call audio replay failed:", error);
            });
        });
    };

    window.restore_recorded_call_rows = function() {
        var source = document.getElementById("callHistorySource");
        if (source && source.value !== "voice")
            return;
        loadHistory(false).then(function(calls) {
            var title = document.getElementById("callHistoryTableTitle");
            if (title)
                title.innerText = "Call History - Voice Grants";
            calls.forEach(function(call) {
                var rec = asRecording(call);
                var row = matchingRow(rec);
                if (row) {
                    attach(row, rec);
                    return;
                }
                if (typeof window.add_recorded_call_row === "function")
                    window.add_recorded_call_row(rec, false);
            });
            var body = document.getElementById("callHistoryBody");
            var maxRows = Number(window.MAX_HISTORY_ROWS) || 1000;
            while (body && body.rows.length > maxRows)
                body.deleteRow(body.rows.length - 1);
            if (typeof window.applySmartColorsToCallHistory === "function")
                window.applySmartColorsToCallHistory();
        });
    };
})();
