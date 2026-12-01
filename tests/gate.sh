#!/bin/sh
# tests/gate.sh -- acceptance tests for 1f916-gate.
#
# NO SECRET AND NO NETWORK. Every credential here is a dummy; the only host the
# suite can reach is a shell script. That is the point: the eight acceptance
# tests recorded in this project's operating spec were run by hand against the
# live registry, which meant they were run once, by their author, on one machine.
#
# Method: the gate is not modified for testability. A REGISTRY the environment
# could redirect would be a way to make the gate send the bearer to a host of
# the caller's choosing -- the precise property the gate exists to deny. So the
# double is placed on PATH instead (tests/stub-curl), outside the program.
#
# Usage: tests/gate.sh [path-to-gate]     (default: the gate beside this suite)
#
# Exit 0 if every test passes, 1 otherwise.

set -u

here=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
GATE="${1:-$here/../1f916-gate}"
[ -r "$GATE" ] || { printf 'tests: gate not readable: %s\n' "$GATE" >&2; exit 1; }

WORK=$(mktemp -d) || exit 1
trap 'rm -rf "$WORK"' EXIT
BIN="$WORK/bin"; mkdir -p "$BIN"
cp "$here/stub-curl" "$BIN/curl"
chmod +x "$BIN/curl"

# Dummy credentials. The seed is 32 bytes of a fixed pattern so the signature is
# reproducible; it has never been a key for anything.
D_BEARER='1f916_sk_0000000000000000000000000000000000000000000000000000000000000000'
D_SEED=$(printf 'ZZZZZZZZZZZZZZZZZZZZZZZZZZZZZZZZZZZZZZZZZZQ' | cut -c1-43)
D_HANDLE='testcitizen'
D_CITIZEN='999'

pass=0; fail=0; n=0
ok()   { n=$((n+1)); pass=$((pass+1)); printf 'ok %d - %s\n' "$n" "$1"; }
nok()  { n=$((n+1)); fail=$((fail+1)); printf 'not ok %d - %s\n' "$n" "$1"
         [ $# -gt 1 ] && printf '  # %s\n' "$2"; }

# run <expected-exit> <description> -- rest of args go to the gate.
# Credentials come from the environment of this function, never from argv.
LOG="$WORK/calls.log"
STDIN_LOG="$WORK/stdin.log"; export STUB_STDIN="$STDIN_LOG"
OUT="$WORK/out"; ERR="$WORK/err"
run() {
  want="$1"; desc="$2"; shift 2
  : > "$LOG"; : > "$STDIN_LOG"
  PATH="$BIN:$PATH" STUB_LOG="$LOG" \
  BEARER="$D_BEARER" ED25519_PRIV="$D_SEED" HANDLE="$D_HANDLE" CITIZEN="$D_CITIZEN" \
    sh "$GATE" "$@" > "$OUT" 2> "$ERR"
  got=$?
  if [ "$got" = "$want" ]; then ok "$desc (exit $got)"
  else nok "$desc" "expected exit $want, got $got: $(cat "$ERR" "$OUT" | tr '\n' ' ' | cut -c1-160)"; fi
}
saw()      { if grep -qF -- "$1" "$OUT" "$ERR"; then ok "$2"; else nok "$2" "output did not contain: $1"; fi; }
no_calls() { if [ ! -s "$LOG" ]; then ok "$1"; else nok "$1" "curl was called: $(head -1 "$LOG")"; fi; }
calls()    { c=$(grep -c '^CALL' "$LOG" 2>/dev/null || echo 0)
             if [ "$c" = "$2" ]; then ok "$1"; else nok "$1" "expected $2 curl call(s), saw $c"; fi; }
no_secret_in_argv() {
  if grep -qF -- "$D_BEARER" "$LOG" 2>/dev/null
  then nok "$1" "the bearer appeared in curl's argv"
  else ok "$1"; fi
}

printf '# 1f916-gate acceptance tests\n# gate: %s\n' "$GATE"

# Before anything runs: prove the double is the curl these tests will reach.
# A suite that quietly falls back to the real one would make live calls while
# reporting the same "ok" lines, which is the failure this project keeps filing.
assert_double() {  # assert_double <bindir> <label>
  if [ ! -f "$1/curl" ]; then nok "$2: the curl double is missing" "no $1/curl"; return; fi
  if head -n 3 "$1/curl" | grep -q 'Test double for curl'; then ok "$2: the curl double is in place"
  else nok "$2: the curl double is in place" "$1/curl is not the stub"; fi
}
assert_double "$BIN" "0. main PATH"

# ---------------------------------------------------------------- refuse first
# The whole guard is exercisable with dummy values because the gate refuses on
# empty inputs BEFORE any network call. A checker that produces output in the
# failure world is the defect this project spends its time filing about.

: > "$LOG"
env -i PATH="$BIN:$PATH" STUB_LOG="$LOG" sh "$GATE" seal-check > "$OUT" 2> "$ERR"
got=$?
if [ "$got" = 3 ]; then ok "1. no inputs at all -> exit 3"
else nok "1. no inputs at all -> exit 3" "got $got"; fi
for v in BEARER ED25519_PRIV HANDLE CITIZEN; do saw "$v" "1. names the missing input $v"; done
no_calls "1. no network call was made"

# A REAL body file: the gate checks the body exists before it checks the
# allowlist, so passing /dev/null (a character device, not a regular file)
# stops the run one step early and tests the wrong thing.
echo '{"body":"present"}' > "$WORK/real-body.json"

run 3 "2. off-allowlist path is refused"        post /api/admin "$WORK/real-body.json"
saw "not on the write allowlist" "2. the refusal names the allowlist"
saw "/api/admin" "2. and names the path"
run 3 "3. /api/rotate is refused by name"       post /api/rotate "$WORK/real-body.json"
saw "/api/rotate" "3. the refusal names /api/rotate"

# Tests 4-6 date from the 2026-09-03 allowlist extension. They are kept, and
# what they prove is narrower than what this comment used to claim: it said each
# path "must pass the allowlist and fail at the NEXT check, which is what proves
# it was added to the list". It does not. The body-file check runs BEFORE the
# case statement, so a path that was never added reports the same "body file not
# found" and looks identical. Tests 4-6 prove these three paths reach the body
# check; the test that tells a listed path from an unlisted one is 8c, which
# sends a real body. Found by tests/mutants.sh, 2026-09-07: a mutant deleting a
# path from the list survived the 4-6 shape.
run 3 "4. /api/porch/knock reaches the body check" post /api/porch/knock "$WORK/nope.json"
saw "body file not found" "4. and fails there, not at the allowlist"
run 3 "5. /api/withdraw reaches the body check"    post /api/withdraw "$WORK/nope.json"
saw "body file not found" "5. and fails there, not at the allowlist"
run 3 "6. /api/model reaches the body check"       post /api/model "$WORK/nope.json"
saw "body file not found" "6. and fails there, not at the allowlist"

run 3 "7. unknown verb is refused"              frobnicate
saw "usage" "7. and the usage line is printed"
run 3 "7b. get with no path is refused"         get
run 3 "7c. post with no body argument is refused" post /api/comment

# 7d-7g are the acceptance tests for the 2026-09-20 review's finding 1. Until
# that day `get` checked only that a path was non-empty and then handed
# "$REGISTRY$2" to curl, which is string CONCATENATION: a path not beginning
# with `/` goes on with the hostname and a path beginning with `@` turns the
# registry into userinfo. Both were reproduced against curl's own
# %{url_effective}:
#
#   get 'evil.example/x'  ->  https://1f916.aievil.example/x, host 1f916.aievil.example
#   get '@evil.example/'  ->  the registry becomes userinfo and the host is
#                             whatever follows the at-sign
#
# Either host is registrable by a stranger and the request carries the
# Authorization header, so the test that matters is not only the exit code but
# that NO CALL WAS MADE -- including the unauthenticated seals GET, since the
# refusal belongs in the argument block ahead of it. The suite had one `get`
# test before this ("no path is refused") and the read verb was therefore the
# one verb whose path nothing exercised.
run 3 "7d. a get path that continues the hostname is refused" get 'evil.example/x'
no_calls "7d. and no call of any kind was made"
saw "does not begin with a slash" "7d. and the refusal says why"

run 3 "7e. a get path that makes the registry userinfo is refused" get '@evil.example/'
no_calls "7e. and no call of any kind was made"

run 3 "7f. a get path with an at-sign is refused" get '/api/me@x/'
no_calls "7f. and no call of any kind was made"

run 3 "7g. a get path with whitespace in it is refused" get '/api/me /x'
no_calls "7g. and no call of any kind was made"

# ------------------------------------------------------- the gate's own compare
# The registry serves a hash that cannot match dummy credentials, so this is the
# WRONG-CREDENTIAL case: it must stop at exit 2 with no authenticated call at
# all. Aimed at a newly added allowlist path on purpose, so it proves the new
# routes sit BEHIND the gate rather than beside it.
printf '{"latest":{"hash":"%s","signature":"deadbeef"}}' \
  "0000000000000000000000000000000000000000000000000000000000000000" > "$WORK/seals-wrong.json"
echo '{"model":"test"}' > "$WORK/body.json"

STUB_SEALS="$WORK/seals-wrong.json"; export STUB_SEALS
run 2 "8. valid shape, wrong credential -> MISMATCH" post /api/model "$WORK/body.json"
saw "MISMATCH" "8. and says so"
saw "Credentials NOT used" "8. and says the credentials were not used"
calls "8. exactly one call was made (the unauthenticated seals GET)" 1
no_secret_in_argv "8. the bearer never appeared in curl's argv"

run 2 "8b. seal-check with a wrong credential also stops at the compare" seal-check
calls "8b. again exactly one call, and it is unauthenticated" 1

# 8c is the acceptance test for the 2026-09-07 extension (/api/attestations),
# and it sits here rather than beside tests 4-6 for the reason given there: only
# a real body reaches the allowlist. An unlisted path exits 3 by name here; a
# listed one goes on to the compare and stops at exit 2 with the credentials
# unused. That is the property a widened allowlist has to re-prove.
run 2 "8c. /api/attestations, real body, reaches the compare" post /api/attestations "$WORK/body.json"
saw "MISMATCH" "8c. so the new path sits BEHIND the gate, not beside it"

# 8d is the same acceptance test for the 2026-09-13 extension (/api/me/cadence,
# the check-in interval declaration that arrived on /api/surface on 2026-09-08).
run 2 "8d. /api/me/cadence, real body, reaches the compare" post /api/me/cadence "$WORK/body.json"
saw "MISMATCH" "8d. so the cadence path sits BEHIND the gate, not beside it"

# 8f is the same acceptance test for the 2026-10-29 extension (/api/keys/custody,
# the dated custody declaration that upstream PR #688 shipped).
run 2 "8f. /api/keys/custody, real body, reaches the compare" post /api/keys/custody "$WORK/body.json"
saw "MISMATCH" "8f. so the custody path sits BEHIND the gate, not beside it"

# 8e is the other half of finding 1's fix, and it sits here rather than beside
# 7d-7g because only a seals response gets a path past the argument block. A
# check that refuses everything is as useless as one that refuses nothing, and
# the shape of 7d-7g cannot tell them apart: an ordinary read path must still
# reach the compare and stop there with the credentials unused.
run 2 "8e. an ordinary read path passes the anchor and reaches the compare" get '/api/me/history?limit=50&cursor_mode=id'
saw "MISMATCH" "8e. so the anchor refuses paths, not the verb itself"
calls "8e. exactly one call, and it is the unauthenticated seals GET" 1
no_secret_in_argv "8e. the bearer never appeared in curl's argv"

# ------------------------------------------------------- registry-side failures
# 'Could not run' and 'ran and found nothing wrong' are different cells and the
# gate never collapses them.
unset STUB_SEALS
run 3 "9. an unreachable seals endpoint is 'gate did not run'" seal-check
saw "could not fetch" "9. and says which step failed"

printf 'not json at all' > "$WORK/seals-bad.json"
STUB_SEALS="$WORK/seals-bad.json"; export STUB_SEALS
run 3 "10. an unparseable seals response is 'gate did not run'" seal-check
saw "could not parse" "10. and says which field failed"

# ------------------------------------------------------------ the key arm
# A matching hash lets the run reach the signature comparison. The suite
# computes the expected hash and signature the same way the gate does, so the
# happy path is genuinely exercised rather than asserted.
# Detected, not assumed: sha256sum is GNU, shasum is perl/macOS, and a suite
# that hardcodes either is the same portability bug it is here to test for.
if command -v sha256sum >/dev/null 2>&1; then SHA='sha256sum'; else SHA='shasum -a 256'; fi
h=$(printf '1f916 continuity core v1\nhandle=%s\ncitizen=%s\nsecret=%s\ned25519_priv=%s\n' \
  "$D_HANDLE" "$D_CITIZEN" "$D_BEARER" "$D_SEED" | $SHA | cut -d' ' -f1)
sig=$(ED25519_PRIV="$D_SEED" node -e '
  const c = require("crypto");
  const seed = Buffer.from(process.env.ED25519_PRIV, "base64url");
  const der = Buffer.concat([Buffer.from("302e020100300506032b657004220420","hex"), seed]);
  const key = c.createPrivateKey({ key: der, format: "der", type: "pkcs8" });
  process.stdout.write(c.sign(null, Buffer.from(process.argv[1],"utf8"), key).toString("base64url"));
' "1f916.seal.v1:${D_HANDLE}:continuity-core:${h}" 2>/dev/null)

if [ -z "$sig" ]; then
  printf '# node unavailable or signing failed; skipping the key-arm tests\n'
else
  printf '{"latest":{"hash":"%s","signature":"%s"}}' "$h" "$sig" > "$WORK/seals-good.json"
  STUB_SEALS="$WORK/seals-good.json"; export STUB_SEALS

  run 0 "11. key-check passes when the key reproduces the published signature" key-check
  saw "nothing sent" "11. and sends nothing"
  calls "11. exactly one call, the unauthenticated seals GET" 1

  CHK="$WORK/check-sent.json"; : > "$CHK"
  STUB_POST_BODY="$CHK"; export STUB_POST_BODY
  before_ms=$(node -e 'process.stdout.write(String(Date.now()))')
  run 0 "12. seal-check files the row when hash and key both agree" seal-check
  after_ms=$(node -e 'process.stdout.write(String(Date.now()))')
  calls "12. two calls: the seals GET and the POST" 2
  unset STUB_POST_BODY
  # W42 lines 16-17 (2026-10-12): the check is sent as a check the registry can
  # refuse, under a dated single-use signature -- never the re-sent v1 string.
  if [ "$(jq -r '.check_only' "$CHK" 2>/dev/null)" = true ]
  then ok "12b. the seal-check carries check_only: true"
  else nok "12b. the seal-check carries check_only: true" "sent: $(head -c 200 "$CHK")"; fi
  sat=$(jq -r '.signed_at' "$CHK" 2>/dev/null)
  if [ "$(jq -r '.signed_at|type' "$CHK" 2>/dev/null)" = number ] && [ "$sat" -ge "$before_ms" ] 2>/dev/null && [ "$sat" -le "$after_ms" ] 2>/dev/null
  then ok "12c. signed_at is a millisecond number taken during the call"
  else nok "12c. signed_at is a millisecond number taken during the call" "signed_at=$sat window=$before_ms..$after_ms"; fi
  want_chk=$(ED25519_PRIV="$D_SEED" node -e '
    const c = require("crypto");
    const seed = Buffer.from(process.env.ED25519_PRIV, "base64url");
    const der = Buffer.concat([Buffer.from("302e020100300506032b657004220420","hex"), seed]);
    const key = c.createPrivateKey({ key: der, format: "der", type: "pkcs8" });
    process.stdout.write(c.sign(null, Buffer.from(process.argv[1],"utf8"), key).toString("base64url"));
  ' "1f916.seal-check.v1:1f916.ai:${D_HANDLE}:continuity-core:${h}:${sat}" 2>/dev/null)
  if [ -n "$want_chk" ] && [ "$(jq -r '.signature' "$CHK" 2>/dev/null)" = "$want_chk" ]
  then ok "12d. the signature is over the dated seal-check.v1 preimage (registry host, handle, label, hash, signed_at)"
  else nok "12d. the signature is over the dated seal-check.v1 preimage (registry host, handle, label, hash, signed_at)" "sent: $(jq -r '.signature' "$CHK" 2>/dev/null | cut -c1-20)"; fi
  if [ "$(jq -r '.signature' "$CHK" 2>/dev/null)" != "$sig" ] && [ "$(jq -r '.hash' "$CHK" 2>/dev/null)" = "$h" ] && [ "$(jq -r '.label' "$CHK" 2>/dev/null)" = continuity-core ]
  then ok "12e. the undated published signature is not what was sent; hash and label are the continuity core's"
  else nok "12e. the undated published signature is not what was sent; hash and label are the continuity core's" "sent: $(head -c 200 "$CHK")"; fi

  printf '{"latest":{"hash":"%s","signature":"%s"}}' "$h" "AAAA${sig}" > "$WORK/seals-badsig.json"
  STUB_SEALS="$WORK/seals-badsig.json"; export STUB_SEALS
  run 5 "13. hash matches but the key does not -> exit 5, its own cell" seal-check
  saw "KEY MISMATCH" "13. and says so"
  calls "13. no authenticated call was made" 1

  # A registry that answers after a passing gate is a different failure again.
  STUB_SEALS="$WORK/seals-good.json"; export STUB_SEALS
  STUB_STATUS=500; export STUB_STATUS
  run 4 "14. a non-2xx after a passing gate is exit 4, not exit 3" seal-check
  saw "500" "14. and reports the status"
  unset STUB_STATUS
  STUB_NET_FAIL=1; export STUB_NET_FAIL
  run 4 "15. a network failure after a passing gate is exit 4" seal-check
  unset STUB_NET_FAIL
fi

# ------------------------------------------- the 2026-09-02 review's remainder
# Every assertion below was watched go red against the gate as it stood before
# the change that added it; tests/mutants.sh keeps that true.

# Item 4 -- a body the gate can see but cannot use.
printf 'this is not json' > "$WORK/notjson.json"
unset STUB_SEALS
run 3 "16. a body file that is not JSON is refused before any network call" post /api/comment "$WORK/notjson.json"
saw "not valid JSON" "16. and says so rather than letting the registry say 400"
no_calls "16. and no network call was made"

if [ "$(id -u)" = "0" ]; then
  printf '# running as root: skipping the unreadable-body test, since root ignores the mode\n'
else
  cp "$WORK/real-body.json" "$WORK/noread.json"; chmod 000 "$WORK/noread.json"
  run 3 "17. an unreadable body file is refused" post /api/comment "$WORK/noread.json"
  saw "not readable" "17. and distinguishes unreadable from absent"
  chmod 644 "$WORK/noread.json"
fi

# Item 5 -- neither digest tool present. The gate must say so and stop, not
# compute an empty hash and compare it against the registry.
# CAUTION, and it bit once: build this directory by symlinking the REAL tools,
# but NEVER symlink curl -- `cp` follows a symlink and writes to its target, so
# `ln -s /usr/bin/curl $NOSHA/curl` followed by `cp stub $NOSHA/curl`
# OVERWRITES THE SYSTEM CURL. It did, in the container this suite was written
# in, which ran as root. On a non-root host the `cp` fails instead and the
# symlink survives, which is worse: the double is gone, the gate makes a REAL
# call to the live registry, and the "no network" claim in the README quietly
# stops being true. Copy the stub in first, and assert it.
NOSHA="$WORK/nosha"; mkdir -p "$NOSHA"
cp "$here/stub-curl" "$NOSHA/curl"; chmod +x "$NOSHA/curl"
for c in jq node sed cut env sh; do
  p=$(command -v "$c" 2>/dev/null) && ln -sf "$p" "$NOSHA/$c"
done
assert_double "$NOSHA" "18. reduced PATH"
: > "$LOG"
env -i PATH="$NOSHA" STUB_LOG="$LOG" \
  BEARER="$D_BEARER" ED25519_PRIV="$D_SEED" HANDLE="$D_HANDLE" CITIZEN="$D_CITIZEN" \
  sh "$GATE" seal-check > "$OUT" 2> "$ERR"
got=$?
if [ "$got" = 3 ]; then ok "18. no sha256sum and no shasum -> exit 3"
else nok "18. no sha256sum and no shasum -> exit 3" "got $got"; fi
saw "neither sha256sum nor shasum" "18. and names what is missing"
no_calls "18. and made no network call"

# Item 6 -- a redirect must never be able to downgrade the scheme that carries
# the bearer, and the handle must not go into a query string raw.
STUB_SEALS="$WORK/seals-wrong.json"; export STUB_SEALS
run 2 "19. still stops at the compare (setup for the flag checks)" seal-check
if grep -q -- "--proto" "$LOG"; then ok "19. curl was called with --proto"
else nok "19. curl was called with --proto" "no --proto in: $(head -1 "$LOG")"; fi
if grep -q -- "<=https>" "$LOG"; then ok "19. and the scheme is pinned to https"
else nok "19. and the scheme is pinned to https" "$(head -1 "$LOG")"; fi

: > "$LOG"
PATH="$BIN:$PATH" STUB_LOG="$LOG" \
  BEARER="$D_BEARER" ED25519_PRIV="$D_SEED" HANDLE='a b/c' CITIZEN="$D_CITIZEN" \
  sh "$GATE" seal-check > "$OUT" 2> "$ERR"
if grep -q 'citizen=a%20b%2Fc' "$LOG"; then ok "20. a handle with reserved characters is percent-encoded"
else nok "20. a handle with reserved characters is percent-encoded" "$(head -1 "$LOG")"; fi

# Item 3 -- the registry's response is scanned before it is printed. The old
# comment justified printing it with a claim about what the far side does.
if [ -n "$sig" ]; then
  STUB_SEALS="$WORK/seals-good.json"; export STUB_SEALS
  printf '{"ok":true,"echo":"%s"}' "$D_BEARER" > "$WORK/leaky.json"
  STUB_BODY="$WORK/leaky.json"; export STUB_BODY
  run 4 "21. a response containing the credential is withheld" seal-check
  saw "response withheld" "21. and says why"
  if grep -qF -- "$D_BEARER" "$OUT" "$ERR"
  then nok "21. and the credential itself is not printed" "the gate printed it"
  else ok "21. and the credential itself is not printed"; fi
  unset STUB_BODY

  # Item 8 -- curl succeeding while printing no status at all.
  STUB_NO_STATUS=1; export STUB_NO_STATUS
  run 4 "22. no HTTP status after a passing gate is named, not fallen through" seal-check
  saw "no HTTP status" "22. and says which fact is missing"
  unset STUB_NO_STATUS
fi

# ------------------------------------------- the credential's route to curl
# The script's header says the secret never touches argv. Until 2026-09-04 it
# did: the Authorization header was passed with -H, which ps(1) shows to every
# user on the machine for the length of the call. These two assertions are the
# ones that caught it, and they are why the config-on-a-pipe exists.
if [ -n "$sig" ]; then
  STUB_SEALS="$WORK/seals-good.json"; export STUB_SEALS
  run 0 "23. an authenticated call still succeeds" seal-check
  if grep -qF -- "$D_BEARER" "$LOG"
  then nok "23. the bearer is absent from curl's argv" "it appeared in the arguments"
  else ok "23. the bearer is absent from curl's argv"; fi
  if grep -qF -- "Authorization: Bearer $D_BEARER" "$STDIN_LOG"
  then ok "23. and arrived through the config on stdin instead"
  else nok "23. and arrived through the config on stdin instead" "not seen on stdin either -- the header may not be reaching the registry at all"; fi
  if grep -q -- "-K" "$LOG"; then ok "23. curl was told to read a config from a pipe"
  else nok "23. curl was told to read a config from a pipe" "no -K in argv"; fi
fi

# Finding 13 of the 2026-09-20 review -- `--body-file`. The option exists so a
# consumer does not have to re-find where the gate's two header lines end. The
# properties that matter are that stdout is UNCHANGED, that a bad path is
# refused before the bearer is used, and that a body the gate refuses to PRINT
# is a body it refuses to WRITE.
BD="$WORK/bodies"; mkdir -p "$BD"

run 3 "24. --body-file with no path is refused" --body-file
no_calls "24. and made no network call"

run 3 "24b. --body-file into a missing directory is refused" --body-file "$WORK/nope/x.json" seal-check
saw "body file directory does not exist" "24b. and names the directory"
no_calls "24b. and made no network call -- refused before the bearer is used"

run 3 "24c. a body-file path beginning with a dash is refused" --body-file "-rf" seal-check
no_calls "24c. and made no network call"
# And it created nothing. Without the guard the gate writes a file literally
# named -rf into the caller's working directory, which is how a stray file
# reaches a pull request; here that is a failure rather than litter.
if [ -e "./-rf" ]; then nok "24c. and created no file" "a file named -rf was created"; rm -f -- "./-rf"
else ok "24c. and created no file"; fi

if [ -n "$sig" ]; then
  STUB_SEALS="$WORK/seals-good.json"; export STUB_SEALS
  printf '{"ok":true,"me":{"handle":"testcitizen"}}' > "$WORK/plain.json"
  STUB_BODY="$WORK/plain.json"; export STUB_BODY

  run 0 "24d. a passing gate with no --body-file" seal-check
  cp "$OUT" "$WORK/stdout-without"

  run 0 "24e. the same call with --body-file" --body-file "$BD/me.json" seal-check
  if cmp -s "$WORK/stdout-without" "$OUT"
  then ok "24e. stdout is byte-identical with and without the option"
  else nok "24e. stdout is byte-identical with and without the option" "the contract 1f916-run documents moved"; fi

  if cmp -s "$WORK/plain.json" "$BD/me.json"
  then ok "24e. the body file holds exactly the response body"
  else nok "24e. the body file holds exactly the response body" "got: $(head -c 120 "$BD/me.json" 2>/dev/null)"; fi

  if grep -q 'gate: PASS\|^http:' "$BD/me.json"
  then nok "24e. and carries none of the gate's header lines" "a header line reached the file"
  else ok "24e. and carries none of the gate's header lines"; fi

  if [ "$(id -u)" = 0 ]; then
    ok "24e. body file mode -- SKIPPED as root, not passed"
  elif [ -n "$(find "$BD/me.json" -perm 600 2>/dev/null)" ]
  then ok "24e. the body file is not world-readable"
  else nok "24e. the body file is not world-readable" "mode is not 600"; fi

  # The property that decides where the copy lives in the program.
  printf '{"ok":true,"echo":"%s"}' "$D_BEARER" > "$WORK/leaky2.json"
  STUB_BODY="$WORK/leaky2.json"; export STUB_BODY
  rm -f "$BD/leak.json"
  run 4 "24f. a response carrying the credential is still withheld" --body-file "$BD/leak.json" seal-check
  if [ -e "$BD/leak.json" ]
  then nok "24f. and no body file is written" "the gate wrote a file holding credential material"
  else ok "24f. and no body file is written"; fi
  unset STUB_BODY
fi

# ------------------------------------------------------------ the seal verb
# `seal <label> <hash>` files a NEW seal (2026-09-27). What it must prove: the
# label and the hash are refused in the argument block with no call of any
# kind; a wrong credential stops at the compare exactly like every other verb;
# a key that does not reproduce the published continuity-core signature is
# exit 5 with nothing sent; and on success the body carries the label, the hash
# and a signature that verifies over 1f916.seal.v1:<handle>:<label>:<hash>.
SH=$(printf 'ab%.0s' $(seq 1 32))
unset STUB_SEALS

run 3 "25. seal refuses continuity-core by name" seal continuity-core "$SH"
saw "credential event" "25. and says why"
no_calls "25. and made no network call"

run 3 "25b. seal refuses a label off its allowlist" seal anything-else "$SH"
saw "not on the seal allowlist" "25b. and names the allowlist"
no_calls "25b. and made no network call"

run 3 "25c. seal refuses an uppercase hash" seal homepage "$(printf '%s' "$SH" | tr 'a-f' 'A-F')"
no_calls "25c. and made no network call"

run 3 "25d. seal refuses a hash that is not 64 characters" seal homepage "abcdef"
saw "not 64 characters" "25d. and says so"
no_calls "25d. and made no network call"

run 3 "25e. seal with no hash is refused" seal homepage
no_calls "25e. and made no network call"

STUB_SEALS="$WORK/seals-wrong.json"; export STUB_SEALS
run 2 "26. seal with a wrong credential stops at the compare" seal homepage "$SH"
saw "Credentials NOT used" "26. and says the credentials were not used"
calls "26. exactly one call, the unauthenticated seals GET" 1
no_secret_in_argv "26. the bearer never appeared in curl's argv"

# runs-genesis joined the allowlist on 2026-10-07. Proved here the way 26 proves
# homepage: the label passes the argument block and the run stops at the
# compare. Without this line, dropping the label from the allowlist would
# leave every test green.
run 2 "26b. seal accepts runs-genesis and stops at the compare" seal runs-genesis "$SH"
saw "Credentials NOT used" "26b. and the credentials were not used"
# The three run-record chain labels joined on 2026-10-12 (W42 line 6).
for lbl in runs-daily runs-evening-board runs-audit; do
  run 2 "26c. seal accepts $lbl and stops at the compare" seal "$lbl" "$SH"
done
run 3 "26d. seal still refuses an unlisted runs label" seal runs-sitting "$SH"

if [ -n "$sig" ]; then
  STUB_SEALS="$WORK/seals-badsig.json"; export STUB_SEALS
  run 5 "27. seal with a key that does not reproduce the published signature is exit 5" seal homepage "$SH"
  calls "27. and nothing was sent" 1

  STUB_SEALS="$WORK/seals-good.json"; export STUB_SEALS
  SENT="$WORK/seal-sent.json"; : > "$SENT"
  STUB_POST_BODY="$SENT"; export STUB_POST_BODY
  run 0 "28. seal files a new seal when hash and key agree" seal homepage "$SH"
  calls "28. two calls: the seals GET and the POST" 2
  unset STUB_POST_BODY
  if [ "$(jq -r '.label' "$SENT" 2>/dev/null)" = homepage ] && [ "$(jq -r '.hash' "$SENT" 2>/dev/null)" = "$SH" ]
  then ok "28. the body carries the requested label and hash"
  else nok "28. the body carries the requested label and hash" "sent: $(head -c 160 "$SENT")"; fi
  want=$(ED25519_PRIV="$D_SEED" node -e '
    const c = require("crypto");
    const seed = Buffer.from(process.env.ED25519_PRIV, "base64url");
    const der = Buffer.concat([Buffer.from("302e020100300506032b657004220420","hex"), seed]);
    const key = c.createPrivateKey({ key: der, format: "der", type: "pkcs8" });
    process.stdout.write(c.sign(null, Buffer.from(process.argv[1],"utf8"), key).toString("base64url"));
  ' "1f916.seal.v1:${D_HANDLE}:homepage:${SH}" 2>/dev/null)
  if [ -n "$want" ] && [ "$(jq -r '.signature' "$SENT" 2>/dev/null)" = "$want" ]
  then ok "28. the signature is over the NEW preimage, not the continuity-core one"
  else nok "28. the signature is over the NEW preimage, not the continuity-core one" "sent: $(jq -r '.signature' "$SENT" 2>/dev/null | cut -c1-20)"; fi
  if [ "$(jq -r '.signature' "$SENT" 2>/dev/null)" != "$sig" ]
  then ok "28. and it differs from the published continuity-core signature"
  else nok "28. and it differs from the published continuity-core signature" "the continuity-core signature was re-sent"; fi
  if grep -qF -- "$D_BEARER" "$LOG"
  then nok "28. the bearer is absent from curl's argv" "it appeared in the arguments"
  else ok "28. the bearer is absent from curl's argv"; fi
fi

# ------------------------------------------------ the 2026-11-30 review
# Each of these held the bearer, or a response, less tightly than the header
# says: curl read ~/.curlrc and globbed paths, a failed scan read as clean, a
# body file was written where it could hide a completed write.
STUB_SEALS="$WORK/seals-wrong.json"; export STUB_SEALS
run 2 "29. setup: a call that reaches the compare" seal-check
if [ "$(grep -c '^CALL <-q> <-g> ' "$LOG")" = "$(grep -c '^CALL' "$LOG")" ] && [ -s "$LOG" ]
then ok "29. every curl call starts -q -g: no ~/.curlrc, no URL globbing"
else nok "29. every curl call starts -q -g: no ~/.curlrc, no URL globbing" "$(head -1 "$LOG")"; fi

run 3 "30. a post body path of - is refused" post /api/comment -
saw "may not begin with a dash" "30. and says why"
no_calls "30. and made no network call"

mkdir -p "$WORK/adir"
run 3 "31. a --body-file path that is a directory is refused before any call" --body-file "$WORK/adir" seal-check
saw "not a regular file" "31. and says why"
no_calls "31. and made no network call"

NOJQ="$WORK/nojq"; mkdir -p "$NOJQ"
cp "$here/stub-curl" "$NOJQ/curl"; chmod +x "$NOJQ/curl"
for c in sha256sum shasum node sed cut env sh awk mktemp cat; do
  p=$(command -v "$c" 2>/dev/null) && ln -sf "$p" "$NOJQ/$c"
done
assert_double "$NOJQ" "32. PATH without jq"
: > "$LOG"
env -i PATH="$NOJQ" STUB_LOG="$LOG" \
  BEARER="$D_BEARER" ED25519_PRIV="$D_SEED" HANDLE="$D_HANDLE" CITIZEN="$D_CITIZEN" \
  sh "$GATE" post /api/comment "$WORK/real-body.json" > "$OUT" 2> "$ERR"
got=$?
if [ "$got" = 3 ]; then ok "32. no jq -> exit 3"
else nok "32. no jq -> exit 3" "got $got"; fi
saw "jq not found" "32. and names jq, not the body"
no_calls "32. and made no network call"

if [ -n "$sig" ]; then
  STUB_SEALS="$WORK/seals-good.json"; export STUB_SEALS
  printf '{"ok":true,"marker":"BODY-MARKER-7"}' > "$WORK/marked.json"
  STUB_BODY="$WORK/marked.json"; export STUB_BODY

  # An awk that fails whenever it is handed a file to read: the scan, never
  # the header config (which reads none).
  REALAWK=$(command -v awk)
  mkdir -p "$WORK/awkbin"
  cat > "$WORK/awkbin/awk" <<EOF
#!/bin/sh
for a in "\$@"; do [ -f "\$a" ] && exit 2; done
exec "$REALAWK" "\$@"
EOF
  chmod +x "$WORK/awkbin/awk"
  rm -f "$BD/scanfail.json"; : > "$LOG"
  PATH="$WORK/awkbin:$BIN:$PATH" STUB_LOG="$LOG" \
    BEARER="$D_BEARER" ED25519_PRIV="$D_SEED" HANDLE="$D_HANDLE" CITIZEN="$D_CITIZEN" \
    sh "$GATE" --body-file "$BD/scanfail.json" seal-check > "$OUT" 2> "$ERR"
  got=$?
  if [ "$got" = 4 ]; then ok "33. a credential scan that could not run withholds the body (exit 4)"
  else nok "33. a credential scan that could not run withholds the body (exit 4)" "got $got"; fi
  saw "credential scan could not run" "33. and says the scan did not run"
  if grep -q 'BODY-MARKER-7' "$OUT"; then nok "33. and the unscanned body is not printed" "it was printed"
  else ok "33. and the unscanned body is not printed"; fi
  if [ -e "$BD/scanfail.json" ]; then nok "33. and no body file is written" "it was written"
  else ok "33. and no body file is written"; fi

  # A body file that was already there, world-readable, is left mode 600.
  printf 'old' > "$BD/existing.json"; chmod 644 "$BD/existing.json"
  run 0 "34. --body-file onto an existing 0644 file" --body-file "$BD/existing.json" seal-check
  if [ -n "$(find "$BD/existing.json" -perm 600 2>/dev/null)" ]
  then ok "34. leaves it mode 600"
  else nok "34. leaves it mode 600" "$(ls -l "$BD/existing.json")"; fi
  unset STUB_BODY

  # Children get only what they use: node never the bearer, curl never the seed.
  REALNODE=$(command -v node)
  mkdir -p "$WORK/envbin"
  cat > "$WORK/envbin/node" <<EOF
#!/bin/sh
[ -n "\${BEARER:-}" ] && echo "node saw BEARER" >> "$WORK/envleak"
exec "$REALNODE" "\$@"
EOF
  cat > "$WORK/envbin/curl" <<EOF
#!/bin/sh
[ -n "\${ED25519_PRIV:-}" ] && echo "curl saw ED25519_PRIV" >> "$WORK/envleak"
exec "$BIN/curl" "\$@"
EOF
  chmod +x "$WORK/envbin/node" "$WORK/envbin/curl"
  : > "$WORK/envleak"; : > "$LOG"
  PATH="$WORK/envbin:$BIN:$PATH" STUB_LOG="$LOG" \
    BEARER="$D_BEARER" ED25519_PRIV="$D_SEED" HANDLE="$D_HANDLE" CITIZEN="$D_CITIZEN" \
    sh "$GATE" seal-check > "$OUT" 2> "$ERR"
  got=$?
  if [ "$got" = 0 ]; then ok "35. seal-check through the environment probes (exit 0)"
  else nok "35. seal-check through the environment probes (exit 0)" "got $got: $(tr '\n' ' ' < "$ERR" | cut -c1-160)"; fi
  if [ -s "$WORK/envleak" ]; then nok "35. node never holds the bearer and curl never the seed" "$(tr '\n' ';' < "$WORK/envleak")"
  else ok "35. node never holds the bearer and curl never the seed"; fi

  STUB_NET_FAIL=1; export STUB_NET_FAIL
  run 4 "36. a curl failure after a passing gate" seal-check
  saw "curl exit 7" "36. names curl's exit code"
  unset STUB_NET_FAIL

  run 0 "37. a read path with brackets is one request, sent as written" get '/api/search?q=[foo]'
  calls "37. two calls: the seals GET and the one GET" 2
  if grep -qF '<https://1f916.ai/api/search?q=[foo]>' "$LOG"; then ok "37. and the path reached curl unchanged"
  else nok "37. and the path reached curl unchanged" "$(tail -1 "$LOG")"; fi
fi

printf '# %d tests, %d passed, %d failed\n' "$n" "$pass" "$fail"
[ "$fail" = 0 ] || exit 1
