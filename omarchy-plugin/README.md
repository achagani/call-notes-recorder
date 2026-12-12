# Call Notes — Omarchy bar widget

Bar control for Zoom, Google Meet and other call capture in `~/openclaw-asr`.

- ○ muted  = watcher off
- ○ accent = armed, waiting for a call
- ● rose (blinking) = recording

Click the icon for the panel:

| Action | Effect |
| --- | --- |
| Arm watcher / Re-arm | `zoom-watch.sh start` |
| Stop watcher | `zoom-watch.sh stop` |
| Open last transcript | opens newest `sessions/*/transcript.txt` |
| Open sessions folder | `~/openclaw-asr/sessions` |
| Open meetings folder | SharedData/Meetings (published transcripts) |

State comes from `bin/zoomstate.py`, which writes
`~/.cache/omarchy-zoom-notes/state.json` every 2 s. The widget never polls the
watcher directly, so the bar stays cheap.

Install: `omarchy plugin enable achagani.zoom-notes` then
`omarchy bar put achagani.zoom-notes --after omarchy.weather`.
