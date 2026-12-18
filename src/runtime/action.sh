#!/bin/sh
set -e
PATH=/usr/sbin:/usr/bin:/sbin:/bin
B=/etc/persistent/utr-enhanced/v05
setrecovery(){
 sed '/^recovery=/d' "$B/settings" > "$B/settings.new"
 printf 'recovery=%s\n' "$1" >> "$B/settings.new"
 mv "$B/settings.new" "$B/settings"
 rm -f /tmp/utr11-fails /tmp/utr11-seen
}
# Serialize native VPN changes against recovery; return busy instead of racing.
case "$1" in vpn-*|recovery-*)
 mkdir /tmp/utr11-vpn-lock 2>/dev/null || { echo 'VPN operation in progress; retry shortly'; exit 1; }
 trap 'rmdir /tmp/utr11-vpn-lock' EXIT;;
esac
case "$1" in
 reconnect20) timeout 15 syswrapper.sh utr-api wireless-uplink-reconnect >/dev/null 2>&1 && echo 'Native reconnect requested';;
 active-scan20) "$B/scan20.sh" >/tmp/utr20-active-scan.log 2>&1 </dev/null & echo 'Active scan requested; results update when available';;
 portal-on20) timeout 10 /usr/etc/utr_api.sh set-force-portal on 600;;
 portal-off20) timeout 10 /usr/etc/utr_api.sh set-force-portal off;;
 reboot20) /usr/etc/utr_api.sh reboot 5;;
 scan-cache) "$B/scan11.sh" >/tmp/utr11-scan.log 2>&1 </dev/null & echo 'Cache collection requested; refresh in a few seconds';;
 recovery-on) setrecovery 1; echo 'Recovery enabled; save settings to retain it after reboot';;
 recovery-off) setrecovery 0; echo 'Recovery disabled; save settings to retain it after reboot';;
 vpn-kill-on) teleport-client-cli killswitch enable;;
 vpn-kill-off) setrecovery 0; teleport-client-cli killswitch disable;;
 hide24-[01]|hide5-[01]|gro0-[01]|gro1-[01]) k=${1%-*}; v=${1##*-}; sed "s/^$k=.*/$k=$v/" "$B/settings" > "$B/settings.new"; mv "$B/settings.new" "$B/settings"; "$B/apply.sh"; echo "$k=$v (desired state; check dashboard for actual driver state)";;
 vpn-retry) teleport-client-cli retry;;
 vpn-disconnect) setrecovery 0; teleport-client-cli disconnect;;
 save)
   (set -eu; umask 077
    [ "$(cat /etc/version)" = BZ.6.6.118 ] || { echo 'Dashboard flash save requires BZ.6.6.118'; exit 1; }
    grep -Eq '^mtd10: 00100000 00010000 .cfg.$' /proc/mtd || { echo 'Unexpected flash layout; save refused'; exit 1; }
    T=$(mktemp /tmp/utr90-save.XXXXXX); V=$(mktemp -d /tmp/utr90-verify.XXXXXX)
    trap 'rm -f "$T"; rm -rf "$V"' EXIT
    tar -czf "$T" -C /etc persistent
    n=$(wc -c < "$T"); c=$(wc -c < /tmp/system.cfg)
    [ $((n+c+20000)) -le 400000 ] || { echo 'PRE-DEPLOYMENT ABORT: flash write was not started. Archive plus config plus reserve exceeds the storage budget.'; exit 1; }
    echo 'Writing settings to flash...'
    cfgmtd -f /tmp/system.cfg -w -p /etc/
    cfgmtd -r -f "$V/system.cfg" -p "$V/" >/dev/null 2>&1
    for f in auth-token auth-secret utr.crt settings utr-web.gz utr-gateway-lan action.sh aliases80 playlist79; do
      if [ -e "$B/$f" ] || [ -e "$V/persistent/utr-enhanced/v05/$f" ]; then
        cmp -s "$B/$f" "$V/persistent/utr-enhanced/v05/$f" || { echo 'Flash readback mismatch; do not reboot until reviewed'; exit 1; }
      fi
    done
    echo 'Settings saved and verified.'
   );;
 power30-disabled|power30-auto|power30-forced) command -v jq >/dev/null; timeout 5 /usr/etc/utr_api.sh get-low-perf-status | jq -e '.supported==true' >/dev/null; timeout 15 /usr/etc/utr_api.sh set-low-perf-mode "${1##*-}";;
 queue30-1000|queue30-2048|queue30-4096) v=${1##*-}; sysctl -w "net.core.netdev_max_backlog=$v";;
 *) exit 1;;
esac
