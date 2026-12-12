#!/usr/bin/env bash
# zoom-watch.sh - capture Zoom audio as 2 channels (L=system/others, R=mic/you),
# transcribe both separately, label the transcript.
#   start | stop | status | run | force | unforce | transcribe <dir>
set -uo pipefail
BASE="$HOME/openclaw-asr"
CFGV(){ python3 "$BASE/cfg.py" "$@"; }
SESS="${MEETING_SESS_DIR:-$HOME/Documents/Obsidian Vault/3000 - Work Notes/Meetings}"
WHISPER="$BASE/build/bin/whisper-cli"
MODEL="$BASE/ggml-small.en.bin"
LOG="$BASE/watch.log"
PIDF="$BASE/watch.pid"
ALIVE="$BASE/watch.alive"
CURRENT="$BASE/current"
AUDIO="$HOME/.cache/zoom-notes-audio"
CTX_FILE="${CALL_CONTEXT_FILE:-/tmp/.call.json}"
PUBLISH="${PUBLISH_BIN:-$BASE/publish_session.sh}"
AC_FILE="${AC_ONLINE_FILE:-/sys/class/power_supply/AC0/online}"
BAT_FILE="${BATTERY_CAPACITY_FILE:-/sys/class/power_supply/BAT0/capacity}"
export ME_NAME; ME_NAME="$(CFGV me Aslam)"
export THREADS; THREADS="$(CFGV threads 8)"
export SEG_SECONDS; SEG_SECONDS="$(CFGV segment_seconds 30)"
SEG="$SEG_SECONDS"
POLL="$(CFGV poll_seconds 1)"
GRAPH_STOP="$(CFGV graph_stop_seconds 30)"
MIN_PUBLISH_WORDS="$(CFGV min_publish_words 40)"
MIN_FREE_MB="$(CFGV min_free_mb 2048)"
BAT_MIN="$(CFGV battery_min_percent 10)"
BAT_TRANSCRIBE="$(CFGV battery_transcribe_percent 20)"
MIN_WORDS=3

log(){ printf '%s %s\n' "$(date '+%F %T')" "$*" >>"$LOG"; }

publish(){
  local d="$1" name remote="/srv/openclaw-storage/SharedData/Meetings"
  name="$(basename "$d")"
  if [ -f "$d/transcript.txt" ]; then
    timeout 20 ssh -o BatchMode=yes -o ConnectTimeout=6 contabo \
      "mkdir -p '$remote/$name' && cat > '$remote/$name/transcript.txt'" <"$d/transcript.txt" 2>/dev/null \
      && date '+%F %T' | timeout 20 ssh -o BatchMode=yes -o ConnectTimeout=6 contabo \
      "cat > '$remote/$name/PENDING-NOTES'" 2>/dev/null \
      && timeout 20 ssh -o BatchMode=yes contabo "chown -R 19189:19189 '$remote/$name'" 2>/dev/null \
      && log "published $name to staging"
  fi
}

# transcribe one channel of one segment; echo the text or nothing
chan_text(){
  local dir="$1" seg="$2" ch="$3" tmp base words
  base="$dir/.ch"
  ffmpeg -hide_banner -loglevel error -y -i "$dir/$seg" -af "pan=mono|c0=c$ch" -ar 16000 "$base.wav" 2>/dev/null || return 0
  "$WHISPER" -m "$MODEL" -f "$base.wav" -l en -t "$THREADS" -otxt -of "$base" -np >>"$dir/whisper.log" 2>&1
  [ -f "$base.txt" ] || return 0
  words=$(sed -E 's/\[[^]]*\]//g' "$base.txt" | wc -w)
  if [ "${words:-0}" -lt "$MIN_WORDS" ]; then
    rm -f "$base.txt" "$base.wav"
    return 0
  fi
  sed '/^[[:space:]]*$/d' "$base.txt"
  rm -f "$base.txt" "$base.wav"
}

# transcribe segment index i of dir (both channels), append labelled blocks
do_segment(){
  local dir="$1" i="$2" seg off who text any=0
  seg=$(printf 'seg-%03d.wav' "$i")
  [ -f "$dir/$seg" ] || return 0
  [ -f "$dir/.done-$i" ] && return 0
  off=$((i*SEG))
  : >"$dir/.transcribing"
  text=$(chan_text "$dir" "$seg" 0)
  if [ -n "$text" ]; then
    printf '\n## [%02d:%02d] %s\n%s\n' $((off/60)) $((off%60)) "Others" "$text" >>"$dir/live.txt"
    any=1
  fi
  text=$(chan_text "$dir" "$seg" 1)
  if [ -n "$text" ]; then
    printf '\n## [%02d:%02d] %s\n%s\n' $((off/60)) $((off%60)) "$ME_NAME" "$text" >>"$dir/live.txt"
    any=1
  fi
  rm -f "$dir/.transcribing"
  : >"$dir/.done-$i"
  rm -f "$dir/$seg"
  if [ "$any" = "1" ]; then
    wc -w <"$dir/live.txt" >"$dir/.live_words"
    log "live segment $i transcribed (+$(tail -3 "$dir/live.txt" | wc -w) words)"
  else
    log "segment $i had no speech - discarded"
  fi
}

live_tail(){
  local d="$1" last i
  while [ -f "$CURRENT" ] && [ "$(cat "$CURRENT" 2>/dev/null)" = "$d" ]; do
    last=$(ls "$d"/seg-*.wav 2>/dev/null | tail -1)
    last=$(basename "${last:-seg-000.wav}" | sed 's/[^0-9]//g'); last=$((10#${last:-0}))
    i=0
    while [ "$i" -lt "$last" ]; do
      do_segment "$d" "$i"
      i=$((i+1))
    done
    sleep 0.5
  done
}

transcribe(){
  local d="$1" aud w list
  [ -d "$d" ] || return 0
  aud="$AUDIO/$(basename "$d")"
  python3 "$BASE/asr_stream.py" "$d" "$aud" --final >>"$LOG" 2>&1
  list="$aud/list.txt"
  : >"$list" 2>/dev/null
  for w in "$aud"/keep-*.wav; do
    [ -f "$w" ] && printf "file '%s'\n" "$w" >>"$list"
  done
  if [ -s "$list" ] && ffmpeg -y -hide_banner -loglevel error -f concat -safe 0 -i "$list" -ar 16000 -ac 1 "$aud/sys.wav" 2>/dev/null; then
    python3 "$BASE/relabel.py" "$d" "$aud/sys.wav" "$SEG" >>"$LOG" 2>&1 || true
  fi
  if [ ! -s "$d/live.txt" ]; then
    log "no speech captured in $d - session discarded"
    rm -rf "$d" "$AUDIO/$(basename "$d")"
    return 0
  fi
  words=$(wc -w <"$d/live.txt" 2>/dev/null || echo 0)
  if [ "${words:-0}" -lt "$MIN_PUBLISH_WORDS" ]; then
    : >"$d/FRAGMENT"
    log "fragment (${words} words) - transcript kept, not published"
    rm -f "$d"/.done-*
    rm -rf "$aud"
    return 0
  fi
  if [ -f "$d/participants.txt" ]; then
    { echo; echo "## Participants"; sed 's/^/  /' "$d/participants.txt"; } >>"$d/transcript.txt"
    python3 - "$d" <<'PY2'
import json, os, sys
d = sys.argv[1]
names = [l.lstrip("- ").strip() for l in open(os.path.join(d, "participants.txt"), errors="replace")
         if l.strip() and not l.strip().endswith("in call")]
mp = os.path.join(d, "meeting.json")
try:
    meta = json.load(open(mp))
except Exception:
    meta = {}
meta["participants"] = [n for n in names if n]
json.dump(meta, open(mp, "w"), indent=2)
PY2
  fi
  if [ ! -s "$d/transcript.txt" ]; then
    { echo "# Transcript: $(basename "$d")"; cat "$d/live.txt" 2>/dev/null; } >"$d/transcript.txt"
  fi
  rm -f "$d"/.done-*
  rm -rf "$aud"
  log "transcript ready $d/transcript.txt"
  echo "$(basename "$d") $(date '+%F %T') $d/transcript.txt" >>"$BASE/events.log"
  if [ -f "$d/speakers.json" ] && python3 "$BASE/names_pending.py" "$d"; then
    : >"$d/AWAITING-NAMES"
    log "awaiting speaker names before summarisation: $d"
  else
    bash "$PUBLISH" "$d" >>"$LOG" 2>&1
  fi
}

stop_capture(){
  if [ -n "${FFPID:-}" ] && kill -0 "$FFPID" 2>/dev/null; then
    kill -INT "$FFPID" 2>/dev/null
    for _ in 1 2 3 4 5 6; do kill -0 "$FFPID" 2>/dev/null || break; sleep 1; done
    kill -TERM "$FFPID" 2>/dev/null
  fi
  FFPID=""
}

power_mode(){
  local cap
  if [ "$(cat "$AC_FILE" 2>/dev/null || echo 1)" = "1" ]; then echo ac; return; fi
  cap=$(cat "$BAT_FILE" 2>/dev/null || echo 100)
  if [ "$cap" -lt "$BAT_MIN" ]; then echo low
  elif [ "$cap" -lt "$BAT_TRANSCRIBE" ]; then echo defer
  else echo battery; fi
}

queue_transcription(){
  local d="$1"
  [ -d "$d" ] || return 0
  printf '%s\n' "$d" >>"$BASE/pending_transcribe.txt"
  log "transcription deferred to AC: $d"
}

finish_capture(){
  # Stop the active capture and hand its directory to the transcription path.
  local reason="$1" now
  now=$(date +%s)
  stop_capture
  rm -f "$CURRENT"
  log "capture stop $dir ($reason)"
  if [ -n "${STARTED:-0}" ]; then
    python3 "$BASE/backoff.py" record "${STARTED:-0}" "$now" "$reason" >>"$LOG" 2>&1 || true
  fi
  if [ "$MODE" = "defer" ]; then queue_transcription "$dir"; else transcribe "$dir" & fi
  case "$reason" in
    *"no speech"*) cooldown=$((now+600)) ;;
    *"no playback"*) cooldown=$((now+120)) ;;
    *) cooldown=$((now+30)) ;;
  esac
  dir=""; mon=""; ui_gone=0; quiet=0; nostream_since=0; gone_since=0
}

watch(){
  local last_seen=0 mon="" mic="" cur="" dir="" why="" line="" last_speech=0
  local cooldown=0 nostream_since=0 ui_gone=0 quiet=0 gone_since=0
  local MODE=ac STARTED=0 CALLBIN="" CURAPP="" CTX="{}" APP="" CBIN="" ADAPTER="null"
  local now last_probe=0 mdb sdb block free_mb title tmp mic_state play_state queued
  trap 'log "watcher exit (signal, dir=${dir:-none})"; stop_capture; rm -f "$CURRENT"; if [ -n "$dir" ]; then python3 "$BASE/backoff.py" record "${STARTED:-0}" "$(date +%s)" signal >>"$LOG" 2>&1 || true; if [ "$MODE" = defer ]; then queue_transcription "$dir"; else transcribe "$dir"; fi; fi; [ "$(cat "$ALIVE" 2>/dev/null)" = "$$" ] && rm -f "$ALIVE"; exit 0' INT TERM
  echo "$$" >"$ALIVE"
  local sig; sig=$(stat -c %Y "$BASE/zoom-watch.sh" 2>/dev/null || echo 0)
  log "watcher start pid $$ seg=${SEG}s poll=${POLL}s"
  while [ "$(cat "$ALIVE" 2>/dev/null)" = "$$" ]; do
    now=$(date +%s)
    MODE=$(power_mode)
    if [ "$MODE" = "low" ] && [ -n "$dir" ]; then
      finish_capture "battery low"
    fi
    if [ "$MODE" = "ac" ] && [ -z "$dir" ] && [ -s "$BASE/pending_transcribe.txt" ] && ! pgrep -f '[a]sr_stream.py' >/dev/null 2>&1; then
      queued=$(head -1 "$BASE/pending_transcribe.txt")
      tail -n +2 "$BASE/pending_transcribe.txt" >"$BASE/pending_transcribe.txt.tmp" && mv "$BASE/pending_transcribe.txt.tmp" "$BASE/pending_transcribe.txt"
      [ -n "$queued" ] && transcribe "$queued" &
    fi
    if [ "$(stat -c %Y "$BASE/zoom-watch.sh" 2>/dev/null || echo 0)" != "$sig" ]; then
      log "script changed on disk - reloading watcher"
      stop_capture; rm -f "$CURRENT"
      [ -n "$dir" ] && transcribe "$dir"
      exec bash "$BASE/zoom-watch.sh" run
    fi
    line=$(python3 "$BASE/zoommon.py" 2>/dev/null)
    cur="${line%%$'\t'*}"
    why="${line##*$'\t'}"
    CTX=$(jq -c . "$CTX_FILE" 2>/dev/null || echo '{}')
    APP=$(jq -r '.app // ""' <<<"$CTX")
    CBIN=$(jq -r '.binary // ""' <<<"$CTX")
    ADAPTER=$(jq -r '.adapter_in_call // "null"' <<<"$CTX")
    mic=$(pactl get-default-source 2>/dev/null || true)
    if [ -n "$dir" ]; then
      if [ "$CURAPP" = "zoom" ] && [ "$ADAPTER" = "false" ]; then
        ui_gone=$((ui_gone+1))
        if [ "$ui_gone" -ge 4 ]; then
          finish_capture "Zoom page reports the call ended"
          continue
        fi
      else
        ui_gone=0
      fi
      if [ "$CURAPP" != "manual" ] && [ -n "$CALLBIN" ]; then
        mic_state=$(jq -r --arg b "$CALLBIN" '.streams[$b].mic // false' <<<"$CTX")
        play_state=$(jq -r --arg b "$CALLBIN" '.streams[$b].play // false' <<<"$CTX")
        if [ "$mic_state" = "false" ] && [ "$play_state" = "false" ]; then
          [ "$gone_since" -eq 0 ] && gone_since=$now
          if [ $((now-gone_since)) -ge "$GRAPH_STOP" ]; then
            finish_capture "app released mic and playback"
            continue
          fi
        else
          gone_since=0
        fi
      fi
      # Existing silence and playback rules remain as generic fallbacks.
      if [ $((now-${last_probe:-0})) -ge 3 ]; then
        last_probe=$now
        mdb=$(ffmpeg -hide_banner -nostats -f pulse -i "$mic" -t 1 -af volumedetect -f null - 2>&1 | sed -n 's/.*mean_volume: \([-0-9.]*\) dB.*/\1/p' | head -1)
        sdb=$(ffmpeg -hide_banner -nostats -f pulse -i "$mon" -t 1 -af volumedetect -f null - 2>&1 | sed -n 's/.*mean_volume: \([-0-9.]*\) dB.*/\1/p' | head -1)
        log "probe mic=${mdb:-?} sys=${sdb:-?} app=${CURAPP:-unknown} det=${cur:-none} streams=$(pactl list short sink-inputs 2>/dev/null | wc -l)"
        if awk -v a="${mdb:--99}" -v b="${sdb:--99}" 'BEGIN{exit !(a < -38 && b < -55)}'; then
          quiet=$((quiet+1))
        else
          quiet=0
        fi
        if [ "$quiet" -ge 20 ]; then
          finish_capture "60s of silence on both channels - call ended"
          continue
        fi
      fi
      if [ "$(pactl list short sink-inputs 2>/dev/null | wc -l)" -eq 0 ]; then
        [ "$nostream_since" -eq 0 ] && nostream_since=$now
        if [ $((now-nostream_since)) -ge 90 ]; then
          finish_capture "no playback stream for 90s - call ended"
          continue
        fi
      else
        nostream_since=0
      fi
      if [ -f "$dir/.last_speech" ]; then
        last_speech=$(cat "$dir/.last_speech" 2>/dev/null || echo 0)
        if [ $((now-last_speech)) -ge 150 ]; then
          finish_capture "no speech for 2.5 min"
          continue
        fi
      fi
    fi
    block=$(jq -r '.block_until // 0' "${BACKOFF_FILE:-/tmp/.call_backoff.json}" 2>/dev/null || echo 0)
    if [ -n "$cur" ] && [ "$now" -ge "$cooldown" ] && [ "$now" -ge "${block:-0}" ]; then
      last_seen=$now
      if [ -z "$dir" ] || [ "$cur" != "$mon" ] || [ "$mic" != "${MICUSED:-}" ] || ! kill -0 "${FFPID:-0}" 2>/dev/null; then
        if [ -n "$dir" ]; then
          if kill -0 "${FFPID:-0}" 2>/dev/null; then finish_capture "device_changed"; else finish_capture "capture_failed"; fi
        fi
        free_mb=$(df --output=avail -m "$HOME/.cache" 2>/dev/null | tail -1 | tr -d ' ')
        if [ "${free_mb:-0}" -lt "$MIN_FREE_MB" ]; then
          log "capture skipped (cache disk under $MIN_FREE_MB MB)"
          cooldown=$((now+30)); sleep "$POLL"; continue
        fi
        dir="$SESS/$(date +%Y%m%d-%H%M%S)"; aud="$AUDIO/$(basename "$dir")"
        mkdir -p "$dir" "$aud"
        mon="$cur"; MICUSED="$mic"; STARTED=$now; CALLBIN="$CBIN"; CURAPP="$APP"
        title=$(jq -r '.title // ""' <<<"$CTX")
        local args filter
        args=(-hide_banner -loglevel warning -f pulse -i "$mon")
        filter="[0:a]aformat=channel_layouts=mono,pan=stereo|c0=c0|c1=c0"
        if [ -n "${mic:-}" ]; then
          args+=(-f pulse -i "$mic")
          filter="[0:a]aformat=channel_layouts=mono[s];[1:a]aformat=channel_layouts=mono,volume=9dB[m];[s][m]amerge=inputs=2"
        fi
        args+=(-filter_complex "$filter" -ac 2 -ar 16000 -f segment -segment_time "$SEG" -reset_timestamps 1 "$aud/seg-%03d.wav")
        ffmpeg "${args[@]}" &
        FFPID=$!
        echo "$dir" >"$CURRENT"
        python3 "$BASE/meeting_meta.py" "$dir" "$title" >/dev/null 2>&1
        tmp="$dir/meeting.json.tmp"
        jq --arg app "$CURAPP" --arg binary "$CALLBIN" --arg detector "$why" --arg mode "$MODE" --argjson segment "$SEG" '. + {app:$app,binary:$binary,detector:$detector,power_mode:$mode,segment_seconds:$segment}' "$dir/meeting.json" >"$tmp" 2>/dev/null && mv "$tmp" "$dir/meeting.json"
        log "capture start $dir app=$CURAPP binary=$CALLBIN on $mon + ${mic:-no-mic} (detected by $why, pid $FFPID)"
        if [ "$MODE" != "defer" ]; then
          python3 "$BASE/asr_stream.py" "$dir" "$aud" >>"$LOG" 2>&1 &
        fi
      fi
    else
      if [ -n "$cur" ] && [ "$now" -lt "${block:-0}" ] && [ $((now-${block_log:-0})) -ge 60 ]; then
        block_log=$now
        log "auto-start paused for $((block-now)) s after short captures"
      fi
      if [ -n "$dir" ] && [ $((now-last_seen)) -ge 60 ]; then
        finish_capture "call audio gone"
      fi
    fi
    sleep "$POLL"
  done
}

case "${1:-status}" in
  start)
    mkdir -p "$SESS"
    rm -f "$BASE/watch.disabled"
    if [ -f "$PIDF" ] && kill -0 "$(cat "$PIDF")" 2>/dev/null; then echo "already running pid $(cat "$PIDF")"; exit 0; fi
    : >"$ALIVE"
    if ! pgrep -f '[z]oomui.py' >/dev/null 2>&1; then
      setsid nohup python3 "$BASE/zoomui.py" >>"$LOG" 2>&1 &
      log "zoom page poller started"
    fi
    if [ -f "$HOME/.config/systemd/user/openclaw-asr.service" ]; then
      if systemctl --user start openclaw-asr; then echo "watcher service started"; exit 0; fi
    fi
    setsid nohup bash "$BASE/zoom-watch.sh" run >>"$LOG" 2>&1 &
    echo $! >"$PIDF"; sleep 1; echo "watcher started pid $(cat "$PIDF")" ;;
  stop)
    : >"$BASE/watch.disabled"
    python3 "$BASE/zoomui.py" stop 2>/dev/null
    rm -f "$ALIVE"
    if [ -f "$HOME/.config/systemd/user/openclaw-asr.service" ]; then systemctl --user stop openclaw-asr 2>/dev/null || true; fi
    if [ -f "$PIDF" ]; then kill "$(cat "$PIDF")" 2>/dev/null || true; rm -f "$PIDF"; fi
    echo "watcher stop signalled" ;;
  status)
    if [ -f "$PIDF" ] && kill -0 "$(cat "$PIDF")" 2>/dev/null; then echo "watcher: RUNNING pid $(cat "$PIDF")"; else echo "watcher: NOT running"; fi
    if [ -f "$CURRENT" ]; then
      d=$(cat "$CURRENT"); echo "capturing into: $d"; [ -f "$d/.live_words" ] && echo "live words: $(cat "$d/.live_words")"
    else echo "capturing: no"; fi
    det=$(python3 "$BASE/zoommon.py" 2>/dev/null); echo "detector: ${det:-none (no live call audio)}"
    echo "power mode: $(power_mode)"
    echo "last 4 events:"; tail -4 "$LOG" 2>/dev/null | sed 's/^/  /' ;;
  force) : >"$BASE/force-record"; echo "force record ON" ;;
  unforce) rm -f "$BASE/force-record"; echo "force record OFF" ;;
  run)
    echo $$ >"$PIDF"
    if [ -f "$BASE/watch.disabled" ]; then log "watcher disabled"; exit 0; fi
    watch ;;
  transcribe) transcribe "${2:?dir required}" ;;
  *) echo "usage: $0 start|stop|status|force|unforce|transcribe <dir>" ;;
esac
