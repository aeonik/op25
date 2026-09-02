# OP25 recording archive

The local archive consists of three tracked programs and one static page:

- `op25-transcribe` sends new calls to the resident Whisper server and stores
  normalized text, token confidence, token boundaries, and token timestamps in
  each recording's JSON sidecar.
- `op25-archive` serves the searchable browser and persists human reviews.
- `archive-ui/index.html` groups Whisper subword tokens into written words.
  Click a word to play only its timestamp range. Ctrl/Command-click the first
  and last words of a range to correct it, mark it correct, or fuse it into one
  replacement.
- `op25-export-reviews` cuts the reviewed audio ranges into labeled WAV clips
  and writes `manifest.jsonl` for evaluation or fine-tuning.

Reviews live in `transcriptReviews` in the original sidecar. Every edit and
removal is also appended to `transcriptReviewHistory`, so replacing a review
does not destroy its audit trail. `/api/reviews` exposes active reviews as JSON.

Run the exporter after collecting reviews:

```sh
op25-export-reviews
```

The default output is `~/.local/share/op25/review-dataset`. `manifest.jsonl`
contains the clip path and approved label. `prompt.txt` contains bounded,
distinct human corrections; `op25-transcribe` reads that file for every call
and appends it to the Whisper decoding prompt. The review export timer refreshes
it within five minutes of an edit. This provides prompt conditioning, not online
weight updates. The labeled dataset remains separate until there are enough
reviewed examples to fine-tune and evaluate a candidate model without degrading
the live recognizer.
