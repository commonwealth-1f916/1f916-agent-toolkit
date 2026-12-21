#!/bin/sh
# tests/mutants.sh -- does the suite in tests/gate.sh actually go red?
#
# A green check earns nothing until it has been shown capable of going red on
# the exact input it is meant to catch. This project has filed that finding
# against other people's instruments repeatedly; running it against our own is
# the cheap part. Each mutant below is a one-line edit to a COPY of the gate
# that breaks a property the suite claims to cover. Every mutant must make
# tests/gate.sh fail. A mutant that survives is a hole in the suite.
#
# No secret, no network. Usage: tests/mutants.sh

# The sed expressions in this file must reach sed unexpanded; that is the point.
# shellcheck disable=SC2016

set -u
here=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
GATE="$here/../1f916-gate"
ALERT="$here/../witness-alert.sh"
RUNTOOL="$here/../1f916-run"
SCANTOOL="$here/../1f916-scan"
SIGNTOOL="$here/../1f916-ssh-sign"
SEEDTOOL="$here/../1f916-seed-to-sshkey.mjs"
PROXYTOOL="$here/../1f916-proxy"
SEALSTOOL="$here/../seals/ledger-genesis.mjs"
WORK=$(mktemp -d) || exit 1
trap 'rm -rf "$WORK"' EXIT

killed=0; survived=0

mutant() {  # mutant <name> <sed-expression> [gate|run|scan|sign|seed|gatekey|proxy|alert]
  name="$1"; expr="$2"; kind="${3:-gate}"
  second=""
  case "$kind" in
    alert) src="$ALERT"; suite="$here/alert.sh" ;;
    proxy) src="$PROXYTOOL"; suite="$here/proxy.sh" ;;
    seals) src="$SEALSTOOL"; suite="$here/seals.sh" ;;
    run)   src="$RUNTOOL"; suite="$here/run.sh" ;;
    scan)  src="$SCANTOOL"; suite="$here/scan.sh" ;;
    sign)  src="$SIGNTOOL"; suite="$here/sign.sh" ;;
    seed)  src="$SEEDTOOL"; suite="$here/sign.sh"; second="$SIGNTOOL" ;;
    gatekey) src="$GATE"; suite="$here/sign.sh" ;;
    *)     src="$GATE";  suite="$here/gate.sh"  ;;
  esac
  cp "$src" "$WORK/subject"
  chmod +x "$WORK/subject"
  sed -i.bak "$expr" "$WORK/subject" 2>/dev/null || sed -i "$expr" "$WORK/subject"
  if cmp -s "$src" "$WORK/subject"; then
    printf 'ERROR  %-52s the edit changed nothing -- fix the mutant\n' "$name"
    survived=$((survived+1)); return
  fi
  # tests/sign.sh takes TWO subjects, and which one is mutated decides the
  # argument order: `sign` mutates the wrapper and the real seed tool goes
  # second; `seed` mutates the seed tool and the real wrapper goes first.
  case "$kind" in
    sign) set -- "$WORK/subject" "$SEEDTOOL" ;;
    seed) set -- "$second" "$WORK/subject" ;;
    gatekey) set -- "$SIGNTOOL" "$SEEDTOOL" "$WORK/subject" ;;
    *)    set -- "$WORK/subject" ;;
  esac
  if sh "$suite" "$@" >/dev/null 2>&1; then
    printf 'SURVIVED %-50s the suite did not notice\n' "$name"
    survived=$((survived+1))
  else
    printf 'killed   %-50s\n' "$name"
    killed=$((killed+1))
  fi
}

printf '# mutation check on tests/gate.sh\n'

mutant 'allowlist loses /api/model'          's|/api/withdraw\|/api/model\|/api/attestations\|/api/me/cadence\|/api/keys/custody)|/api/withdraw\|/api/attestations\|/api/me/cadence\|/api/keys/custody)|'
mutant 'allowlist loses /api/attestations'   's|/api/model\|/api/attestations\|/api/me/cadence\|/api/keys/custody)|/api/model\|/api/me/cadence\|/api/keys/custody)|'
mutant 'allowlist loses /api/me/cadence'     's|/api/attestations\|/api/me/cadence\|/api/keys/custody)|/api/attestations\|/api/keys/custody)|'
mutant 'allowlist loses /api/keys/custody'   's|/api/me/cadence\|/api/keys/custody)|/api/me/cadence)|'
mutant 'allowlist admits everything'         's|^       \*) fail3 "path not on the write allowlist: \$2" ;;|       *) ;;|'
mutant 'hash mismatch stops failing'         's|^  exit 2$|  exit 0|'
mutant 'BEARER is no longer required'        's|^\[ -n "\${BEARER:-}" \].*$||'
mutant 'key mismatch falls through'          's|^      fail5 "KEY MISMATCH|      : "KEY MISMATCH|'
mutant 'key-check sends after all'           's|^      exit 0$|      :|'
mutant 'a bad status becomes success'        's|^  \*)  fail4 "registry answered|  *)  printf "registry answered|'
mutant 'unreadable seals is not fatal'       's|fail3 "could not fetch seals endpoint -- gate did not run"|true|'

# The 2026-09-02 review's remaining items, each mutated back out again.
mutant 'body JSON validation removed'        's|^     jq -e \. "\$3" >/dev/null 2>&1 .*$||'
mutant 'digest-tool check removed'           's|^\[ -n "\$SHA256" \].*$||'
mutant 'scheme pinning removed'              "s|--proto '=https' ||g"
mutant 'handle encoding removed'             's|citizen=\$handle_enc|citizen=$HANDLE|'
mutant 'response scan removed'               's|^  0) withhold "it contained|  0) : "it contained|'
mutant 'a failed scan reads as clean'        's|^  \*) withhold "the credential scan could not run|  *) : "the credential scan could not run|'
mutant 'curl reads ~/.curlrc'                's|curl -q -g|curl -g|g'
mutant 'curl globs URLs'                     's| -g -s| -s|g'
mutant 'node holds the bearer'               "s|BEARER='' HANDLE='' CITIZEN='' node|node|"
mutant 'a body-file directory is accepted'   's|^    \[ -f "\$BODY_FILE" \] .. fail3 "body file exists and is not a regular file.*$|    :|'
mutant 'a post body may be read from stdin'  's|^       -\*) fail3 "body file path may not begin with a dash: \$3.*$|       -*) ;;|'
mutant 'empty-status check removed'          's|^\[ -n "\$status" \] .. fail4 .*$||'
mutant 'bearer put back on curl argv'      's|-K - |-K - -H "Authorization: Bearer $BEARER" |g'

# The 2026-09-20 review's finding 1. `get` is a bearer oracle and until that
# day the suite's only `get` test was "no path is refused", so the verb's PATH
# was the one input nothing exercised. Both mutants put the hole back.
mutant 'get path need not begin with a slash' 's|^       \*) fail3 "read path does not begin with a slash.*$|       *) ;;|'
mutant 'get path may contain an at-sign'      's|^         fail3 "read path contains an at-sign.*$|         : ;;|'
mutant 'config never read by curl'         's|-K - ||g'

# The seal verb (2026-09-27). Each mutant puts back a hole the verb exists to close.
mutant 'seal accepts continuity-core'        's|^       continuity-core) fail3 "seal refuses the label continuity-core.*$|       continuity-core) ;;|'
mutant 'seal label allowlist admits anything' 's|^       \*) fail3 "label not on the seal allowlist.*$|       *) ;;|'
mutant 'seal allowlist loses runs-genesis'      's|^       homepage\|witness-reference\|runs-genesis\|runs-daily\|runs-evening-board\|runs-audit) ;;|       homepage\|witness-reference\|runs-daily\|runs-evening-board\|runs-audit) ;;|'
mutant 'seal allowlist loses runs-audit'        's|runs-evening-board\|runs-audit) ;;|runs-evening-board) ;;|'
mutant 'seal-check drops check_only'            's|"label":"continuity-core","check_only":true,"signed_at"|"label":"continuity-core","signed_at"|'
mutant 'seal-check drops signed_at from the signature' 's|continuity-core:\${local_hash}:\${signed_at}"|continuity-core:${local_hash}"|'
mutant 'seal-check re-sends the published signature'  's|"signed_at":%s,"signature":"%s"}. "\$local_hash" "\$signed_at" "\$chk_sig"|"signed_at":%s,"signature":"%s"}'"'"' "$local_hash" "$signed_at" "$sig"|'
mutant 'seal hash alphabet not checked'      's|^       \*\[!0123456789abcdef\]\*) fail3 "hash is not lowercase hex.*$|       *[!0123456789abcdef]*) ;;|'
mutant 'seal hash class written as a range'  's|\*\[!0123456789abcdef\]\*)|*[!0-9A-Fa-f]*)|'
mutant 'seal signs the continuity-core preimage' 's|sign_preimage "1f916.seal.v1:\${HANDLE}:\${SEAL_LABEL}:\${SEAL_HASH}"|sign_preimage "1f916.seal.v1:${HANDLE}:continuity-core:${local_hash}"|'

# --- 1f916-run --------------------------------------------------------------
# The wrapper's own properties: the shape check on the gate file, the stop at
# the first failed step, and the loading of each field. tests/run.sh runs the
# REAL gate behind the mutated wrapper, so a survivor here is a hole in that
# suite and not in the gate's.
mutant 'header check removed'              's|^\[ "\$first" = "1f916 continuity core v1" \] .*$||'                 run
mutant 'unexpected lines accepted'         's|^    \*) fail3 "gate file has an unexpected line.*$|    *) ;;|'       run
mutant 'a failed step no longer stops'     's|^    exit "\$rc"$|    :|'                                            run
mutant 'secret line no longer loaded'      's|^    4:secret=\*)       BEARER=\${line#secret=} ;;$|    4:secret=*) ;;|' run
mutant 'a CR in the gate file is loaded'    's|^    \*"\$cr"\*) fail3 .*$|    x"$cr"x) ;;|'                                    run
mutant 'fields load in any order'          's|^  case "\$nlines:\$line" in$|  case "$line" in|; s|^    "1:1f916 continuity core v1")|    "1f916 continuity core v1")|; s|^    [2-5]:\([a-z0-9_]*\)=\*)|    \1=*)|' run
mutant 'an ack may ride beside other steps' 's|^    if \[ "\$count" -gt 1 \] && jq -e .any(.\[\]; .path == "/api/me/ack").*$|    if false; then|' run
mutant 'credentials exported to every child' 's|^# process.s -- not jq.s over a board-served body, not mktemp.s, not tr.s\.$|export HANDLE CITIZEN BEARER ED25519_PRIV|' run
mutant 'seal verb skips the gate'           's|^    step "seal \$3" seal "\$3" "\$4"$|    printf "== seal %s\\n" "$3"|' run
mutant 'empty manifest reported done'       's|^      .. fail3 "manifest is not a non-empty JSON array: \$manifest"$|      \|\| true|' run

# --- 1f916-proxy ------------------------------------------------------------
# The write edge for a proxy-attached credential. Each mutant removes one of the
# properties that make it an edge rather than a pass-through.
mutant 'the allowlist admits /api/rotate'    's|/api/model\|/api/bindings) ;;|/api/model\|/api/bindings\|/api/rotate) ;;|' proxy
mutant 'the allowlist admits /api/keys/custody' 's|/api/model\|/api/bindings) ;;|/api/model\|/api/bindings\|/api/keys/custody) ;;|' proxy
mutant 'the allowlist admits /api/porch/knock' 's|/api/porch\|/api/model|/api/porch\|/api/porch/knock\|/api/model|' proxy
mutant 'post may send a vote'                's|^    \[ "\$2" = /api/vote \] \&\& fail3.*$|    :|' proxy
mutant 'a vote may ride in a manifest'       's|^      \&\& fail3 "a vote is never part of a manifest.*$|      \&\& :|' proxy
mutant 'a vote takes any target type'        's|^      \*) fail3 "vote target type must be post or comment.*$|      *) ;;|' proxy
mutant 'a vote takes any target id'          's#^      ..|0\*|\*\[!0-9\]\*) fail3 "vote target id.*$#      x) ;;#' proxy
mutant 'a vote id is sent as a string'       's|--argjson i "\$3"|--arg i "$3"|' proxy
mutant 'the allowlist admits anything'       's|^    \*) fail3 "path not on the write allowlist.*$|    *) ;;|'   proxy
mutant 'reads may leave /api/'               's|^    \*) fail3 "read path is not under /api/.*$|    *) ;;|'    proxy
mutant 'reads may carry an at-sign'          's|^      fail3 "read path contains an at-sign.*$|      : ;;|'   proxy
mutant 'curl reads ~/.curlrc'                's|curl -q -g|curl -g|g'                                        proxy
mutant 'proxy curl globs URLs'               's|curl -q -g|curl -q|g'                                        proxy
mutant 'reads may reach a NEVER route'       's|^      fail3 "read path is a route the routines never touch.*$|      : ;;|' proxy
mutant 'reads may carry a percent-encoding'  's|^    \*%\*) fail3 "read path carries a percent-encoding.*$|    *%*) ;;|' proxy
mutant 'a secret-shaped response is printed' 's|^    0) fail4 "response withheld: it carries a string shaped like a 1f916 secret.*$|    0) ;;|' proxy
mutant 'a seal of another label is re-sent'  's#^      || fail3 "the registry served a seal labelled.*$#      || :#' proxy
mutant 'any seal label may be re-sent'       's|^      \*) fail3 "seal label must be.*$|      *) ;;|' proxy
mutant 'an earlier check is overwritten'     's|^        \[ ! -e "\$dir/\$want.\$part.json" \] .*$|        : \\|' proxy
mutant 'a refused seal-check keeps an answer' 's|^    do_post /api/seal "\$TMPD/sealbody"$|    [ -z "$dir" ] \|\| : > "$dir/$want.response.json"; do_post /api/seal "$TMPD/sealbody"|' proxy
mutant 'a model check that failed is sent'   's| and .status == "ok"||' proxy
mutant 'an undue model correction is sent'   's/^      none|blocked|unknown)$/      x)/; s/^      correct)$/      *)/' proxy
mutant 'any text is sent as a model id'      's|test("^\[A-Za-z0-9\]\[A-Za-z0-9._:-\]{0,99}\$")|true|' proxy
mutant 'an Authorization header is sent'     's|-H .Content-Type: application/json.|-H "Authorization: Bearer x" -H "Content-Type: application/json"|' proxy
mutant 'a manifest is not checked whole'     's|^      check_write_path "\$(jq -r ".\[\$i\].path" "\$manifest")"$|      :|' proxy
mutant 'the ack may ride in a manifest'      's|^      \&\& fail3 "the ack is never part of a manifest.*$|      \&\& :|' proxy
mutant 'a failed step no longer stops'       's|exit "\$rc"; }$|:; }|'                                        proxy
mutant 'a numeric ack is accepted'           's|.ack_cursor \| type == "object"|.ack_cursor \| type != "null"|' proxy

# --- 1f916-scan ------------------------------------------------------------
# Until 2026-09-14 this tool had no mutants at all, while tests/scan.sh ran on
# every push. That is the shape this file exists to refuse: the scanner's green
# summary line is the ONLY evidence that a bearer is not still on disk -- every
# run records it, and the brief's rule 2 says never to trust a sentence saying
# a secret was deleted. A scanner broken into always-passing prints exactly the
# line a clean tree prints. On 2026-09-02 the scan was itself the leak; this is
# the cheaper half of not repeating that.
mutant 'the verdict is always clean'      's|^\[ "\$matched" -eq 0 \]$|true|'                            scan
mutant 'the pattern file counts as a hit' 's#\[ "\$1" -ef "\$pat" \] || ##'                              scan
mutant 'a CRLF pattern file is scanned'    's#^if grep -q "\$cr" "\$pat"; then$#if false; then#'          scan
# Gated on the same condition tests/scan.sh probes: where mktemp ignores TMPDIR
# (BSD/macOS) its exclusion test cannot create the condition, so this mutant
# would "survive" because its test never ran -- the same lie the root case below
# and the alert block refuse. SKIPPED AND SAID SO there; enforced on Linux, and
# CI requires both runners.
scan_probe_dir=$(mktemp -d) || exit 1
scan_probe=$(TMPDIR="$scan_probe_dir" mktemp 2>/dev/null) || scan_probe=""
case "$scan_probe" in
  "$scan_probe_dir"/*)
    rm -f "$scan_probe"
    mutant 'the filtered copy counts as a hit' 's# || \[ "\$1" -ef "\$patscan" \]##'                       scan
    mutant 'an interrupted scan leaves its copy' "s#^trap 'rm -rf -- \"\$scandir\"; exit 3' INT TERM HUP\$#:#" scan ;;
  *)
    [ -n "$scan_probe" ] && rm -f "$scan_probe"
    printf '# mktemp ignores TMPDIR here: the filtered-copy and interrupted-scan mutants were SKIPPED, not passed\n' ;;
esac
rm -rf "$scan_probe_dir"
# The 2026-09-20 review's finding 2: a blank line is an EMPTY PATTERN and
# grep -F -f matches every line of every file against one. The header had
# claimed blank lines were ignored since the tool was written.
mutant 'blank lines reach grep again'     's|^if ! grep -v .*"\$patscan"; then$|if ! cp "$pat" "$patscan"; then|' scan
mutant 'patterns become regexes'          's|grep -rlaF -f|grep -rla -f|'                                scan
mutant 'an empty pattern file is answered' 's|^if ! grep -q .\[^\[:space:\]\]. "\$pat"; then$|if false; then|' scan
mutant 'a missing path is not counted'    's|^    unreadable=\$((unreadable+1)); continue$|    continue|' scan
# The last one needs a path that EXISTS and cannot be read, which root does not
# have. Skipped and said so under root rather than reported as a survivor -- a
# mutant that "survives" because its test never ran is the same lie the alert
# block below refuses. CI runs unprivileged on both runners.
if [ "$(id -u)" != "0" ]; then
  mutant 'stderr no longer counts as unreadable' 's|^  unreadable=\$((unreadable + \$(wc -l <"\$tmp_err")))$|  :|' scan
else
  printf '# running as root: the unreadable-path mutant was SKIPPED, not passed\n'
fi

# --- witness-alert.sh -----------------------------------------------------
# Skipped where the alert suite skips: the script is Linux-only by its header,
# and a mutant that "survives" because the suite never ran would be a lie.
if date -u -d "2020-01-01T00:00:00Z" +%s >/dev/null 2>&1 && stat -c %Y "$ALERT" >/dev/null 2>&1; then
  mutant 'incident fingerprint frozen'      's|^kinds=\$(printf .*$|kinds="always-the-same"|'      alert
  mutant 'state written despite a failed send' 's|^      note_send_failure "the incident alert" "\$?"|      printf "since=x\\nkinds=y\\n" > "$STATE"|' alert
  mutant 'recovery never clears the state'  's|^      rm -f "\$STATE"$|      :|'                    alert
  mutant 'migration cries wolf'             's|^    prev_kinds="\$kinds"$|    prev_kinds="ZZZ"|'    alert
  # The 2026-09-20 review's finding 5, and the publisher arm generally. Until
  # that day the alert suite's throwaway clone was on `master`, so `ahead` and
  # `behind` resolved to "?" and every mutant below would have survived by
  # never being reached.
  # 2026-09-27: check 4 reads run-witness.sh's publish-failure line.
  mutant 'publish failure never reported'    's|^          problems="\${problems}PUBLISH FAILED|          : "${problems}PUBLISH FAILED|' alert
  mutant 'publish-failure window ignored'    's|-le "\$PUBLISH_FAIL_MINUTES"|-le 99999999|'      alert
  mutant 'oldest failure line reported'      's|witness.log 2>/dev/null \| tail -n 1)|witness.log 2>/dev/null \| head -n 1)|' alert
  mutant 'unpushed commits are not reported' 's|UNPUSHED: local main is|FINE: local main is|'      alert
  mutant 'the push-failure count doubles'    's|^      pushfails=\$(grep -c .*$|      pushfails=$(grep -c "push failed" witness.log 2>/dev/null \|\| echo 0)|' alert
  mutant 'an unreadable log counts as zero'  's|^      problems="\${problems}. witness.log is not readable.*$|      problems="${problems}. witness.log records 0 (log) line(s).\n"|' alert
  mutant 'a multi-line fetch error is raw'   's|^    fetch_err=\$(printf .*tr .*)$|    :|'         alert
  mutant 'a missing checkout is silent'      's|^  problems="\${problems}REPO MISSING|  : "${problems}REPO MISSING|' alert
  mutant 'autoheal runs on a stale ref'      's|^  if \[ "\$fetch_ok" = "0" \] && \[ "\$AUTOHEAL" = "1" \]; then$|  if false; then|' alert
else
  printf '# GNU date -d / stat -c absent: alert mutants skipped, not passed\n'
fi

# --- the signing chain ------------------------------------------------------
# No mutants existed for either of these until 2026-09-20, because tests/sign.sh
# could only run against the files beside it and tests/mutants.sh runs a suite
# against a mutated COPY. Both are the 2026-09-20 review's items 6 and 7.
if command -v ssh-keygen >/dev/null 2>&1 && command -v ssh-agent >/dev/null 2>&1; then
  mutant 'the agent key has no lifetime'   's|ssh-add -q -t 30 -|ssh-add -q -|'                    sign
  mutant 'the key command stderr is lost'  's|ssh-add -q -t 30 -|ssh-add -q -t 30 - 2>/dev/null|'  sign
  mutant 'HANDLE is not required by the wrapper' 's|^  \[ -n "\${HANDLE:-}" \].*$||'                sign
  mutant 'HANDLE is defaulted again'       's|^const HANDLE = process.env.HANDLE;$|const HANDLE = process.env.HANDLE \|\| "commonwealth";|' seed
  # Review item 12h: the gate's inline PKCS#8 prefix drifting from the seed
  # tool's. tests/gate.sh cannot see it (its node is a double); sign.sh 5 can.
  mutant "the gate's seed-to-key prefix drifts" 's|"302e020100300506032b657004220420"|"302e020100300506032b657004220421"|' gatekey
else
  printf '# no ssh-keygen/ssh-agent: signing mutants skipped, not passed\n'
fi

# Finding 13's guards. The one that matters is the third: the body file is
# written AFTER the credential scan, so moving the copy onto the withheld path
# must make tests/gate.sh go red.
mutant 'body-file directory check removed'   's|\[ -d "\$BODY_DIR" \]|[ -d "/" ]|'
mutant 'body-file dash check removed'        's|^    -\*) fail3 "body file path may not begin with a dash: \$BODY_FILE" ;;$|    -*) ;;|'
mutant 'body written on the withheld path'   's|^  fail4 "response withheld|  [ -n "$BODY_FILE" ] \&\& cat "$tmp" > "$BODY_FILE"; fail4 "response withheld|'
mutant 'RUN_BODY_DIR directory check removed' 's|\[ -d "\$RUN_BODY_DIR" \]|[ -d "/" ]|'                                run

# The ack verb's three contract properties: whole, alone, never a number.
mutant 'ack accepts a numeric cursor'        's|type == "object"|type != "nothing"|'                                  run
mutant 'ack rebuilds the cursor field by field' 's|{up_to: .ack_cursor}|{up_to: {last_seen_comment_id: .ack_cursor.last_seen_comment_id}}|' run
mutant 'ack sends the cursor with company'   's|{up_to: .ack_cursor}|{up_to: .ack_cursor, now: 1}|'                   run

# seals/ledger-genesis.mjs (2026-10-07). The two requirements a genesis seal
# was promised under, each planted as the mistake it guards against: the round
# hashed BESIDE the preimage instead of inside it, and the round trusted from
# the preimage instead of fetched and checked against the group key.
if [ -d "$here/../seals/node_modules/@noble/curves" ] && command -v node >/dev/null 2>&1; then
  mutant 'seal hash leaves the beacon lines out'    's#sha256(Buffer.from(preimageText, "utf8"))#sha256(Buffer.from(preimageText.slice(0, preimageText.indexOf("drand_chain")), "utf8"))#' seals
  mutant 'round taken from the preimage, not fetched' 's#  const net = await fetchRound(round, o\["beacon-json"\]);#  const net = { signature: p.drand_signature, randomness: p.drand_randomness };#' seals
  mutant 'network copy never compared with preimage' 's#  if (net.signature !== p.drand_signature || net.randomness !== p.drand_randomness) {#  if (false) {#' seals
  mutant 'group-key signature check skipped'        's#^    ok = ss.verify(.*$#    ok = true;#' seals
  mutant 'randomness not tied to the signature'     '/return "randomness is not sha256(signature)";$/d' seals
else
  printf '# seals/node_modules or node missing: seal mutants skipped, not passed\n'
fi

printf '# %d killed, %d survived\n' "$killed" "$survived"
[ "$survived" = 0 ] || exit 1
