#!/usr/bin/env bash
# Push a finished transcript to the gateway staging area and mark it for summarisation.
set -uo pipefail
d="${1:?session dir}"
name="$(basename "$d")"
remote="/srv/openclaw-storage/SharedData/Meetings"
[ -f "$d/transcript.txt" ] || { echo "no transcript"; exit 1; }
timeout 25 ssh -o BatchMode=yes -o ConnectTimeout=8 contabo \
  "mkdir -p '$remote/$name' && cat > '$remote/$name/transcript.txt'" <"$d/transcript.txt" || exit 1
date '+%F %T' | timeout 25 ssh -o BatchMode=yes -o ConnectTimeout=8 contabo \
  "cat > '$remote/$name/PENDING-NOTES'" || exit 1
timeout 25 ssh -o BatchMode=yes contabo "chown -R 19189:19189 '$remote/$name'" >/dev/null 2>&1
echo "published $name"
