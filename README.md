<img src="docs/assets/call-notes-hero.png" alt="Call Notes: local, bot-free meeting capture and transcription on Omarchy/Linux">

<p align="center"><strong>No meeting bot · Local transcription · Voice separation · Speaker naming</strong></p>

Call Notes turns Zoom, Google Meet, Teams and other audio/video calls into local transcripts and meeting notes. It runs on your workstation, uses the Linux audio graph instead of joining the call, and keeps transcription on the CPU.

## Why Call Notes

- **Private by architecture.** No meeting bot and no cloud speech service.
- **Works beyond one app.** Zoom has a page adapter; Meet, Teams and other apps use audio-stream and window-context detection.
- **Knows who is speaking.** A dedicated microphone channel identifies your speech; remote voices are separated, clustered and available for naming.
- **Built for a real desktop.** An Omarchy bar control, crash recovery, battery rules and a regression suite.

## See it in operation

<img src="docs/assets/call-notes-panel.png" alt="Synthetic Call Notes demo showing a Google Meet recording, live transcript and next actions">

*This is a synthetic documentation demo. It contains no real meeting content.*

## Voice separation and speaker naming

Call Notes treats **who is speaking** as a separate layer from speech-to-text:

| Layer | What it does |
|---|---|
| **Your voice** | Your microphone is captured on its own channel, so your speech is directly attributed to you rather than inferred from a voiceprint. |
| **Remote voices** | The system-audio channel is processed with pyannote segmentation, CampPlus speaker embeddings and clustering to separate different remote speakers. |
| **Zoom speaker names** | Active-speaker observations from the Zoom page help map voice clusters to participant names. |
| **Other apps** | Remote voices appear as `Speaker 1`, `Speaker 2`, and so on. You can name them from the Call Notes widget. |
| **Review** | Correct speaker labels before publishing, or send the transcript without names. |

Example of the resulting structure:

```text
[00:00] You        Let’s keep this demo content generic.
[00:04] Speaker 2  Local transcription is working.
[00:09] You        The notes will stay on this machine.
```

This is **speaker diarization and attribution**, not biometric voice identification. There is no enrolled voiceprint database and no cloud voice-matching service.

## Supported call apps

| App | Detection | Meeting metadata |
|---|---|---|
| Zoom | Zoom page adapter, with audio-graph fallback | Title, participants and active-speaker hints |
| Google Meet | Microphone + playback streams and Meet window title | App and window title |
| Microsoft Teams | Native app or browser window context | App and window title |
| Discord | Native audio streams | App |
| Other native call apps | Microphone + playback streams | Recorded as `other` |

Browsers do not trigger recording for ordinary media playback. A browser must also show a recognized call window title.

## How it works

```text
DETECT               CAPTURE                TRANSCRIBE            LABEL                PUBLISH
calldetect.py  -->   zoom-watch.sh    -->   asr_stream.py   -->   relabel.py     -->   publish_session.sh
Zoom page            ffmpeg                whisper.cpp          diarize.py         SharedData/Meetings
Audio graph          two channels          live + final         speaker names      transcript + marker
Window titles        30-second segments                                          
```

1. One application must hold a microphone stream and a playback stream.
2. System audio and microphone audio are captured separately.
3. Whisper transcribes both channels locally.
4. sherpa-onnx separates remote speakers; the widget supports speaker naming.
5. Sessions with fewer than 40 spoken words stay local and are not published.

## Requirements

- Omarchy/Hyprland with `hyprctl`
- PipeWire with PulseAudio compatibility (`pactl`)
- `ffmpeg`, `parecord`, `paplay`, `jq`, Python 3 and a systemd user session
- `build/bin/whisper-cli` and `ggml-small.en.bin`
- sherpa-onnx models and `.venv-diar` for diarization

Models, build trees, virtual environments and audio are not bundled. This repository tracks the source and verification suite for a configured workstation.

## Operate

```sh
bash zoom-watch.sh start       # arm and start the user service
bash zoom-watch.sh status      # capture, detector and power mode
bash zoom-watch.sh stop        # sticky manual stop
bash zoom-watch.sh force       # manual recording override
bash zoom-watch.sh unforce
bash zoom-watch.sh transcribe <session-dir>
```

The user service starts at `default.target` and recovers after a crash. The Omarchy widget appears as **Call Notes**; its legacy ID remains `achagani.zoom-notes` for compatibility. The Meetings action opens the local vault Meetings folder directly and does not require the remote SharedData mount.

## Chrome connection management

Zoom page polling uses prompt-free Hyprland window discovery before opening DevTools:

- No Zoom window means **zero CDP WebSocket connections**.
- A live Zoom page uses one persistent socket, reused across polls.
- The browser identity is the GUID in `webSocketDebuggerUrl`, not the random port.
- A confirmed disconnect gets capped exponential backoff from 1 to 60 seconds.
- A ten-second page-disappearance grace period tolerates Zoom redirects.
- Connect, disconnect, retry and browser-identity changes are recorded in the gitignored `connections.log`.

Closing a Zoom tab closes only that page's logical session. It does not create a reconnect loop.

## Privacy

- Audio and transcription stay on the workstation.
- The GPU is not used for transcription.
- Meeting audio, transcripts, runtime state and logs are excluded from Git.
- The included screenshots are synthetic and contain no real meeting content.
- `publish_session.sh` uses the operator's configured SSH staging path. Tests use a no-network publisher stub.

## Battery and performance

| Power state | Behavior |
|---|---|
| AC or battery at 20% or more | Capture and live transcription |
| Battery 10–19% | Capture only; transcription waits for AC |
| Battery below 10% | No automatic capture; manual force remains available |

Measured on the development workstation:

| Measure | Result |
|---|---:|
| Detector average | 75 ms |
| Whisper peak RSS | About 770 MiB |
| Transcription CPU with 30 s vs 5 s segments | About 6× lower |
| Speaker labelling, 600 s audio | 15.4 s wall time |

See `config.json` for polling, debounce, stop delay, thread count, battery thresholds and the publish gate.

## Verify

```sh
python3 -m unittest tests/test_calldetect.py tests/test_asr_stream.py tests/test_meeting_meta.py
bash tests/run_tests.sh
```

- **36 focused unit tests** cover stream parsing, app classification, browser precedence, title selection, stale state and metadata preservation.
- **16 integration checks** cover a real fake audio call, generic start/stop, publication gating, backoff, crash recovery, old-file preservation and battery fixtures.

**Do not run the full suite during a real call.** It creates its own audio call and restarts the service.

## Current limits

- English transcription with `ggml-small.en`.
- Real Zoom acceptance, logout/reboot persistence and actual battery discharge still need operator verification.
- Speech accuracy and multi-speaker naming with 30-second segments need real-call review.
- Google Meet participant names require a future page adapter; the current adapter is Zoom-only.

## Source layout

```text
calldetect.py          generic call detection
zoom-watch.sh          capture and power orchestration
asr_stream.py          local live/final transcription
relabel.py             speaker relabeling
diarize.py             sherpa-onnx diarization
zoomui.py              Zoom page poller
omarchy-plugin/        Call Notes bar widget
systemd/               user service unit
tests/                 unit and integration verification
docs/assets/           synthetic documentation images
```

## License

MIT. See `LICENSE`.
