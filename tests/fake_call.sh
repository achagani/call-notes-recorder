#!/usr/bin/env bash
# One process family holds the microphone and plays a tone for N seconds.
set -u
S="${1:-30}"
W=$(mktemp --suffix=.wav); M=$(mktemp --suffix=.wav)
trap 'rm -f "$W" "$M"' EXIT
ffmpeg -y -hide_banner -loglevel error -f lavfi -i "sine=frequency=440:duration=$S" -ac 2 -ar 48000 "$W"
parecord --file-format=wav "$M" & R=$!
paplay "$W" & P=$!
wait "$P"; kill "$R" 2>/dev/null; wait "$R" 2>/dev/null
