#!/usr/bin/env bash
# Experimental clean installation on a separate, stock UTR only.
set -Eeuo pipefail
# Requires Bash, OpenSSH, Python 3, curl and OpenSSL; no compiler.
TARGET=${UTR_TARGET:-utr}
[[ "$TARGET" =~ ^[a-zA-Z0-9_][a-zA-Z0-9_.@-]*$ ]] || { echo "Invalid SSH target" >&2; exit 2; }
for cmd in ssh scp python3 curl openssl gzip cmp; do command -v "$cmd" >/dev/null || { echo "Missing dependency: $cmd" >&2; exit 2; }; done
umask 077
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tools/storage-budget.sh"
MODE=${1:-help}; B=/etc/persistent/utr-enhanced
r(){ ssh -T -o BatchMode=yes -o ConnectTimeout=5 "$TARGET" "$@"; }
S=$(mktemp -d); trap 'rm -rf "$S"' EXIT
SNAP_BEFORE=
SNAP_AFTER=
fail(){ echo "$*" >&2; exit 1; }
# Used only on the failure path of a removal whose service was already stopped.
RESTART='restart(){
 if [ -f /etc/persistent/utr-enhanced/service.sh.disabled ]; then
  mv /etc/persistent/utr-enhanced/service.sh.disabled /etc/persistent/utr-enhanced/service.sh
 fi
 if [ -x /etc/persistent/utr-enhanced/service.sh ]; then
  nohup /etc/persistent/utr-enhanced/service.sh >/tmp/utr-enhanced.log 2>&1 </dev/null &
 fi
}'
preflight(){
 FIRMWARE=$(r 'cat /etc/version') || fail 'Could not read /etc/version'
 if [[ "$MODE" == persist123 || "$MODE" == uninstall123 ]]; then
   [[ "$FIRMWARE" == BZ.6.6.123 ]] || fail "Qualification requires exact BZ.6.6.123"
 fi
 case "$FIRMWARE" in
  BZ.6.6.118) ;;
  BZ.6.6.123)
   [[ ${UTR_EXPERIMENTAL_6_6_123:-} == 1 ]] || fail 'BZ.6.6.123 requires UTR_EXPERIMENTAL_6_6_123=1'
   [[ "$MODE" != commit ]] || fail 'Flash commit is disabled on experimental BZ.6.6.123'
   r 'test ! -e /tmp/utr123-operation' || fail 'Qualification in progress or interrupted. Inspect the private backup and router state.'
   if [[ "$MODE" != remove ]]; then
    r 'set -e
      test -x /lib/ld-musl-arm.so.1
      test -r /usr/lib/libssl.so.1.1
      for cmd in ip6tables netstat flock curl ethtool iwpriv; do command -v "$cmd" >/dev/null; done
      iptables -S INPUT >/dev/null
      ip6tables -S INPUT >/dev/null
      netstat -lnt >/dev/null' || fail 'Experimental runtime prerequisites failed (ARM loader, libssl.so.1.1, stock commands or firewall inspection)'
   fi;;
  *) fail 'Unsupported firmware. Expected BZ.6.6.118 or experimental BZ.6.6.123';;
 esac
 r 'set -e; test "$(id -u)" = 0; grep -Eq "^mtd10: 00100000 00010000 \"cfg\"$" /proc/mtd; ip -4 addr show dev br-lan | grep -q "192.168.29.1/24"; test -x /usr/etc/utr_api.sh; test -c /dev/fb0; command -v cmp >/dev/null; command -v gzip >/dev/null; command -v cfgmtd >/dev/null; command -v iptables >/dev/null; command -v nohup >/dev/null' || fail 'Stock preflight failed: need root, the cfg partition, 192.168.29.1/24 on br-lan, and the stock tools'
}
owned(){ r 'test -f /etc/persistent/utr-enhanced/stock90-owner && test "$(cat /etc/persistent/utr-enhanced/stock90-owner)" = utr-stock-candidate-1' || fail 'Refusing to modify an installation this stock installer does not own'; }
# Keep the mutex inode for the entire boot, including after journal cleanup.
journal123(){
 r "umask 077; exec 7>>/var/run/utr123-operation.lock && flock -n 7 && $1"
}
lock_trial123(){
 if [[ "$FIRMWARE" == BZ.6.6.123 ]]; then
   trial_owner=$(openssl rand -hex 16)
   [[ $trial_owner =~ ^[0-9a-f]{32}$ ]] || fail 'Could not identify temporary operation'
   journal123 "mkdir /tmp/utr123-operation && mkdir /tmp/utr123-operation/$trial_owner" || fail 'Concurrent or interrupted installer operation'
   trap 'journal123 "rmdir /tmp/utr123-operation/$trial_owner && rmdir /tmp/utr123-operation" || true; rm -rf "$S"' EXIT
 fi
}
stock_display(){
 if r 'pidof utr40-render utr40-guard utr94-boot >/dev/null'; then
   owned || fail 'Custom display active on an unowned installation; refusing to modify it'
   r "${1:+cd '$1' || exit 1; }touch /tmp/utr94-boot-once && : > /tmp/utr40-display.stop" || fail 'LCD handoff refused'
 fi
 for ((i=0;i<30;i++)); do
   if r 'for n in lcm-display ulcmd; do p=$(pidof "$n"); [ -n "$p" ] || exit 1; for i in $p; do grep -Eq "^State:[[:space:]]+[RSDI]" /proc/$i/status || exit 1; done; done; ! pidof utr40-render utr40-guard utr94-boot >/dev/null'; then return 0; fi
   sleep 2
 done
 fail 'Native LCD recovery not verified'
}
firewall_checks123(){
 cat <<'FIREWALL'
# Compare every chain rule and every jump/goto reference in the filter table.
chain_rules(){
 if [ "$1" = UTR_V05 ]; then
   echo "-A UTR_V05 -s 192.168.29.0/24 -i br-lan -j ACCEPT"
   echo "-A UTR_V05 -j DROP"
 else
   for interface in lo br-lan; do echo "-A UTR_RC3 -i $interface -j RETURN"; done
   for port in 22 8080 8443; do echo "-A UTR_RC3 -p tcp -m tcp --dport $port -j DROP"; done
 fi
}
jump(){
 case "$1" in
   UTR_V05) echo "-A INPUT -p tcp -m tcp --dport 8443 -j UTR_V05";;
   UTR_RC3) echo "-A INPUT -j UTR_RC3";;
 esac
}
check_chain(){
 rules=$(printf '%s\n' "$table" | awk -v c="$1" '$2==c && ($1=="-N" || $1=="-A")')
 refs=$(printf '%s\n' "$table" | awk -v c="$1" '{for(i=1;i<NF;i++) if(($i=="-j" || $i=="-g") && $(i+1)==c) print}')
 [ "$rules" = "$(echo "-N $1"; chain_rules "$1")" ] && [ "$refs" = "$(jump "$1")" ]
}
check_firewall(){
 table=$(iptables -S) || return 1
 first_two=$(printf '%s\n' "$table" | awk '$1=="-A" && $2=="INPUT" && ++n<=2')
 [ "$first_two" = "$(jump UTR_RC3; jump UTR_V05)" ] || return 1
 check_chain UTR_V05 && check_chain UTR_RC3 || return 1
 table=$(ip6tables -S) || return 1
 check_chain UTR_RC3
}
FIREWALL
}
stop_owned(){
 if [[ "$MODE" == uninstall123 ]]; then
   r "cd '${1:?missing qualification directory}' || exit 1
$(firewall_checks123)
$(cat <<'STRICT_STOP'
set -eu
B=/etc/persistent/utr-enhanced
P=/var/run/utr-enhanced.pid
test "$(cat "$B/stock90-owner")" = utr-stock-candidate-1

remove_chain(){
 table=$("$1" -S)
 check_chain "$2"
 # Exact deletions preserve any foreign rule inserted after inspection.
 { jump "$2"; chain_rules "$2"; } | while read -r op rule; do
   [ "$op" = -A ] || exit 1
   "$1" -D $rule || exit 1
 done
 "$1" -X "$2"
}
listener_pid(){
 listing=$(netstat -lntp) || return 1
 pid=$(printf '%s\n' "$listing" | awk -v addr="$1" -v port="${1##*:}" '
   $4 ~ (":" port "$") {
     if ($4 != addr || $6 != "LISTEN" || $7 !~ /^[1-9][0-9]*\//) exit 1
     split($7,a,"/"); pid=a[1]; n++
   }
   END {if(n!=1) exit 1; print pid}') || return 1
 [ "$(readlink "/proc/$pid/exe")" = "$2" ] || return 1
 echo "$pid"
}
web_pid(){ listener_pid 127.0.0.1:8080 /tmp/utr-web; }
gateway_pid(){ listener_pid 192.168.29.1:8443 "$B/v05/utr-gateway-lan"; }
exec 9>>/tmp/utr93-guard.lock
flock -n 9
check_firewall
web=$(web_pid)
gateway=$(gateway_pid)
watchdog_pid(){
 if [ -e "$P" ]; then
  p=$(cat "$P") || return 1
  case "$p" in ""|0*|*[!0-9]*) exit 1;; esac
  [ "/proc/$p/exe" -ef /bin/sh ] || return 1
  [ "/proc/$p/fd/8" -ef /var/run/utr-enhanced.lock ] || return 1
  printf "%s\000" /bin/sh "$B/service.sh" | cmp -s - "/proc/$p/cmdline" || return 1
  echo "$p"
 fi
}
watchdog=$(watchdog_pid)
exec 8>>/var/run/utr-enhanced.lock
if [ -z "$watchdog" ]; then flock -n 8; fi
mv "$B/service.sh" "$B/service.sh.disabled"
current=$(watchdog_pid)
[ "$current" = "$watchdog" ]
if [ -n "$watchdog" ]; then kill "$watchdog"; fi
sleep 7
[ "$(web_pid)" = "$web" ]
[ "$(gateway_pid)" = "$gateway" ]
kill "$gateway"
[ "$(web_pid)" = "$web" ]
kill "$web"
retries=5
until flock -n 8; do
 [ "$retries" -gt 0 ] || exit 1
 retries=$((retries - 1))
 sleep 1
done
retries=5
while :; do
 listeners=$(netstat -lnt) || exit 1
 bound=$(printf '%s\n' "$listeners" | awk '$4 ~ /:(8443|8080)$/ {print $4}') || exit 1
 [ -n "$bound" ] || break
 [ "$retries" -gt 0 ] || exit 1
 retries=$((retries - 1))
 sleep 1
done
check_firewall
remove_chain iptables UTR_V05
remove_chain iptables UTR_RC3
remove_chain ip6tables UTR_RC3
rm -f "$P"
STRICT_STOP
)" || fail 'Could not stop the owned service'
   return
 fi
 r 'set -e; B=/etc/persistent/utr-enhanced; test "$(cat "$B/stock90-owner")" = utr-stock-candidate-1; if [ -x "$B/service.sh" ]; then mv "$B/service.sh" "$B/service.sh.disabled"; fi; P=/var/run/utr-enhanced.pid; if [ -r "$P" ]; then p=$(cat "$P"); case "$p" in ""|*[!0-9]*) exit 1;; esac; if [ -r /proc/$p/cmdline ] && tr "\000" " " < /proc/$p/cmdline | grep -Fq /etc/persistent/utr-enhanced/service.sh; then kill "$p"; fi; fi; sleep 7
 if grep -q UTR_RC3_GUARD_BEGIN "$B/v05/health09.sh"; then /bin/sh "$B/v05/health09.sh" --guard-remove; fi; killall utr-web utr-gateway-lan 2>/dev/null || true; rm -f "$P"; while iptables -C INPUT -p tcp --dport 8443 -j UTR_V05 2>/dev/null; do iptables -D INPUT -p tcp --dport 8443 -j UTR_V05; done; if iptables -L UTR_V05 -n >/dev/null 2>&1; then iptables -F UTR_V05; iptables -X UTR_V05; fi' || fail 'Could not stop the owned service'
}
sizecheck(){
  local n
  n=$(r 'set -e; umask 077; T=$(mktemp /tmp/utr90-size.XXXXXX); trap '\''rm -f "$T"'\'' EXIT; tar -czf "$T" -C /etc persistent; n=$(wc -c < "$T"); c=$(wc -c < /tmp/system.cfg); rm -f "$T"; echo $((n+c))') || fail 'Could not measure persistent storage before flash was written'
  storage_fits "$n" 'before flash was written' || fail 'Storage budget check failed before flash was written'
}
host_sha256(){
 if command -v sha256sum >/dev/null; then sha256sum "$@"
 else shasum -a 256 "$@"; fi
}
stage_snapshots(){
 local pair
 pair=$(r 'umask 077; b=$(mktemp /tmp/utr90-before.XXXXXX); a=$(mktemp /tmp/utr90-after.XXXXXX); printf "%s %s\n" "$b" "$a"') || fail 'Could not create flash snapshot files on the router'
 pair=${pair//$'\r'/}
 pair=${pair//$'\n'/}
 SNAP_BEFORE=${pair%% *}
 SNAP_AFTER=${pair#* }
 [[ "$SNAP_BEFORE" =~ ^/tmp/utr90-before\.[A-Za-z0-9]+$ ]] || fail 'Unexpected before snapshot path'
 [[ "$SNAP_AFTER" =~ ^/tmp/utr90-after\.[A-Za-z0-9]+$ ]] || fail 'Unexpected after snapshot path'
 scp -q -O "$S/before" "$TARGET:$SNAP_BEFORE"
 scp -q -O "$S/after" "$TARGET:$SNAP_AFTER"
}
verify_web(){
 scp -q -O "$TARGET:$B/v05/utr.crt" "$S/cert"
 local url=https://192.168.29.1:8443
 local opts=(--silent --show-error --max-time 30 --cacert "$S/cert")
 local ready=0 result code page
 for ((i=0;i<30;i++)); do
   if [[ $(curl "${opts[@]}" --connect-timeout 3 --max-time 5 -o /dev/null -w '%{http_code}' "$url/" 2>/dev/null) == 303 ]]; then ready=1; break; fi
   sleep 2
 done
 ((ready)) || fail "Certificate-verified HTTPS did not become ready"
 # auth-token is a p2$ verifier after the gateway reads a legacy bearer.
 # It is not a Basic credential. The dashboard page is fetched on the router
 # from 127.0.0.1:8080 with X-UTR-Auth. auth-secret is not copied here and is
 # not sent to the LAN listener. The secret file and the page are removed on
 # failure; the secret file is removed on success before the page is copied.
 result=$(r 'set -euo pipefail
umask 077
B=/etc/persistent/utr-enhanced/v05
cfg=$(mktemp /tmp/utr90-loop.XXXXXX)
page=$(mktemp /tmp/utr90-page.XXXXXX)
cleanup(){
 rc=$?
 rm -f "$cfg"
 if [ "$rc" -ne 0 ]; then rm -f "$page"; fi
}
trap cleanup EXIT
cat "$B/auth-secret" | grep -Eq "^[0-9a-f]{40,100}$"
printf "header = \"X-UTR-Auth: " > "$cfg"
cat "$B/auth-secret" >> "$cfg"
printf "\"\n" >> "$cfg"
chmod 600 "$cfg"
code=$(curl --silent --show-error --max-time 30 -K "$cfg" -o "$page" -w "%{http_code}" http://127.0.0.1:8080/)
printf "%s %s\n" "$code" "$page"
test "$code" = 200
') || fail 'Loopback dashboard authentication failed'
 result=${result//$'\r'/}
 result=${result//$'\n'/}
 code=${result%% *}
 page=${result#* }
 [[ "$code" == 200 ]] || fail 'Loopback dashboard authentication failed'
 [[ "$page" =~ ^/tmp/utr90-page\.[A-Za-z0-9]+$ ]] || fail 'Unexpected dashboard page path'
 scp -q -O "$TARGET:$page" "$S/page" || { r "rm -f '$page'" || true; fail 'Could not copy the dashboard page'; }
 r "rm -f '$page'" || fail 'Could not remove the dashboard page from the router'
 grep -q '0.9 Beta 4' "$S/page"
 r 'netstat -lnt | grep -q "192.168.29.1:8443" && netstat -lnt | grep -q "127.0.0.1:8080"' || fail 'Application listeners are not both bound'
 echo 'PASS certificate-verified HTTPS, loopback dashboard, and listener bindings'
}
case "$MODE" in
 check) preflight; r 'test ! -e /etc/persistent/utr-enhanced && ! iptables -L UTR_V05 -n >/dev/null 2>&1 && ! iptables -L UTR_RC3 -n >/dev/null 2>&1 && ! ip6tables -L UTR_RC3 -n >/dev/null 2>&1 && ! netstat -lnt | grep -Eq ":(8443|8080)[[:space:]]" && ! grep -Fq /etc/persistent/utr-enhanced /tmp/system.cfg && { [ ! -f /etc/persistent/profile ] || ! grep -Fq /etc/persistent/utr-enhanced /etc/persistent/profile; }' || fail 'Stock check failed: an application directory, listener, UTR firewall chain, or persistent reference is already present'; echo 'PASS stock preflight';;
 trial)
  preflight
  [[ $# == 3 && $3 == --confirm-stock ]] || fail 'Usage: stock90.sh trial RUNTIME_DIRECTORY --confirm-stock'
  "$0" check
  lock_trial123
  stock_display
  D=$(python3 -c 'import pathlib,sys; print(pathlib.Path(sys.argv[1]).resolve(strict=True))' "$2"); [[ -d "$D/v05" ]] || fail 'Missing runtime bundle'
  # Exactly the allowlisted files; no tar extraction from untrusted archive.
  files=(utr-web.gz utr-gateway-lan status.sh action.sh apply.sh health09.sh scan11.sh recovery11.sh connect20.sh scan20.sh display30.sh tools30.sh)
  mkdir "$S/v05"
  for f in "${files[@]}"; do [[ -f "$D/v05/$f" && ! -L "$D/v05/$f" ]] || fail "Missing $f"; cp "$D/v05/$f" "$S/v05/"; done
  [[ -f "$D/v05/lcd-recover40.sh" && ! -L "$D/v05/lcd-recover40.sh" ]] || fail 'Missing lcd-recover40.sh'
  cp "$D/v05/lcd-recover40.sh" "$S/v05/"
  [[ -f "$D/service.sh" && ! -L "$D/service.sh" ]] || fail 'Missing service'; cp "$D/service.sh" "$S/"
  # Compare against manifest without executing arbitrary manifest paths.
  (cd "$S" && python3 "$ROOT/tools/runtime-manifest.py") > "$S/calculated"
  cmp -s "$S/calculated" "$D/SHA256SUMS" || fail 'Manifest mismatch'
  # Older bundles can carry a valid manifest but still allow flash saves or
  # reconcile native SSH keys. Require this checkout's reviewed trial scripts.
  if [[ "$FIRMWARE" == BZ.6.6.123 ]]; then
    for script in "$S/service.sh" "$S/v05/"*.sh; do
      expected="$ROOT/src/runtime/${script##*/}"
      if [[ ${script##*/} == lcd-recover40.sh ]]; then expected="$ROOT/web/lcd-recover40.sh"; fi
      cmp -s "$script" "$expected" || fail "Experimental trial requires same-checkout script: ${script##*/}"
    done
  fi
  gzip -t "$S/v05/utr-web.gz"; for f in "$S/service.sh" "$S/v05/"*.sh; do sh -n "$f"; done
  # Preserve current radio and GRO state; never copy developer settings.
  r 'set -e; for pair in "ath0 hide24" "ath1 hide5"; do set -- $pair; v=$(iwpriv "$1" get_hide_ssid | sed -n "s/.*get_hide_ssid:[[:space:]]*\([01]\).*/\1/p"); case "$v" in 0|1) echo "$2=$v";; *) exit 1;; esac; done; for pair in "eth0 gro0" "eth1 gro1"; do set -- $pair; v=$(ethtool -k "$1" | awk '\''$1=="generic-receive-offload:" {print $2}'\''); case "$v" in on) echo "$2=1";; off) echo "$2=0";; *) exit 1;; esac; done; echo recovery=0' > "$S/v05/settings" || fail 'Could not read the current radio and GRO state'
  openssl rand -hex 24 > "$S/password"
  printf 'admin:%s' "$(cat "$S/password")" | openssl base64 -A > "$S/v05/auth-token"
  openssl req -x509 -newkey rsa:2048 -nodes -days 365 -subj '/CN=UTR Enhanced Local' -addext 'subjectAltName=IP:192.168.29.1' -keyout "$S/v05/utr.key" -out "$S/v05/utr.crt" >/dev/null 2>&1
  printf 'utr-stock-candidate-1\n' > "$S/stock90-owner"
  OUT="$HOME/utr-private-backups/stock90-$(date +%Y%m%d-%H%M%S)-$$"; mkdir -p "$OUT"; chmod 700 "$OUT"
  r 'cat /tmp/system.cfg' > "$OUT/system.cfg"; r 'tar -czf - -C /etc persistent' > "$OUT/persistent.tar.gz"; gzip -t "$OUT/persistent.tar.gz"
  cp "$S/password" "$OUT/admin-password"; cp "$S/v05/utr.crt" "$OUT/utr.crt"
  if [[ "$FIRMWARE" == BZ.6.6.123 ]]; then
    r 'stat -c "%u:%g:%a" /tmp/system.cfg' > "$OUT/system.cfg.meta"
    (cd "$S" && host_sha256 stock90-owner v05/settings v05/utr.key v05/utr.crt) > "$OUT/generated.sha256"
    cp "$S/calculated" "$OUT/runtime.sha256"
  fi
  # Stage directly into a new, exclusively owned directory. No flash write in trial.
  r 'set -e; umask 077; mkdir /etc/persistent/utr-enhanced; printf "utr-stock-candidate-1\n" > /etc/persistent/utr-enhanced/stock90-owner; mkdir /etc/persistent/utr-enhanced/v05' || fail 'Could not create the application directory'
  trap 'echo "Trial failed. Do not save or reboot until checking the private backup and running stock90.sh remove --confirm-remove if the owned directory exists." >&2' ERR
  scp -q -O "$S/stock90-owner" "$S/service.sh" "$TARGET:$B/"
  scp -q -O "$S/v05/"* "$TARGET:$B/v05/"
  r 'set -e; B=/etc/persistent/utr-enhanced; chmod 700 "$B" "$B/v05" "$B/service.sh" "$B/v05/"*.sh "$B/v05/utr-gateway-lan"; chmod 600 "$B/v05/auth-token" "$B/v05/utr.key"; cp "$B/service.sh" "$B/v05/service.sh"' || fail 'Could not set application file modes'
  sizecheck
  r 'nohup /etc/persistent/utr-enhanced/service.sh >/tmp/utr-enhanced.log 2>&1 </dev/null &' || fail 'Could not start the application'
  ready=0; for ((i=0;i<45;i++)); do
    if r 'netstat -lnt | grep -q "192.168.29.1:8443" && netstat -lnt | grep -q "127.0.0.1:8080"'; then ready=1; break; fi
    sleep 2
  done
  ((ready)) || fail 'Application listeners did not start'
  if grep -q UTR_RC3_GUARD_BEGIN "$S/v05/health09.sh"; then r "/bin/sh $B/v05/health09.sh --guard-only && /bin/sh $B/v05/health09.sh --guard-check" || fail 'Firewall guard did not pass'; fi; verify_web
  if [[ "$FIRMWARE" == BZ.6.6.123 ]]; then
    r "cd '$B' && sha256sum v05/auth-token v05/auth-secret" > "$OUT/auth.sha256"
    (cd "$OUT" && host_sha256 system.cfg system.cfg.meta persistent.tar.gz generated.sha256 runtime.sha256 auth.sha256 utr.crt admin-password) > "$OUT/baseline.sha256"
  fi
  echo "Trial running; password and private backup: $OUT"
  if [[ "$FIRMWARE" == BZ.6.6.123 ]]; then
    echo 'Experimental trial. Avoid native saves. Use remove --confirm-remove with the same opt-in.'
  else
    echo 'Do not click Save settings to flash during trial. Commit or discard using this tool. Reboot normally discards trial unless another native operation saves flash.'
  fi;;
 persist123|uninstall123)
  [[ $# == 3 && $3 == "--confirm-$MODE" ]] || fail "Usage: stock90.sh $MODE PRIVATE_TRIAL_BACKUP --confirm-$MODE"
  preflight
  owned
  # shellcheck source=tools/qualify123.sh
  . "$ROOT/tools/qualify123.sh"
  qualify123 "$2";;
 commit)
  [[ ${2:-} == --confirm-flash ]] || fail 'Usage: stock90.sh commit --confirm-flash'
  preflight; owned; stock_display; verify_web
  # A previous removal leaves /tmp/utr90-removed or /tmp/utr90-removed.*.
  # That backup is not this installation. Trial already allowed it.
  r 'test ! -e /etc/persistent/utr-enhanced/stock90-cron' || fail 'Commit refused: stock90-cron already records a cron change. Review it before trying again.'
  r 'cat /tmp/system.cfg' > "$S/before" || fail 'Could not read the native configuration'
  old=$(python3 "$ROOT/tools/stock-config90.py" add "$S/before" "$S/after")
  [[ "$old" =~ ^(enabled|disabled|absent)$ ]] || fail 'Unrecognized saved cron state'
  stage_snapshots
  sizecheck
  r "set -euo pipefail
before='$SNAP_BEFORE'
after='$SNAP_AFTER'
if ! cmp -s /tmp/system.cfg \"\$before\"; then
 echo 'Native configuration changed since the snapshot. Flash was not written.' >&2
 exit 1
fi
umask 077
printf '%s\n' '$old' > /etc/persistent/utr-enhanced/stock90-cron
cp \"\$after\" /tmp/system.cfg
if ! cfgmtd -f /tmp/system.cfg -w -p /etc/; then
 cp \"\$before\" /tmp/system.cfg
 rm -f /etc/persistent/utr-enhanced/stock90-cron
 echo \"Flash write failed. Restored system.cfg from \$before and removed the cron marker written for this commit.\" >&2
 exit 1
fi
rm -f \"\$before\" \"\$after\"
" || fail 'Flash write did not complete'
  r 'set -e; umask 077; V=$(mktemp -d /tmp/utr90-verify.XXXXXX); trap '\''rm -rf "$V"'\'' EXIT; cfgmtd -r -f "$V/system.cfg" -p "$V/" >/dev/null; grep -Fx "cron.1.job.1.cmd=/etc/persistent/utr-enhanced/service.sh" "$V/system.cfg"; for f in service.sh stock90-owner stock90-cron v05/utr-web.gz v05/utr-gateway-lan v05/lcd-recover40.sh v05/auth-token v05/auth-secret v05/utr.key; do cmp -s "/etc/persistent/utr-enhanced/$f" "$V/persistent/utr-enhanced/$f"; done' || fail 'Flash readback failed'
  echo 'PASS flash readback. Reboot validation still required.';;
 remove)
  [[ ${2:-} == --confirm-remove ]] || fail 'Usage: stock90.sh remove --confirm-remove'
  preflight; lock_trial123; owned; stock_display
  marker=$(r 'if [ -e /etc/persistent/utr-enhanced/stock90-cron ] || [ -L /etc/persistent/utr-enhanced/stock90-cron ]; then echo yes; else echo no; fi') || fail 'Could not inspect cron marker'
  [[ "$marker" == yes || "$marker" == no ]] || fail 'Unknown cron marker state'
  if [[ "$marker" == yes ]]; then
    [[ "$FIRMWARE" == BZ.6.6.118 ]] || fail 'Cron marker found on experimental firmware. Review the saved installation before recovery.'
    old=$(r 'cat /etc/persistent/utr-enhanced/stock90-cron') || fail 'Could not read the saved cron state'
    r 'cat /tmp/system.cfg' > "$S/before" || fail 'Could not read the native configuration'
    python3 "$ROOT/tools/stock-config90.py" remove "$S/before" "$S/after" "$old"
    stage_snapshots
    stop_owned
    r "set -euo pipefail
$RESTART
before='$SNAP_BEFORE'
after='$SNAP_AFTER'
if ! cmp -s /tmp/system.cfg \"\$before\"; then
 echo 'Native configuration changed since the snapshot. Removal did not write flash.' >&2
 restart
 exit 1
fi
cp \"\$after\" /tmp/system.cfg
backup=\$(mktemp -d /tmp/utr90-removed.XXXXXX)
mv /etc/persistent/utr-enhanced \"\$backup/utr-enhanced\"
if ! cfgmtd -f /tmp/system.cfg -w -p /etc/; then
 mv \"\$backup/utr-enhanced\" /etc/persistent/utr-enhanced
 cp \"\$before\" /tmp/system.cfg
 restart
 echo \"Flash write failed. Restored this installation from \$backup/utr-enhanced.\" >&2
 exit 1
fi
rm -f \"\$before\" \"\$after\"
printf '%s\n' \"\$backup\"
" || fail 'Removal flash write did not complete'
    r 'set -e; umask 077; V=$(mktemp -d /tmp/utr90-verify.XXXXXX); trap '\''rm -rf "$V"'\'' EXIT; cfgmtd -r -f "$V/system.cfg" -p "$V/" >/dev/null; test ! -e "$V/persistent/utr-enhanced"; ! grep -Fq "/etc/persistent/utr-enhanced/service.sh" "$V/system.cfg"' || fail 'Removal flash readback failed'
  else
    if [[ "$FIRMWARE" == BZ.6.6.123 ]]; then
      r 'set -eu; umask 077; V=$(mktemp -d /tmp/utr123-check.XXXXXX); trap '\''rm -rf "$V"'\'' EXIT; cfgmtd -r -f "$V/system.cfg" -p "$V/" >/dev/null; for f in /tmp/system.cfg "$V/system.cfg"; do test -s "$f"; if grep -Fq /etc/persistent/utr-enhanced "$f"; then exit 1; else test "$?" -eq 1; fi; done' || fail 'Could not read flash or an unowned startup reference remains'
    fi
    # A native operation may have persisted the trial. Detect this before removing it.
    saved=$(r 'set -euo pipefail; umask 077; V=$(mktemp -d /tmp/utr90-verify.XXXXXX); trap '\''rm -rf "$V"'\'' EXIT; cfgmtd -r -f "$V/system.cfg" -p "$V/" >/dev/null; if [ -e "$V/persistent/utr-enhanced" ]; then test "$(cat "$V/persistent/utr-enhanced/stock90-owner")" = utr-stock-candidate-1; if grep -Fq "/etc/persistent/utr-enhanced/service.sh" "$V/system.cfg"; then echo "Flash contains the service command but stock90-cron is missing. Refusing removal." >&2; exit 1; fi; echo yes; else echo no; fi') || fail 'Could not read flash to see whether this trial was saved'
    [[ "$saved" == yes || "$saved" == no ]] || fail 'Unrecognized flash readback'
    if [[ "$FIRMWARE" == BZ.6.6.123 && "$saved" == yes ]]; then
      fail 'Trial already present in flash. Preserve the private backup and review recovery with the owner.'
    fi
    stop_owned
    if [[ "$saved" == yes ]]; then
      r "set -euo pipefail
$RESTART
backup=\$(mktemp -d /tmp/utr90-removed.XXXXXX)
mv /etc/persistent/utr-enhanced \"\$backup/utr-enhanced\"
if ! cfgmtd -f /tmp/system.cfg -w -p /etc/; then
 mv \"\$backup/utr-enhanced\" /etc/persistent/utr-enhanced
 restart
 echo \"Flash write failed. Restored this installation from \$backup/utr-enhanced.\" >&2
 exit 1
fi
printf '%s\n' \"\$backup\"
" || fail 'Removal flash write did not complete'
      r 'set -e; umask 077; V=$(mktemp -d /tmp/utr90-verify.XXXXXX); trap '\''rm -rf "$V"'\'' EXIT; cfgmtd -r -f "$V/system.cfg" -p "$V/" >/dev/null; test ! -e "$V/persistent/utr-enhanced"' || fail 'Removal flash readback failed'
    else
      r 'set -euo pipefail; backup=$(mktemp -d /tmp/utr90-removed.XXXXXX); mv /etc/persistent/utr-enhanced "$backup/utr-enhanced"; printf "%s\n" "$backup"' || fail 'Could not archive the trial installation'
    fi
    echo 'Trial removed; flash readback checked.'
  fi
  r '! netstat -lnt | grep -Eq ":(8443|8080)[[:space:]]"' || fail 'Listeners are still bound after removal'
  echo 'PASS listeners removed. Native configuration changes explicitly made during usage are not reverted. Reboot to reset runtime driver settings.';;
 *) echo 'Usage: stock90.sh check | trial RUNTIME_DIRECTORY --confirm-stock | commit --confirm-flash | remove --confirm-remove | persist123 BACKUP --confirm-persist123 | uninstall123 BACKUP --confirm-uninstall123'; exit 2;;
esac
