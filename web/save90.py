from pathlib import Path
import sys, re

def load_limits():
    text = Path(__file__).resolve().parents[1].joinpath('tools/storage-budget.sh').read_text()
    budget = reserve = None
    for line in text.splitlines():
        if line.startswith('UTR_STORAGE_BUDGET='):
            budget = int(line.split('=', 1)[1].strip())
        elif line.startswith('UTR_STORAGE_RESERVE='):
            reserve = int(line.split('=', 1)[1].strip())
    if not isinstance(budget, int) or not isinstance(reserve, int) or budget <= reserve:
        raise SystemExit('storage budget constants missing')
    return budget, reserve

budget, reserve = load_limits()
p = Path(sys.argv[1])
s = p.read_text()
pat = r'^[ \t]*save\)[\s\S]*?;;[ \t]*$'
new = f''' save)
   (set -eu; umask 077
    [ "$(cat /etc/version)" = BZ.6.6.118 ] || {{ echo 'Dashboard flash save requires BZ.6.6.118'; exit 1; }}
    grep -Eq '^mtd10: 00100000 00010000 .cfg.$' /proc/mtd || {{ echo 'Unexpected flash layout; save refused'; exit 1; }}
    T=$(mktemp /tmp/utr90-save.XXXXXX); V=$(mktemp -d /tmp/utr90-verify.XXXXXX)
    trap 'rm -f "$T"; rm -rf "$V"' EXIT
    tar -czf "$T" -C /etc persistent
    n=$(wc -c < "$T"); c=$(wc -c < /tmp/system.cfg)
    [ $((n+c+{reserve})) -le {budget} ] || {{ echo 'PRE-DEPLOYMENT ABORT: flash write was not started. Archive plus config plus reserve exceeds the storage budget.'; exit 1; }}
    echo 'Writing settings to flash...'
    cfgmtd -f /tmp/system.cfg -w -p /etc/
    cfgmtd -r -f "$V/system.cfg" -p "$V/" >/dev/null 2>&1
    for f in auth-token auth-secret utr.crt settings utr-web.gz utr-gateway-lan action.sh aliases80 playlist79; do
      if [ -e "$B/$f" ] || [ -e "$V/persistent/utr-enhanced/v05/$f" ]; then
        cmp -s "$B/$f" "$V/persistent/utr-enhanced/v05/$f" || {{ echo 'Flash readback mismatch; do not reboot until reviewed'; exit 1; }}
      fi
    done
    echo 'Settings saved and verified.'
   );;'''
matches = list(re.finditer(pat, s, flags=re.M))
if len(matches) != 1:
    raise SystemExit('Unexpected save action; no upgrade performed')
old = matches[0].group(0)
if old.strip() != new.strip() and not ('cfgmtd -f /tmp/system.cfg -w -p /etc/' in old and 'tar -czf' in old):
    raise SystemExit('Unrecognized save implementation; no upgrade performed')
updated = s[:matches[0].start()] + new + s[matches[0].end():]
if updated != s:
    p.write_text(updated)
