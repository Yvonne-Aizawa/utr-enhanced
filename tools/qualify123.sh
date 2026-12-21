#!/usr/bin/env bash
# Sourced by the host installer after the exact firmware/owner gates.
qualify123(){
 local backup lock=/tmp/utr123-operation owner dir phase expected
 backup=$(cd "$1" && pwd)
 python3 "$ROOT/tools/qualification123.py" "$backup" "$S" "$ROOT"
 if [[ "$MODE" == persist123 ]]; then
   phase=commit
   expected=stock
   [[ ! -e "$backup/commit" ]] || fail 'This trial already has a commit attempt'
 else
   phase=removal
   expected=installed
   [[ -f "$backup/commit/verified" && ! -e "$backup/removal" ]] || fail 'Verified commit receipt required for removal'
 fi
 # Exclusive on the host even across a router reboot. Retain both journals
 # on error. The owner needs to distinguish an uncertain write from a refusal.
 mkdir "$backup/$phase"
 owner=$(openssl rand -hex 16)
 [[ $owner =~ ^[0-9a-f]{32}$ ]] || fail 'Could not identify qualification operation'
 dir=$lock/$owner
 journal123 "mkdir '$lock' && mkdir '$dir'" || fail 'Qualification lock unavailable'
 scp -q -O "$ROOT/tools/qualify123-device.sh" "$backup/system.cfg" "$backup/system.cfg.meta" "$backup/persistent.tar.gz" "$S/installed.cfg" "$S/files.sha256" "$backup/auth.sha256" "$TARGET:$dir/"
 if [[ "$phase" == removal ]]; then
   scp -q -O "$backup/commit/installed.record" "$TARGET:$dir/"
 fi
 r "cd '$dir' && sh qualify123-device.sh prepare $expected" || fail 'Live state, flash, or trial ownership differs from the private baseline'
 stock_display "$dir"
 verify_web
 r 'netstat -lnt' > "$S/listeners" || fail 'Could not inspect listener bindings'
 awk '$4 ~ /:(8080|8443)$/ {
   if ($4 == "127.0.0.1:8080") backend++
   else if ($4 == "192.168.29.1:8443") gateway++
   else unexpected++
 } END { exit !(backend == 1 && gateway == 1 && !unexpected) }' "$S/listeners" || fail 'Unexpected admin listener bindings'
 r "cd '$dir' && /bin/sh '$B/v05/health09.sh' --guard-check" || fail 'Dual-stack guard verification failed'
 if [[ "$phase" == removal ]]; then
   stop_owned "$dir"
 else
   sizecheck
 fi
 r "cd '$dir' && sh qualify123-device.sh stage $expected" || fail 'Staging failed. Preserve the journal and inspect RAM and flash.'
 if ! (sizecheck) || { [[ "$phase" == commit ]] && ! r "cd '$dir' || exit 1
$(firewall_checks123)
/bin/sh '$B/v05/health09.sh' --guard-check && check_firewall"; }; then
   r "cd '$dir' && sh qualify123-device.sh cancel $expected" || fail 'Staged state changed. Preserve the journal and inspect RAM and flash.'
   fail 'Pre-write check failed. Original flash verified and RAM configuration restored. Journal retained.'
 fi
 r "cd '$dir' && sh qualify123-device.sh write $expected" || fail 'Persistent operation did not complete. Preserve the journal and review readback before reboot.'
 if [[ "$phase" == removal ]]; then
   r "cd '$dir' || exit 1;"'set -eo pipefail; listeners=$(netstat -lnt); if echo "$listeners" | grep -Eq ":(8443|8080)[[:space:]]"; then exit 1; fi'
 else
   scp -q -O "$TARGET:$dir/installed.record" "$backup/commit/installed.record"
 fi
 touch "$backup/$phase/verified"
 # A missing owner directory must stop cleanup before it touches the shared lock.
 journal123 "rm -r '$dir' && rmdir '$lock'" || fail 'Qualification journal ownership changed or cleanup failed'
 echo "PASS experimental $phase and independent flash readback."
}
