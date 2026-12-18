#!/bin/sh
PATH=/usr/sbin:/usr/bin:/sbin:/bin
B=/etc/persistent/utr-enhanced/v05
get(){ sed -n "s/^$1=//p" "$B/settings" | head -1; }
for item in 'ath0 hide24' 'ath1 hide5'; do set -- $item; v=$(get "$2"); case "$v" in 0|1) iwpriv "$1" get_hide_ssid 2>/dev/null | grep -q "get_hide_ssid:$v" || iwpriv "$1" hide_ssid "$v" >/dev/null 2>&1;; esac; done
for item in 'eth0 gro0' 'eth1 gro1'; do set -- $item; v=$(get "$2"); case "$v" in 0) s=off;; 1) s=on;; *) continue;; esac; ethtool -k "$1" | grep -q "generic-receive-offload: $s" || ethtool -K "$1" gro "$s" >/dev/null 2>&1; done
if [ -x "$B/health09.sh" ]; then
 now=$(cut -d. -f1 /proc/uptime)
 old=$(cat /tmp/utr09-last 2>/dev/null || echo 0)
 if [ "$((now-old))" -ge 60 ] || [ ! -f /tmp/utr09-last ]; then
  echo "$now" > /tmp/utr09-last
  "$B/health09.sh" >/tmp/utr09-worker.log 2>&1 </dev/null &
 fi
fi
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
