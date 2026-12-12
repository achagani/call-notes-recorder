# Call Notes Recorder

Private, local meeting notes for Zoom, Google Meet, Microsoft Teams, Discord and other call applications on Omarchy/Linux. No meeting bot joins the call. Audio capture and transcription run on the workstation.

The Omarchy bar widget is named **Call Notes**. The legacy plugin ID remains `achagani.zoom-notes` for compatibility.

## What it does

- Detects a call when one application holds a microphone stream and a playback stream.
- Uses the existing Zoom page adapter for Zoom start/stop state, meeting title, participants and active-speaker hints.
- Recognizes Meet and Teams browser windows. Unknown native call apps are recorded as `other`.
- Records two channels: system audio for other participants and the microphone for the operator.
- Transcribes locally with `whisper.cpp` and `ggml-small.en` on the CPU.
- Separates remote speakers with sherpa-onnx diarization and supports naming them from the widget.
- Publishes finished transcripts through the existing `SharedData/Meetings` staging contract.
- Does not publish sessions with fewer than 40 spoken words.

## Architecture

```text
calldetect.py       zoom-watch.sh       asr_stream.py       relabel.py       publish_session.sh
Zoom page       --> capture ffmpeg  --> whisper.cpp     --> diarize.py   --> SharedData/Meetings
audio graph         two channels        live + final        speaker names    transcript.txt
window titles       30 s segments                           naming UI       PENDING-NOTES
```

The detector writes `/tmp/.call.json`. The watcher owns capture and power policy. `zoommon.py` is a compatibility shim for the existing widget. The Zoom-only detector is not part of the published source tree.

## Requirements

- Omarchy/Hyprland with `hyprctl`
- PipeWire with PulseAudio compatibility (`pactl`)
- `ffmpeg`, `parecord`, `paplay`, `jq`, Python 3 and a systemd user session
- `build/bin/whisper-cli` and `ggml-small.en.bin` for transcription
- sherpa-onnx models and `.venv-diar` for speaker diarization

Binary models, virtual environments, build trees and audio are deliberately not tracked.

## Current host layout

```text
~/openclaw-asr/                         recorder and tests
~/.config/systemd/user/openclaw-asr.service
~/.config/omarchy/plugins/achagani.zoom-notes/
```

This repository also carries copies of the plugin under `omarchy-plugin/` and the user unit under `systemd/`.

## Operation

```sh
bash zoom-watch.sh start       # arm and start the user service
bash zoom-watch.sh status      # service, capture, detector and power mode
bash zoom-watch.sh stop        # sticky manual stop
bash zoom-watch.sh force       # manual recording override
bash zoom-watch.sh unforce
bash zoom-watch.sh transcribe <session-dir>
```

The service is enabled at `default.target` and restarts after a crash. The widget retains its existing start/stop behavior through `watch.disabled` and `watch.pid`.

## Configuration

`config.json` controls:

- operator name, 1-second polling and 30-second segments;
- graph and Zoom start debounce;
- 30-second stop delay after an app releases microphone and playback;
- eight CPU transcription threads;
- short-capture backoff and the 40-word publish gate;
- ignored binaries, browser names and app title patterns;
- battery and disk thresholds.

### Power policy

| State | Behavior |
|---|---|
| AC or battery at 20% or more | Capture and live transcription |
| Battery 10–19% | Capture only; transcription waits for AC |
| Battery below 10% | No automatic capture; manual force remains available |

The recorder does not use the GPU. Measured on the current host: detector average 75 ms, Whisper peak RSS about 770 MiB, and approximately six times less transcription CPU with 30-second segments than with the previous 5-second segments.

## Privacy and exclusions

The repository contains source, configuration and tests only. It excludes:

- meeting audio, transcripts, session folders and runtime state;
- logs and host-specific measurement output;
- Whisper and diarization models;
- build trees, virtual environments, bytecode and rollback copies.

Transcript publication is performed by `publish_session.sh` through the operator's existing SSH alias and staging directory. Tests use a no-network publisher stub.

## Verification

```sh
python3 -m unittest tests/test_calldetect.py tests/test_asr_stream.py tests/test_meeting_meta.py
bash tests/run_tests.sh
```

The focused suite has 21 tests. The full suite has 16 checks covering a real fake audio call, generic start/stop, publication gating, backoff, service recovery, old-file preservation and fixture battery modes.

**Do not run the full suite during a real call.** It creates its own audio call and restarts the service. It leaves the service active and armed at the end.

Known acceptance gaps: real Zoom acceptance, logout/reboot persistence, actual battery discharge, speech accuracy, and multi-speaker naming with 30-second segments. A real Google Meet call was detected and transcribed after the browser-precedence fix.

## Repository layout

```text
calldetect.py          generic audio-graph and window detector
zoom-watch.sh          capture, power policy and transcription orchestration
asr_stream.py          streaming Whisper transcription
relabel.py             speaker relabeling
diarize.py             sherpa-onnx diarization
zoomui.py              Zoom page poller
zoomcalls.py           DevTools connection helper
zoom_eval.js           Zoom page state reader
omarchy-plugin/        Call Notes bar widget
systemd/               user service unit
tests/                 unit and integration verification
```
