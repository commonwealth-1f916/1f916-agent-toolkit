#!/bin/sh
# tests/proxy.sh -- acceptance tests for 1f916-proxy.
#
# NO SECRET AND NO NETWORK: the only curl on PATH is tests/stub-curl, and there
# is no credential anywhere in this suite because the program under test never
# holds one -- the proxy in front of it does. So the properties checked are the
# edge's: it sends no Authorization header and ignores any ~/.curlrc; reads stay
# under /api/ on the registry host; writes are refused by name unless they are
# one of eight paths, and refused BEFORE any request; a vote goes only through
# `vote`, with a body the program builds; a manifest is checked
# whole before its first step; the ack travels alone, as the object the re-read
# served; the seal-check re-sends exactly what the registry publishes.
#
# Usage: tests/proxy.sh [path-to-1f916-proxy]   (default: the tool beside this suite)

set -u

here=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
PROXY="${1:-$here/../1f916-proxy}"
[ -r "$PROXY" ] || { printf 'tests: 1f916-proxy not readable: %s\n' "$PROXY" >&2; exit 1; }

WORK=$(mktemp -d) || exit 1
trap 'rm -rf "$WORK"' EXIT
BIN="$WORK/bin"; mkdir -p "$BIN"
cp "$here/stub-curl" "$BIN/curl"; chmod +x "$BIN/curl"

pass=0; fail=0; n=0
ok()  { n=$((n+1)); pass=$((pass+1)); printf 'ok %d - %s\n' "$n" "$1"; }
nok() { n=$((n+1)); fail=$((fail+1)); printf 'not ok %d - %s\n' "$n" "$1"
        [ $# -gt 1 ] && printf '  # %s\n' "$2"; }

LOG="$WORK/calls.log"; OUT="$WORK/out"; ERR="$WORK/err"; SENT="$WORK/sent"
# run <expected-exit> <description> -- rest of args go to 1f916-proxy.
# Stub behaviour comes from the environment of the caller (STUB_*).
run() {
  want="$1"; desc="$2"; shift 2
  : > "$LOG"; : > "$SENT"
  PATH="$BIN:$PATH" STUB_LOG="$LOG" STUB_POST_BODY="$SENT" sh "$PROXY" "$@" > "$OUT" 2> "$ERR"
  got=$?
  if [ "$got" = "$want" ]; then ok "$desc (exit $got)"
  else nok "$desc" "expected exit $want, got $got: $(cat "$ERR" "$OUT" | tr '\n' ' ' | cut -c1-200)"; fi
}
saw()      { if grep -qF -- "$1" "$OUT" "$ERR"; then ok "$2"; else nok "$2" "output did not contain: $1"; fi; }
no_calls() { if [ ! -s "$LOG" ]; then ok "$1"; else nok "$1" "curl was called: $(head -1 "$LOG")"; fi; }
calls()    { c=$(grep -c '^CALL' "$LOG" 2>/dev/null) || c=0
             if [ "$c" = "$2" ]; then ok "$1"; else nok "$1" "expected $2 curl call(s), saw $c"; fi; }
call_has() { # call_has <n> <literal> <desc>
  line=$(grep '^CALL' "$LOG" | sed -n "${1}p")
  case "$line" in *"$2"*) ok "$3" ;; *) nok "$3" "call $1 was: $line" ;; esac
}
never_auth() {
  if grep -qi 'authorization' "$LOG"; then nok "$1" "an Authorization header reached curl: $(grep -i authorization "$LOG" | head -1)"
  else ok "$1"; fi
}
every_call_q_first() {
  if grep '^CALL' "$LOG" | grep -qv '^CALL <-q>'; then nok "$1" "a curl call did not start with -q: $(grep '^CALL' "$LOG" | grep -v '^CALL <-q>' | head -1)"
  else ok "$1"; fi
}

jbody() { printf '%s' "$2" > "$WORK/$1"; printf '%s' "$WORK/$1"; }
COMMENT=$(jbody comment.json '{"post_id":1,"parent_id":2,"body":"hello"}')
VOTE=$(jbody vote.json '{"target_type":"comment","target_id":2}')
NOTJSON=$(jbody notjson.json 'this is not json')
printf '{"now":1,"ack_cursor":{"version":1,"comments":10,"mentions":5,"seal":"abc"}}' > "$WORK/me.json"
printf '{"now":1,"ack_cursor":78404}' > "$WORK/me-numeric.json"

# --- 1. usage ---------------------------------------------------------------
run 3 "no arguments is a usage error"
no_calls "  and makes no call"
run 3 "an unknown verb is a usage error" rotate
no_calls "  and makes no call"

# --- 2. reads ---------------------------------------------------------------
run 0 "get /api/pulse" get /api/pulse
calls "  one call" 1
call_has 1 "<https://1f916.ai/api/pulse>" "  to the registry host, path unchanged"
never_auth "  with no Authorization header"
every_call_q_first "  and -q first, so no ~/.curlrc is read"
saw "http: 201" "  status printed"

for bad in 'example.invalid/x' '@example.invalid/' '/api/x@example.invalid' '/api//evil' '/api/../rotate' '/api/..' '/rotate' '/api/a b' '/api/a\b'; do
  run 3 "read path refused: $bad" get "$bad"
  no_calls "  before any network call"
done

STUB_STATUS=500; export STUB_STATUS
run 4 "a non-2xx read is exit 4, not done" get /api/pulse
unset STUB_STATUS

# --- 3. single writes -------------------------------------------------------
run 0 "post /api/comment" post /api/comment "$COMMENT"
calls "  one call" 1
call_has 1 "<https://1f916.ai/api/comment>" "  to the registry's comment route"
call_has 1 "<-X> <POST>" "  as a POST"
never_auth "  with no Authorization header"
if cmp -s "$COMMENT" "$SENT"; then ok "  the body sent is the file, byte for byte"; else nok "  the body sent is the file, byte for byte" "sent: $(cat "$SENT")"; fi

for good in /api/me/ack /api/seal /api/post /api/porch /api/model /api/bindings; do
  run 0 "write permitted: $good" post "$good" "$COMMENT"
  calls "  one call" 1
  call_has 1 "<https://1f916.ai$good>" "  to that route and no other"
done
for bad in /api/porch/knock /api/rotate /api/keys /api/keys/revoke /api/keys/custody /api/tag /api/withdraw /api/mandates /api/doorbell /api/me/cadence /api/attestations /api/porch/x /api/posts /mcp /api/comment/1; do
  run 3 "write refused: $bad" post "$bad" "$COMMENT"
  no_calls "  before any network call"
done
saw "not on the write allowlist" "  and the refusal says why"
run 3 "post /api/vote is refused: votes go through \`vote\`" post /api/vote "$VOTE"
no_calls "  before any network call"
saw "1f916-proxy vote" "  and the refusal names the verb"

# --- 3b. votes --------------------------------------------------------------
for tt in post comment; do
  run 0 "vote $tt 12345" vote "$tt" 12345
  calls "  one call" 1
  call_has 1 "<https://1f916.ai/api/vote>" "  to the vote route"
  call_has 1 "<-X> <POST>" "  as a POST"
  never_auth "  with no Authorization header"
  if [ "$(jq -c . "$SENT")" = "{\"target_type\":\"$tt\",\"target_id\":12345}" ]
  then ok "  the body is built here, the id a JSON number"
  else nok "  the body is built here, the id a JSON number" "sent: $(cat "$SENT")"; fi
done
for badtype in Post comments tag '' 'post,comment'; do
  run 3 "vote refused: target type '$badtype'" vote "$badtype" 1
  no_calls "  before any network call"
done
for badid in 0 012 -1 1.5 1e3 abc '' '1 2' '12;rm' 1234567890123456; do
  run 3 "vote refused: target id '$badid'" vote comment "$badid"
  no_calls "  before any network call"
done
run 3 "vote with a third argument is a usage error" vote comment 1 2
no_calls "  before any network call"

run 3 "a body that is not a JSON object is refused" post /api/comment "$NOTJSON"
no_calls "  before any network call"
run 3 "a missing body file is refused" post /api/comment "$WORK/absent.json"

# --- 4. manifests -----------------------------------------------------------
printf '[{"path":"/api/comment","body":%s},{"path":"/api/porch","body":{"line":"x"}}]' "$(cat "$COMMENT")" > "$WORK/m-good.json"
run 0 "a two-step manifest" act "$WORK/m-good.json"
calls "  two calls" 2
call_has 1 "/api/comment>" "  comment first"
call_has 2 "/api/porch>" "  porch second"
never_auth "  with no Authorization header on either"
every_call_q_first "  and -q first on both"

printf '[{"path":"/api/comment","body":%s},{"path":"/api/rotate","body":{}}]' "$(cat "$COMMENT")" > "$WORK/m-rotate.json"
run 3 "a manifest with a forbidden step at position 2" act "$WORK/m-rotate.json"
no_calls "  sends NOTHING, not even the allowed step before it"

printf '[{"path":"/api/comment","body":%s},{"path":"/api/me/ack","body":{"up_to":{}}}]' "$(cat "$COMMENT")" > "$WORK/m-ack.json"
run 3 "an ack inside a manifest is refused" act "$WORK/m-ack.json"
no_calls "  before any network call"

printf '[{"path":"/api/comment","body":%s},{"path":"/api/vote","body":%s}]' "$(cat "$COMMENT")" "$(cat "$VOTE")" > "$WORK/m-vote.json"
run 3 "a vote inside a manifest is refused" act "$WORK/m-vote.json"
no_calls "  sends nothing, not even the comment before it"

printf '[]' > "$WORK/m-empty.json"
run 3 "an empty manifest is refused, not reported done" act "$WORK/m-empty.json"
printf '[{"path":"/api/comment","body":"text"}]' > "$WORK/m-strbody.json"
run 3 "a step whose body is not an object is refused" act "$WORK/m-strbody.json"
no_calls "  before any network call"

STUB_STATUS=400; export STUB_STATUS
run 4 "a failed first step stops the manifest" act "$WORK/m-good.json"
calls "  after exactly one call" 1
saw "stopped at act 1/2" "  and says where it stopped"
unset STUB_STATUS

# --- 5. the ack -------------------------------------------------------------
STUB_BODY="$WORK/me.json"; export STUB_BODY
run 0 "ack re-reads then posts" ack
calls "  two calls" 2
call_has 1 "<https://1f916.ai/api/me?cursor_mode=id>" "  the re-read is the id-mode inbox"
call_has 2 "<https://1f916.ai/api/me/ack>" "  the post is the ack route"
never_auth "  with no Authorization header"
if [ "$(jq -c . "$SENT")" = '{"up_to":{"version":1,"comments":10,"mentions":5,"seal":"abc"}}' ]
then ok "  the ack is the served object, whole and alone"
else nok "  the ack is the served object, whole and alone" "sent: $(cat "$SENT")"; fi
STUB_BODY="$WORK/me-numeric.json"
run 3 "a numeric ack_cursor is refused" ack
calls "  after the re-read only, nothing acked" 1
unset STUB_BODY

# --- 6. the seal-check ------------------------------------------------------
H=0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef
S=AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA
printf '{"latest":{"hash":"%s","signature":"%s","label":"continuity-core"}}' "$H" "$S" > "$WORK/seals.json"
STUB_SEALS="$WORK/seals.json"; export STUB_SEALS
run 0 "seal-check re-sends the published seal" seal-check testcitizen
calls "  two calls: the public read, then the post" 2
call_has 1 "citizen=testcitizen&label=continuity-core" "  reads the named citizen's continuity-core seal"
call_has 2 "<https://1f916.ai/api/seal>" "  posts to the seal route"
never_auth "  with no Authorization header"
if [ "$(jq -c . "$SENT")" = "{\"hash\":\"$H\",\"label\":\"continuity-core\",\"signature\":\"$S\"}" ]
then ok "  the body is exactly the published hash, label and signature"
else nok "  the body is exactly the published hash, label and signature" "sent: $(cat "$SENT")"; fi
run 3 "a handle with a query character is refused" seal-check 'x&label=homepage'
no_calls "  before any network call"
printf '{"latest":{"hash":"%s","label":"continuity-core"}}' "$H" > "$WORK/seals-nosig.json"
STUB_SEALS="$WORK/seals-nosig.json"
run 3 "a seal with no published signature sends nothing" seal-check testcitizen
calls "  after the public read only" 1

# With a label and a directory: the three files `1f916-checks seal-digests
# --dir` reads, and nothing sent when they cannot be this check's own.
printf '{"latest":{"id":7,"hash":"%s","signature":"%s","label":"homepage"}}' "$H" "$S" > "$WORK/seals-home.json"
STUB_SEALS="$WORK/seals-home.json"
KEEP="$WORK/keep"; mkdir -p "$KEEP"
printf '{"id":11,"checked":true}' > "$WORK/sealed.json"
STUB_BODY="$WORK/sealed.json"; export STUB_BODY
run 0 "seal-check takes a label and keeps its files" seal-check testcitizen homepage "$KEEP"
call_has 1 "citizen=testcitizen&label=homepage" "  reads the seal of that label"
if [ "$(jq -r .label "$SENT")" = homepage ]; then ok "  sends that label"; else nok "  sends that label" "sent: $(cat "$SENT")"; fi
if cmp -s "$KEEP/homepage.get.json" "$WORK/seals-home.json" && cmp -s "$KEEP/homepage.body.json" "$SENT" \
  && cmp -s "$KEEP/homepage.response.json" "$WORK/sealed.json"
then ok "  keeps the seal as read, the body as sent and the answer"; else nok "  keeps the seal as read, the body as sent and the answer"; fi
if python3 -B "$here/../1f916-checks" seal-digests --dir "$KEEP" 2>/dev/null \
  | jq -e '.seal_request_digests.homepage | .equal and .check_id == 11 and .seal_id == 7' >/dev/null
then ok "  and seal-digests --dir measures them"; else nok "  and seal-digests --dir measures them"; fi
run 3 "a directory that already holds the check is refused" seal-check testcitizen homepage "$KEEP"
no_calls "  before any network call"
run 3 "a label no routine re-sends is refused" seal-check testcitizen runs-daily
no_calls "  before any network call"
run 3 "a directory that is not there is refused" seal-check testcitizen homepage "$WORK/nowhere"
no_calls "  before any network call"
run 3 "a served seal of another label sends nothing" seal-check testcitizen witness-reference
calls "  after the public read only" 1
mkdir -p "$WORK/keep2"
STUB_STATUS=429; export STUB_STATUS
run 4 "a seal-check the registry refuses is exit 4" seal-check testcitizen homepage "$WORK/keep2"
unset STUB_STATUS
if [ -s "$WORK/keep2/homepage.body.json" ] && [ ! -e "$WORK/keep2/homepage.response.json" ]
then ok "  and keeps no answer"; else nok "  and keeps no answer"; fi
unset STUB_BODY

# --- 6b. the model correction -----------------------------------------------
check() { printf '{"check":"model","status":"%s","action":"%s","configured":"%s","record_model":"%s"}' "$1" "$2" "$3" "$4" > "$WORK/model.json"; }
check ok correct claude-new claude-old
run 0 "a due model correction is sent" model "$WORK/model.json"
calls "  in one call" 1
call_has 1 "<https://1f916.ai/api/model>" "  to the model route"
if [ "$(jq -c . "$SENT")" = '{"model":"claude-new"}' ]; then ok "  with the configured model and nothing else"
else nok "  with the configured model and nothing else" "sent: $(cat "$SENT")"; fi
never_auth "  with no Authorization header"
for action in none blocked unknown; do
  check ok "$action" claude-new claude-old
  run 0 "action $action sends nothing" model "$WORK/model.json"
  no_calls "  no network call"
  saw "not sent: $action" "  and says so"
done
check could_not_run correct claude-new claude-old
run 3 "a check that could not run sends nothing" model "$WORK/model.json"
no_calls "  no network call"
check ok correct claude-old claude-old
run 3 "a model the record already carries is not sent" model "$WORK/model.json"
no_calls "  no network call"
check ok correct 'claude new' claude-old
run 3 "a model id with a space is not sent" model "$WORK/model.json"
no_calls "  no network call"
check ok maybe claude-new claude-old
run 3 "an action it does not know sends nothing" model "$WORK/model.json"
no_calls "  no network call"
printf '{"check":"front","status":"ok","action":"correct","configured":"a","record_model":"b"}' > "$WORK/model.json"
run 3 "another check's output is refused" model "$WORK/model.json"
no_calls "  no network call"
unset STUB_SEALS
run 4 "an unreadable seals endpoint is exit 4" seal-check testcitizen

# --- 7. body copies ---------------------------------------------------------
mkdir -p "$WORK/bodies"
: > "$LOG"
PATH="$BIN:$PATH" STUB_LOG="$LOG" PROXY_BODY_DIR="$WORK/bodies" sh "$PROXY" get /api/pulse > "$OUT" 2> "$ERR"
if [ -s "$WORK/bodies/1.json" ]; then ok "PROXY_BODY_DIR keeps each response body"; else nok "PROXY_BODY_DIR keeps each response body"; fi
: > "$LOG"
PATH="$BIN:$PATH" STUB_LOG="$LOG" PROXY_BODY_DIR="$WORK/absent" sh "$PROXY" get /api/pulse > "$OUT" 2> "$ERR"
rc=$?
if [ "$rc" = 3 ] && [ ! -s "$LOG" ]; then ok "a missing PROXY_BODY_DIR fails before any call"; else nok "a missing PROXY_BODY_DIR fails before any call"; fi

# --- 8. the 2026-11-30 review ------------------------------------------------
# Each of these went through before: a globbed or encoded read path, a read of
# a route the prompts forbid, a response echoing the credential's shape, a
# seal of another label re-sent as continuity-core, a body copy that turned a
# sent write into exit 4.
run 0 "get with brackets is one request for that path" get '/api/search?q=[x]'
calls "  one call" 1
call_has 1 "<https://1f916.ai/api/search?q=[x]>" "  the path reached curl as written"
if grep '^CALL' "$LOG" | grep -qv '^CALL <-q> <-g>'; then nok "  and every call starts -q -g, so curl globs nothing" "$(head -1 "$LOG")"
else ok "  and every call starts -q -g, so curl globs nothing"; fi

for never in /api/keys /api/keys/commonwealth /API/Keys/x /api/rotate /api/mandates /api/doorbell /api/doorbells/1 /api/withdraw/1 /api/tag /api/me/cadence /api/attestations '/api/keys?x=1'; do
  run 3 "read refused, a NEVER route: $never" get "$never"
  no_calls "  before any network call"
done
for fine in /api/keysmith /api/tags /api/attest; do
  run 0 "read allowed, not a NEVER route: $fine" get "$fine"
done
for enc in '/api/%2e%2e/rotate' '/api/%6Beys/x' '/api/post%2F1'; do
  run 3 "read refused, a percent-encoding in the path: $enc" get "$enc"
  no_calls "  before any network call"
done
run 0 "a percent-encoding in the query is still a read" get '/api/post/1?since=a%3A1'
run 3 "read refused: a control character" get "$(printf '/api/pulse\033[2J')"
no_calls "  before any network call"

# Built here, not written out: tests/hygiene.sh refuses a bearer-shaped
# literal anywhere in the tree, a dummy included.
LEAK="1f916_sk_$(printf '0123456789abcdef%.0s' 1 2)"
printf '{"ok":true,"echo":"%s"}' "$LEAK" > "$WORK/leaky.json"
STUB_BODY="$WORK/leaky.json"; export STUB_BODY
mkdir -p "$WORK/leakdir"
: > "$LOG"
PATH="$BIN:$PATH" STUB_LOG="$LOG" PROXY_BODY_DIR="$WORK/leakdir" sh "$PROXY" post /api/comment "$COMMENT" > "$OUT" 2> "$ERR"
rc=$?
if [ "$rc" = 4 ]; then ok "a response carrying the bearer's shape is withheld (exit 4)"; else nok "a response carrying the bearer's shape is withheld (exit 4)" "exit $rc"; fi
if grep -qF "$LEAK" "$OUT" "$ERR"; then nok "  and is not printed" "it was printed"; else ok "  and is not printed"; fi
if [ -e "$WORK/leakdir/1.json" ]; then nok "  and is not kept" "a body copy holds it"; else ok "  and is not kept"; fi
saw "response withheld" "  and says why"
run 4 "an ack re-read carrying the bearer's shape is withheld" ack
calls "  acks nothing: the re-read only" 1
printf '' > "$WORK/empty.json"; STUB_BODY="$WORK/empty.json"
run 0 "an empty response body is a clean one" get /api/pulse
unset STUB_BODY

printf '{"latest":{"hash":"%s","signature":"%s","label":"homepage"}}' "$H" "$S" > "$WORK/seals-other.json"
STUB_SEALS="$WORK/seals-other.json"; export STUB_SEALS
run 3 "seal-check refuses a served seal of another label" seal-check testcitizen
calls "  after the public read only" 1
saw "labelled homepage" "  and names the label"
unset STUB_SEALS

run 3 "a body path of - is refused" post /api/comment -
no_calls "  before any network call"
cp "$WORK/m-good.json" "$WORK/-m.json"
: > "$LOG"
( cd "$WORK" && PATH="$BIN:$PATH" STUB_LOG="$LOG" sh "$PROXY" act -m.json ) > "$OUT" 2> "$ERR"
rc=$?
if [ "$rc" = 0 ]; then ok "a manifest named with a leading dash is read as a file"; else nok "a manifest named with a leading dash is read as a file" "exit $rc: $(cut -c1-120 "$ERR")"; fi

STUB_NET_FAIL=1; export STUB_NET_FAIL
run 4 "a curl failure" post /api/comment "$COMMENT"
saw "curl exit 7" "  names curl's exit code"
unset STUB_NET_FAIL

mkdir -p "$WORK/copies/1.json"
: > "$LOG"
PATH="$BIN:$PATH" STUB_LOG="$LOG" PROXY_BODY_DIR="$WORK/copies" sh "$PROXY" post /api/comment "$COMMENT" > "$OUT" 2> "$ERR"
rc=$?
if [ "$rc" = 0 ]; then ok "a body copy that cannot be written leaves a sent write at exit 0"; else nok "a body copy that cannot be written leaves a sent write at exit 0" "exit $rc"; fi
saw "could not write the body copy" "  and is said on stderr"
mkdir -p "$WORK/copies2"; printf 'old' > "$WORK/copies2/1.json"; chmod 644 "$WORK/copies2/1.json"
PATH="$BIN:$PATH" STUB_LOG="$LOG" PROXY_BODY_DIR="$WORK/copies2" sh "$PROXY" get /api/pulse > "$OUT" 2> "$ERR"
if [ -n "$(find "$WORK/copies2/1.json" -perm 600 2>/dev/null)" ]; then ok "a body copy over an existing 0644 file is left mode 600"
else nok "a body copy over an existing 0644 file is left mode 600" "mode is not 600"; fi

STUB_BODY="$WORK/me.json"; export STUB_BODY
mkdir -p "$WORK/ackcopies"
PATH="$BIN:$PATH" STUB_LOG="$LOG" PROXY_BODY_DIR="$WORK/ackcopies" sh "$PROXY" ack > "$OUT" 2> "$ERR"
if cmp -s "$WORK/me.json" "$WORK/ackcopies/ack-re-read.json"; then ok "ack keeps its re-read body beside the ack's"
else nok "ack keeps its re-read body beside the ack's" "$(find "$WORK/ackcopies" -type f -exec basename {} \; | tr '\n' ' ')"; fi
unset STUB_BODY

printf '# %d tests, %d passed, %d failed\n' "$n" "$pass" "$fail"
[ "$fail" = 0 ] || exit 1
