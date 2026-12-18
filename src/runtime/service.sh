#!/bin/sh
# Replace Dropbear's runtime authorized_keys from the persistent list. Do not append.
# Keep native UniFi keys already in the runtime file, then add persistent keys once.
# Revoke a key by deleting that exact line from both files. A persistent line that
# is missing from the runtime file is added back. A runtime line that is absent
# from the persistent file is kept. An empty persistent file does not erase the
# runtime file. Editing only one file does not revoke the key.
# service.sh runs this block once at start. apply.sh runs it again on the same
# pass as radio and GRO reapply. The service loop sleeps five seconds between
# those passes. This block does not sleep and does not reapply radio or GRO.
# Startup-only is not sufficient. Native provisioning can replace the runtime
# file after startup, and an operator can add a persistent line while the service
# is already running. A pass whose union already matches does not replace the file.
# The flock below serializes this reconciler with itself.
# An application flock does not stop a native writer that does not take that lock.
# If the runtime file changes after it is read and before the replace, this pass
# leaves the other writer's file in place and does not append.
K=/etc/persistent/.ssh/authorized_keys
R=/etc/dropbear/authorized_keys
if [ -s "$K" ] && [ "$(cat /etc/version)" = BZ.6.6.118 ]; then
 umask 077
 mkdir -p /etc/dropbear
 _utr_keys_lock=${UTR_KEYS_LOCK:-/var/run/utr-keys.lock}
 mkdir -p "$(dirname "$_utr_keys_lock")" 2>/dev/null || true
 if command -v flock >/dev/null 2>&1 && command -v cmp >/dev/null 2>&1; then
 (
  tmp=
  snap=
  utr_keys_cleanup() {
   [ -n "$tmp" ] && rm -f "$tmp"
   [ -n "$snap" ] && rm -f "$snap"
  }
  trap utr_keys_cleanup EXIT
  exec 7>>"$_utr_keys_lock" || exit 0
  flock -n 7 || exit 0
  tmp=$(mktemp /etc/dropbear/.authorized_keys.XXXXXX) || exit 1
  snap=$(mktemp /etc/dropbear/.authorized_keys.snap.XXXXXX) || exit 1
  : > "$tmp"
  if [ -s "$R" ]; then
   cp "$R" "$snap" || exit 1
   while IFS= read -r key; do
    [ -n "$key" ] || continue
    grep -Fqx "$key" "$tmp" || printf '%s\n' "$key" >> "$tmp"
   done < "$snap"
  else
   : > "$snap"
  fi
  while IFS= read -r key; do
   [ -n "$key" ] || continue
   grep -Fqx "$key" "$tmp" || printf '%s\n' "$key" >> "$tmp"
  done < "$K"
  _utr_keys_changed=0
  if [ -e "$R" ]; then
   cmp -s "$snap" "$R" || _utr_keys_changed=1
  else
   [ ! -s "$snap" ] || _utr_keys_changed=1
  fi
  if [ "$_utr_keys_changed" -eq 1 ]; then
   :
  elif [ -e "$R" ] && cmp -s "$tmp" "$R"; then
   _utr_keys_mode=$(ls -ld "$R" 2>/dev/null || true)
   case "$_utr_keys_mode" in
    -rw-------*) ;;
    *) chmod 600 "$R" || exit 1;;
   esac
  else
   chmod 600 "$tmp" || exit 1
   mv "$tmp" /etc/dropbear/authorized_keys || exit 1
  fi
  exit 0
 ) || exit 1
 fi
 unset _utr_keys_lock
fi
PATH=/usr/sbin:/usr/bin:/sbin:/bin
B=/etc/persistent/utr-enhanced/v05
P=/var/run/utr-enhanced.pid
# One watchdog. flock is held until this process exits. A stale pid file is not another instance.
if command -v flock >/dev/null 2>&1; then
 exec 8>>/var/run/utr-enhanced.lock || exit 1
 flock -n 8 || exit 0
else
 for _wd in /proc/[0-9]*; do
  _wd=${_wd#/proc/}
  [ "$_wd" = $$ ] && continue
  [ -r "/proc/$_wd/cmdline" ] || continue
  _cmd=$(tr '\0' ' ' < "/proc/$_wd/cmdline" 2>/dev/null || true)
  [ "${#_cmd}" -le 180 ] || continue
  case "$_cmd" in
   *"-n "*|*"-c "*|*"-lc "*) continue;;
  esac
  case "$_cmd" in
   *"/etc/persistent/utr-enhanced/service.sh"*|*"/etc/persistent/utr-enhanced/v05/service.sh"*) exit 0;;
  esac
 done
fi
echo $$ > "$P"
trap 'rm -f "$P"; exit 0' TERM INT
# UTR_V05_JUMP_BEGIN
# One exact UTR_V05 jump, directly after UTR_RC3 when that jump exists.
# Delete only that saved rule. Leave every other INPUT rule alone.
v05_ipt() {
 _i=0
 while [ "$_i" -lt 5 ]; do
  _e=$(mktemp /tmp/utr-v05fw.XXXXXX) || return 1
  iptables "$@" 2>"$_e"
  _r=$?
  if [ "$_r" -eq 0 ]; then rm -f "$_e"; return 0; fi
  if ! grep -q 'xtables lock' "$_e"; then rm -f "$_e"; return "$_r"; fi
  rm -f "$_e"
  _i=$((_i + 1))
  [ "$_i" -lt 5 ] || return 4
  sleep 1
 done
 return 4
}
# Same three UTR_V05 rules as the legacy chain setup. Stdout stays off the
# service log. A busy xtables lock is retried inside v05_ipt. Status 4 means
# the lock was still busy: do not insert.
v05_chain() {
 _s=0
 v05_ipt -N UTR_V05 >/dev/null || _s=$?
 if [ "$_s" -ne 0 ]; then
  [ "$_s" -eq 4 ] && return 1
  v05_ipt -L UTR_V05 -n >/dev/null || return 1
 fi
 _s=0
 v05_ipt -C UTR_V05 -i br-lan -s 192.168.29.0/24 -j ACCEPT >/dev/null || _s=$?
 if [ "$_s" -ne 0 ]; then
  [ "$_s" -eq 4 ] && return 1
  v05_ipt -I UTR_V05 1 -i br-lan -s 192.168.29.0/24 -j ACCEPT >/dev/null || return 1
 fi
 _s=0
 v05_ipt -C UTR_V05 -j DROP >/dev/null || _s=$?
 if [ "$_s" -ne 0 ]; then
  [ "$_s" -eq 4 ] && return 1
  v05_ipt -A UTR_V05 -j DROP >/dev/null || return 1
 fi
}
v05_input_jump() {
 _in=$(v05_ipt -S INPUT) || return 1
 _plan=$(printf '%s\n' "$_in" | awk '
BEGIN { v = "-A INPUT -p tcp -m tcp --dport 8443 -j UTR_V05"; r = "-A INPUT -j UTR_RC3" }
/^-A INPUT / { lines[++n] = $0 }
END {
 m = 0; rc = 0; c = 0
 for (i = 1; i <= n; i++) {
  if (lines[i] == v) { c++; continue }
  kept[++m] = lines[i]
  if (lines[i] == r && rc == 0) rc = m
 }
 d = 0
 if (rc > 0) {
  for (i = 1; i <= rc; i++) want[++d] = kept[i]
  want[++d] = v
  for (i = rc + 1; i <= m; i++) want[++d] = kept[i]
 } else {
  want[++d] = v
  for (i = 1; i <= m; i++) want[++d] = kept[i]
 }
 same = d == n
 if (same) for (i = 1; i <= n; i++) if (lines[i] != want[i]) same = 0
 if (same) print "ok"
 else print "fix " c
}') || return 1
 case "$_plan" in
  ok) return 0;;
  fix\ *) _c=${_plan#fix };;
  *) return 1;;
 esac
 case "$_c" in
  ''|*[!0-9]*) return 1;;
 esac
 while [ "$_c" -gt 0 ]; do
  v05_ipt -D INPUT -p tcp -m tcp --dport 8443 -j UTR_V05 || return 1
  _c=$((_c - 1))
 done
 _in=$(v05_ipt -S INPUT) || return 1
 _at=$(printf '%s\n' "$_in" | awk '
/^-A INPUT / { n++; if ($0 == "-A INPUT -j UTR_RC3") { print n + 1; e = 1; exit } }
END { if (!e) print 1 }
') || return 1
 case "$_at" in
  ''|*[!0-9]*) return 1;;
 esac
 v05_ipt -I INPUT "$_at" -p tcp -m tcp --dport 8443 -j UTR_V05 || return 1
 _in=$(v05_ipt -S INPUT) || return 1
 printf '%s\n' "$_in" | awk '
BEGIN { v = "-A INPUT -p tcp -m tcp --dport 8443 -j UTR_V05"; r = "-A INPUT -j UTR_RC3" }
/^-A INPUT / { lines[++n] = $0 }
END {
 m = 0; rc = 0
 for (i = 1; i <= n; i++) {
  if (lines[i] == v) continue
  kept[++m] = lines[i]
  if (lines[i] == r && rc == 0) rc = m
 }
 d = 0
 if (rc > 0) {
  for (i = 1; i <= rc; i++) want[++d] = kept[i]
  want[++d] = v
  for (i = rc + 1; i <= m; i++) want[++d] = kept[i]
 } else {
  want[++d] = v
  for (i = 1; i <= m; i++) want[++d] = kept[i]
 }
 if (d != n) exit 1
 for (i = 1; i <= n; i++) if (lines[i] != want[i]) exit 1
}'
}
# UTR_V05_JUMP_END
while true; do
 # UTR_LCD40_BEGIN
 # Resume native LCD processes only when the renderer lock is free.
 [ -x "$B/lcd-recover40.sh" ] && "$B/lcd-recover40.sh"
 # UTR_LCD40_END
 "$B/apply.sh"
 # UTR_RC3_BOOT_BEGIN
 # Drop WAN SSH, 8080 and 8443 before the admin UI listens.
 # Native Dropbear is already started by firmware init. Minute cron starts this loop later.
 if [ ! -s /tmp/utr93-boot-order ]; then
  _sshd=no
  if command -v netstat >/dev/null 2>&1 && netstat -lnt 2>/dev/null | grep -Eq ':22[[:space:]]'; then _sshd=yes; fi
  _up=$(cut -d. -f1 /proc/uptime 2>/dev/null || echo unknown)
  printf 'before-guard ssh22=%s uptime=%s\n' "$_sshd" "$_up" > /tmp/utr93-boot-order
 fi
 if [ -f "$B/health09.sh" ] && grep -q UTR_RC3_GUARD_BEGIN "$B/health09.sh"; then
  if ! /bin/sh "$B/health09.sh" --guard-only >/tmp/utr93-boot.log 2>&1; then
   killall utr-web utr-gateway-lan 2>/dev/null || true
   sleep 5
   continue
  fi
 fi
 # UTR_RC3_BOOT_END
 # Listener is additionally bound to br-lan; if firewall setup fails, stop it.
 if v05_chain &&
    v05_input_jump; then
   if ! pidof utr-web >/dev/null; then gzip -dc "$B/utr-web.gz" > /tmp/utr-web.new && chmod 700 /tmp/utr-web.new && mv /tmp/utr-web.new /tmp/utr-web && /tmp/utr-web >/tmp/utr-web.log 2>&1 </dev/null & fi
   if ! pidof utr-gateway-lan >/dev/null; then "$B/utr-gateway-lan" >/tmp/utr-gateway-lan.log 2>&1 </dev/null & fi
 else killall utr-gateway-lan 2>/dev/null; fi
 sleep 5
done
