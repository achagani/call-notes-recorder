#!/usr/bin/env bash
# Recorder regression suite. Leaves the production service active and armed.
set -uo pipefail
BASE="$HOME/openclaw-asr"
cd "$BASE" || exit 1
FAILURES=0
pass(){ printf 'PASS %s\n' "$1"; }
fail(){ printf 'FAIL %s\n' "$1"; FAILURES=$((FAILURES+1)); }
check(){ if [ "$2" = 0 ]; then pass "$1"; else fail "$1"; fi; }
mkdir -p tests/tmp
rm -f force-record
if [ -f current ]; then echo 'ABORT: a capture is active; rerun after the call'; exit 2; fi
OLD_FILES=$(find /run/media/achagani/SharedData/Meetings -name transcript.txt -type f 2>/dev/null | sort | tail -3 | while read -r f; do stat -c '%n %Y %s' "$f"; sha256sum "$f"; done)

[ -n "$(python3 cfg.py me)" ] && [ "$(python3 cfg.py threads)" = 8 ]; check '1 config' $?
python3 -m unittest tests/test_calldetect.py tests/test_asr_stream.py tests/test_meeting_meta.py tests/test_zoomui.py tests/test_widget_state.py >/dev/null 2>&1; check '2 detector unit tests' $?
IDLE=$(python3 calldetect.py --json 2>/dev/null)
[ -z "$(python3 calldetect.py 2>/dev/null)" ] && [ "$(jq -r .call <<<"$IDLE")" = false ]; check '3 detector idle' $?

bash zoom-watch.sh start >/dev/null 2>&1
systemctl --user restart openclaw-asr
sleep 2
MARK=$(wc -l < watch.log)
bash tests/fake_call.sh 12
START_OK=1
for _ in $(seq 20); do
  tail -n +$((MARK+1)) watch.log | grep -q 'capture start .*app=other.*detected by graph' && { START_OK=0; break; }
  sleep 1
done
check '4 generic fake-call start' "$START_OK"
STOP_OK=1
for _ in $(seq 25); do
  tail -n +$((MARK+1)) watch.log | grep -q 'capture stop .*app released mic and playback' && { STOP_OK=0; break; }
  sleep 2
done
check '5 generic fake-call stop' "$STOP_OK"
# Do not kill the service while its child transcription is still finalizing.
for _ in $(seq 30); do
  pgrep -f '[a]sr_stream.py' >/dev/null 2>&1 || break
  sleep 1
done

if ! grep -rniE 'vulkan|cuda|gpu' ./*.sh ./*.py >/dev/null 2>&1; then pass '6 no GPU transcription'; else fail '6 no GPU transcription'; fi

D="$BASE/tests/tmp/fragment-$$"; rm -rf "$D"; mkdir -p "$D"
printf 'one two three four five six seven eight nine ten\n' >"$D/live.txt"
STUB="$BASE/tests/tmp/publish-$$.log"; rm -f "$STUB"
PUBLISH_BIN="$BASE/tests/publish-stub.sh" PUBLISH_STUB_LOG="$STUB" bash zoom-watch.sh transcribe "$D" >/dev/null 2>&1
[ -f "$D/FRAGMENT" ] && [ ! -f "$STUB" ]; check '7a short session not published' $?
D2="$BASE/tests/tmp/publish-$$"; rm -rf "$D2"; mkdir -p "$D2"
python3 - "$D2/live.txt" <<'PY'
import sys
open(sys.argv[1], 'w').write('meeting word ' * 45)
PY
PUBLISH_BIN="$BASE/tests/publish-stub.sh" PUBLISH_STUB_LOG="$STUB" bash zoom-watch.sh transcribe "$D2" >/dev/null 2>&1
[ -f "$STUB" ] && grep -q "$D2" "$STUB"; check '7b real transcript reaches publisher' $?

B="$BASE/tests/tmp/backoff-$$.json"; rm -f "$B"; NOW=$(date +%s)
for _ in 1 2 3; do BACKOFF_FILE="$B" python3 backoff.py record "$NOW" "$((NOW+2))" capture_failed >/dev/null; done
BACKOFF_FILE="$B" python3 backoff.py allowed >/dev/null 2>&1
[ $? -eq 1 ]; check '8 short-capture backoff' $?

T0=$(date +%s%N); for _ in $(seq 20); do python3 calldetect.py >/dev/null 2>&1; done
MS=$(( ($(date +%s%N)-T0)/20000000 )); echo "  detector_mean_ms=$MS"
[ "$MS" -lt 100 ]; check '9 idle detector under 100 ms' $?

systemctl --user is-active --quiet openclaw-asr; check '10 service active' $?
OLDPID=$(cat watch.pid 2>/dev/null || echo 0); kill -9 "$OLDPID" 2>/dev/null
RECOVER=1
for _ in $(seq 15); do
  sleep 1
  NEWPID=$(cat watch.pid 2>/dev/null || echo 0)
  if [ "$NEWPID" != "$OLDPID" ] && kill -0 "$NEWPID" 2>/dev/null && systemctl --user is-active --quiet openclaw-asr; then RECOVER=0; break; fi
done
check '11 kill -9 recovery' "$RECOVER"

NEW_FILES=$(find /run/media/achagani/SharedData/Meetings -name transcript.txt -type f 2>/dev/null | sort | tail -3 | while read -r f; do stat -c '%n %Y %s' "$f"; sha256sum "$f"; done)
[ "$OLD_FILES" = "$NEW_FILES" ]; check '12 old published files unchanged' $?

printf '0\n' > tests/tmp/ac; printf '80\n' > tests/tmp/bat
AC_ONLINE_FILE="$BASE/tests/tmp/ac" BATTERY_CAPACITY_FILE="$BASE/tests/tmp/bat" bash zoom-watch.sh status | grep 'power mode: battery' >/dev/null; check '13 battery full pipeline mode' $?
printf '15\n' > tests/tmp/bat
AC_ONLINE_FILE="$BASE/tests/tmp/ac" BATTERY_CAPACITY_FILE="$BASE/tests/tmp/bat" bash zoom-watch.sh status | grep 'power mode: defer' >/dev/null; check '14 battery defer transcription mode' $?
printf '5\n' > tests/tmp/bat
AC_ONLINE_FILE="$BASE/tests/tmp/ac" BATTERY_CAPACITY_FILE="$BASE/tests/tmp/bat" bash zoom-watch.sh status | grep 'power mode: low' >/dev/null; check '15 low battery capture lockout' $?

rm -rf "$D" "$D2" "$STUB" "$B" tests/tmp/ac tests/tmp/bat
bash zoom-watch.sh start >/dev/null 2>&1
systemctl --user is-active --quiet openclaw-asr || fail '16 final service active'
[ "$FAILURES" -eq 0 ] && pass '16 final service active'
if [ "$FAILURES" -eq 0 ]; then echo 'ALL PASS'; else echo "$FAILURES FAILURES"; fi
exit "$FAILURES"
