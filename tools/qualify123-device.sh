#!/bin/sh
# Runs only in the private operation directory created by the host.
set -eu
umask 077
D=$(pwd)
[ "${D%/*}" = /tmp/utr123-operation ]
owner=${D##*/}
[ "${#owner}" -eq 32 ]
case "$owner" in *[!0-9a-f]*) exit 1;; esac
[ "$(cat /etc/version)" = BZ.6.6.123 ]
B=/etc/persistent/utr-enhanced
step=$1
state=$2
case "$state" in
 stock) before=system.cfg; after=installed.cfg;;
 installed) before=installed.cfg; after=system.cfg;;
 *) exit 2;;
esac

# Compare directory membership, bytes, owners and permission bits. Stop on
# symlinks, special files and hard links. Only the top-level app is separate.
same_tree() (
 left=$1 right=$2
 [ -d "$left" ] && [ -d "$right" ] || exit 1
 [ ! -L "$left" ] && [ ! -L "$right" ] || exit 1
 [ "$(stat -c '%u:%g:%a' "$left")" = "$(stat -c '%u:%g:%a' "$right")" ] || exit 1
 for path in "$left"/* "$left"/.[!.]* "$left"/..?*; do
   [ ! -L "$path" ] || exit 1
   [ -e "$path" ] || continue
   name=${path##*/}
   if [ "$3" = native ] && [ "$name" = utr-enhanced ]; then continue; fi
   other=$right/$name
   [ ! -L "$other" ] || exit 1
   if [ -d "$path" ]; then same_tree "$path" "$other" nested || exit 1
   else
     [ -f "$path" ] && [ -f "$other" ] || exit 1
     [ "$(stat -c '%h' "$path")" = 1 ] && [ "$(stat -c '%h' "$other")" = 1 ] || exit 1
     [ "$(stat -c '%u:%g:%a' "$path")" = "$(stat -c '%u:%g:%a' "$other")" ] || exit 1
     cmp -s "$path" "$other" || exit 1
   fi
 done
 for path in "$right"/* "$right"/.[!.]* "$right"/..?*; do
   [ ! -L "$path" ] || exit 1
   [ -e "$path" ] || continue
   name=${path##*/}
   if [ "$3" = native ] && [ "$name" = utr-enhanced ]; then continue; fi
   [ -e "$left/$name" ] || exit 1
 done
)
# Called on an allowlisted application tree. Record hashes, never file contents.
app_record() (
 cd "$1"
 for path in . * .[!.]* ..?* v05/* v05/.[!.]* v05/..?*; do
   [ ! -L "$path" ]
   [ -e "$path" ] || continue
   name=$path
   if [ "$2" = stopped ] && [ "$path" = service.sh.disabled ]; then name=service.sh; fi
   metadata=$(stat -c '%f %u %g' "$path")
   digest=-
   if [ -f "$path" ]; then
     digest=$(sha256sum < "$path")
   else
     [ -d "$path" ]
   fi
   printf '%s %s %s\n' "$name" "$metadata" "$digest"
 done > "$D/record.unsorted"
 LC_ALL=C sort "$D/record.unsorted"
)
app() (
 cd "$1"
 [ ! -L "$1" ]
 for dir in . v05; do
   [ ! -L "$dir" ]
   [ "$(stat -c '%u:%a' "$dir")" = 0:700 ]
 done
 # No unreviewed scripts, files or directories are allowed to enter flash.
 for f in * .[!.]* ..?* v05/* v05/.[!.]* v05/..?*; do
   [ ! -L "$f" ]
   [ -e "$f" ] || continue
   case "$f" in *[!a-zA-Z0-9._/-]*) exit 1;; v05) continue;; esac
   [ -f "$f" ]
   [ "$(stat -c '%u:%h' "$f")" = 0:1 ]
   case "$f" in
     v05/auth-token|v05/auth-secret|v05/utr.key) [ "$(stat -c %a "$f")" = 600 ];;
     stock90-cron) [ "$2" = installed ]; [ "$(stat -c %a "$f")" = 600 ];;
     service.sh.disabled) [ "$3" = stopped ];;
     *) grep -Fqx "  $f" "$D/names";;
   esac
   case "$f" in
     *.sh|service.sh.disabled|v05/utr-gateway-lan) [ "$(stat -c %a "$f")" = 700 ];;
     *) case "$(stat -c %a "$f")" in 600|644|640) ;; *) exit 1;; esac;;
   esac
 done
 if [ "$3" = stopped ]; then
   [ ! -e service.sh ]
   sed 's/  service.sh$/  service.sh.disabled/' "$D/files.sha256" > "$D/stopped.sha256"
   sha256sum -c "$D/stopped.sha256" >/dev/null
 else
   sha256sum -c "$D/files.sha256" >/dev/null
 fi
 [ "$(wc -c < v05/auth-token)" -eq 100 ]
 grep -Eq '^p2\$[0-9a-f]{32}\$[0-9a-f]{64}$' v05/auth-token
 grep -Eq '^[0-9a-f]{40,100}$' v05/auth-secret
 sha256sum -c "$D/auth.sha256" >/dev/null
 if [ "$2" = installed ]; then
   cmp -s stock90-cron "$D/marker"
   if [ "$state" = installed ]; then
     app_record "$1" "$3" > "$D/current.record"
     cmp -s "$D/current.record" "$D/installed.record"
   fi
 fi
)
check_config() (
 cfg=$1
 [ ! -L "$cfg" ]
 [ -f "$cfg" ]
 [ "$(stat -c '%h:%u' "$cfg")" = 1:0 ]
 metadata=$(stat -c '%u:%g:%a' "$cfg")
 [ "$metadata" = "$(cat "$D/system.cfg.meta")" ]
 cmp -s "$cfg" "$D/$2"
)
check_image() (
 root=$1 cfg=$2 kind=$3 service=$4
 check_config "$cfg" "$5"
 same_tree "$D/base/persistent" "$root" native
 case "$kind" in
 absent) [ ! -e "$root/utr-enhanced" ] && [ ! -L "$root/utr-enhanced" ] || exit 1;;
 *) app "$root/utr-enhanced" "$kind" "$service";;
 esac
)
read_flash() (
 v=$(mktemp -d "$D/read.XXXXXX")
 cfgmtd -r -f "$v/system.cfg" -p "$v/" >/dev/null
 check_image "$v/persistent" "$v/system.cfg" "$1" running "$2"
 if [ "$step" = write ] && [ "$1" = installed ] && [ "$state" = stock ]; then
   same_tree "$B" "$v/persistent/utr-enhanced" nested
   app_record "$v/persistent/utr-enhanced" running > "$D/installed.record"
 fi
 rm -rf "$v"
)
original_flash(){
 if [ "$state" = stock ]; then read_flash absent "$before"; else read_flash installed "$before"; fi
}
restore_staged(){
 original_flash
 check_image /etc/persistent /tmp/system.cfg "$kind" running "$after"
 if [ "$state" = installed ]; then app "$D/removed" installed stopped; fi
 tmp=$(mktemp /tmp/utr123-restore.XXXXXX)
 cp -p /tmp/system.cfg "$tmp"
 cat "$before" > "$tmp"
 check_config "$tmp" "$before"
 check_config /tmp/system.cfg "$after"
 mv "$tmp" /tmp/system.cfg
 if [ "$state" = stock ]; then rm "$B/stock90-cron"
 else mv "$D/removed" "$B"; fi
}
kind=absent
if [ "$state" = stock ]; then kind=installed; fi
case "$step" in
 prepare)
   mkdir base
   tar -xzpf persistent.tar.gz -C base
   sed 's/^[0-9a-f]*//' files.sha256 > names
   printf '%s\n' experimental-123 > marker
   check_image /etc/persistent /tmp/system.cfg "$state" running "$before"
   original_flash;;
 stage)
   service=running
   if [ "$state" = installed ]; then service=stopped; fi
   check_image /etc/persistent /tmp/system.cfg "$state" "$service" "$before"
   original_flash
   if [ "$state" = installed ]; then mv "$B" "$D/removed"
   else cp marker "$B/stock90-cron"; fi
   tmp=$(mktemp /tmp/utr123-config.XXXXXX)
   cp -p /tmp/system.cfg "$tmp"
   cat "$after" > "$tmp"
   check_config "$tmp" "$after"
   check_config /tmp/system.cfg "$before"
   mv "$tmp" /tmp/system.cfg;;
 cancel) restore_staged;;
 write)
   original_flash
   check_image /etc/persistent /tmp/system.cfg "$kind" running "$after"
   if ! cfgmtd -f /tmp/system.cfg -w -p /etc/; then
     # Restore RAM only after a fresh read proves flash still has the full
     # original image. Never issue a compensating flash write.
     restore_staged
     echo 'Original flash verified. Restored RAM configuration. Journal retained.' >&2
     exit 1
   fi
   read_flash "$kind" "$after";;
 *) exit 2;;
esac
