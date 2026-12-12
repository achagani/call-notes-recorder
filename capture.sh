#!/usr/bin/env bash
# system-audio capture -> 16k mono 5-min segments
SRC="${PULSE_SRC:-alsa_output.pci-0000_c4_00.6.analog-stereo.monitor}"
OUT="$1"; mkdir -p "$OUT"
exec ffmpeg -hide_banner -loglevel warning -f pulse -i "$SRC" -ac 1 -ar 16000 \
  -f segment -segment_time 300 -reset_timestamps 1 "$OUT/seg-%03d.wav"
