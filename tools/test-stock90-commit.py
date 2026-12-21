#!/usr/bin/env python3
"""Host simulation of stock trial, p2$ migration, commit, and reboot.

Simulated only. The SSH, SCP, and curl commands are local stand-ins.
This test does not open a socket and does not contact a router.
"""
import base64
import binascii
import fcntl
import gzip
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAGE = b'<!doctype html><title>UTR Enhanced 0.9 Beta 4</title>\n'
P2 = ('p2$' + ('ab' * 16) + '$' + ('cd' * 32)).encode()
SECRET = b'11' * 32
V4 = [f'iptables.{i}.rule=native-v4-{i}' for i in range(1, 8)]
V6 = [f'ip6tables.{i}.rule=native-{i}' for i in range(1, 8)]
NATIVE = tuple(V4 + V6)
HISTORICAL_VERIFIERS = {
    'test-session90.py',
    'browser.py',
    'lcd-gallery.py',
    'utr-v90-install.sh',
    'utr-v90-test.sh',
}


def require(cond, message):
    if not cond:
        raise SystemExit(message)


def audit_credential_consumers():
    stock = (ROOT / 'tools/stock90.sh').read_text()
    verify = stock.split('verify_web(){', 1)[1].split('\ncase ', 1)[0]
    require('Authorization: Basic' not in stock, 'stock90 still builds a Basic header')
    require('Bad token format' not in stock, 'stock90 still rejects the verifier as a bad token')
    require('X-UTR-Auth' in verify and '127.0.0.1:8080' in verify, 'verify_web lost loopback auth')
    require('192.168.29.1:8443' in verify, 'verify_web lost the LAN HTTPS check')
    require("grep -q '0.9 Beta 4' \"$S/page\"" in verify, 'verify_web lost the version check')
    require(verify.count("grep -q '0.9 Beta 4'") == 1, 'version check was duplicated')
    for line in verify.splitlines():
        require('scp' not in line or 'auth-secret' not in line, 'verify_web copies auth-secret')
    require('auth-secret' not in (ROOT / 'tools/release90.sh').read_text(), 'release package lists auth-secret')
    for name in ('browser.py', 'lcd-gallery.py'):
        text = (ROOT / 'tools' / name).read_text()
        require('UTR_ADMIN_PASSWORD' in text, name + ' lost the password flow')
        require('stored verifier' in text, name + ' no longer rejects the stored verifier')
    for name in ('utr-v90-install.sh', 'utr-v90-test.sh'):
        text = (ROOT / 'web' / name).read_text()
        require('UTR_ADMIN_PASSWORD' in text and 'verifier' in text, name + ' lost verifier handling')
    offenders = []
    for base in (ROOT / 'tools', ROOT / 'web'):
        for path in base.rglob('*'):
            if not path.is_file() or path.suffix not in {'.py', '.sh'}:
                continue
            if path.name in HISTORICAL_VERIFIERS or path.name == 'test-stock90-commit.py':
                continue
            if path.name.startswith('utr-v') and 'v90' not in path.name:
                continue
            text = path.read_text(errors='replace')
            if 'auth-token' in text and 'Authorization: Basic' in text:
                # The PR 23 workstation script presents the stored verifier as
                # Basic and requires HTTP 401. That is the rejection check, not
                # a login. The exception is this one repository path. A file
                # with the same basename anywhere else still fails this audit.
                if str(path.relative_to(ROOT)) == 'tools/pr23-lan-auth.sh':
                    require(
                        'require_code "$CODE" 401 basic_token' in text,
                        'tools/pr23-lan-auth.sh no longer requires the stored verifier to be rejected',
                    )
                    continue
                offenders.append(str(path.relative_to(ROOT)))
    require(not offenders, 'auth-token is still a Basic credential in ' + ', '.join(offenders))
    require('test ! -e /tmp/utr90-removed' not in stock, 'a fixed removal path is still a precondition')
    require('mktemp -d /tmp/utr90-removed.XXXXXX' in stock, 'removal backups are not unique')
    require('mv /tmp/utr90-removed ' not in stock, 'rollback still uses the fixed removal path')


CURL_PY = r'''#!/usr/bin/python3
import os, sys
from pathlib import Path
root = Path(os.environ['MOCK_ROOT'])
log_path = root / 'sim' / 'curl.log'

def log(line):
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open('a') as fh:
        fh.write(line + '\n')

def headers_from_config(path):
    out = []
    for line in Path(path).read_text().splitlines():
        if ':' not in line:
            continue
        out.append(line.split('=', 1)[-1].strip().strip('"'))
    return out

args = sys.argv[1:]
headers, out, url, cacert = [], None, None, None
i = 0
while i < len(args):
    a = args[i]
    if a in ('--silent', '--show-error', '-s', '-S', '--fail'):
        i += 1
        continue
    if a in ('--max-time', '--connect-timeout', '--cacert', '-o', '-w', '-K', '--config', '-H', '-m'):
        val = args[i + 1]
        if a == '--cacert':
            cacert = val
        elif a == '-o':
            out = val
        elif a in ('-K', '--config'):
            headers.extend(headers_from_config(val))
        elif a == '-H':
            headers.append(val)
        i += 2
        continue
    if a.startswith('http://') or a.startswith('https://'):
        url = a
        i += 1
        continue
    sys.stderr.write('unparsed curl arg %s\n' % a)
    sys.exit(3)

if cacert is not None and Path(cacert).stat().st_size <= 0:
    sys.exit(1)

v05 = root / 'etc/persistent/utr-enhanced/v05'
token_path = v05 / 'auth-token'
secret_path = v05 / 'auth-secret'
page = b'<!doctype html><title>UTR Enhanced 0.9 Beta 4</title>\n'
auth = ''
presented = ''
for header in headers:
    low = header.lower()
    if low.startswith('x-utr-auth:'):
        auth = header.split(':', 1)[1].strip()
    elif low.startswith('authorization:'):
        presented = header.split(':', 1)[1].strip()
        if presented.lower().startswith('basic '):
            presented = presented.split(' ', 1)[1].strip()

def emit(code, body=b''):
    if out and out != '/dev/null':
        Path(out).write_bytes(body)
    sys.stdout.write(str(code) + '\n')
    sys.exit(0)

if url == 'http://127.0.0.1:8080/':
    token = token_path.read_bytes() if token_path.is_file() else b''
    if not secret_path.is_file():
        log('loop missing')
        emit(401)
    secret = secret_path.read_bytes().decode()
    if auth and token and auth.encode() == token:
        log('loop verifier')
        emit(401)
    if auth == secret:
        log('loop ok')
        emit(200, page)
    log('loop reject')
    emit(401)

if url in ('https://192.168.29.1:8443/', 'https://192.168.29.1:8443'):
    if auth:
        log('lan secret')
        emit(401)
    if presented:
        log('lan authorization')
        emit(401)
    if token_path.is_file():
        raw = token_path.read_bytes()
        if not (raw.startswith(b'p2$') or raw.startswith(b's1$')):
            (root / 'sim' / 'legacy-token').write_bytes(raw)
            token_path.write_bytes(b'p2$' + b'ab' * 16 + b'$' + b'cd' * 32)
            os.chmod(token_path, 0o600)
        if not secret_path.is_file():
            secret_path.write_bytes(b'11' * 32)
            os.chmod(secret_path, 0o600)
    else:
        log('lan no-token')
        emit(503)
    log('lan 303')
    emit(303)
sys.stderr.write('unexpected url %s\n' % url)
sys.exit(4)
'''

ROUTER_PY = r'''#!/usr/bin/python3
import fcntl, os, shutil, signal, sys
from pathlib import Path
name = Path(sys.argv[0]).name
root = Path(os.environ.get('MOCK_ROOT', '/'))

def cfgmtd():
    mode = src = prefix = None
    args = sys.argv[1:]
    i = 0
    while i < len(args):
        a = args[i]
        if a in ('-w', '-r'):
            mode = a
        elif a == '-f':
            src = Path(args[i + 1])
            i += 1
        elif a == '-p':
            prefix = args[i + 1]
            i += 1
        else:
            sys.stderr.write('bad cfgmtd arg %s\n' % a)
            sys.exit(2)
        i += 1
    log = root / 'sim' / 'cfgmtd.log'
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open('a') as fh:
        fh.write(' '.join(sys.argv[1:]) + '\n')
    flash = root / 'sim' / 'flash'
    if mode == '-w':
        if prefix.rstrip('/') != '/etc':
            sys.exit(2)
        if (root / 'sim' / 'drift-on-failure').exists():
            (flash / 'persistent/utr-enhanced/v05/settings').chmod(0o640)
            sys.exit(1)
        if (root / 'sim' / 'fail-write').exists():
            sys.exit(1)
        if flash.exists():
            shutil.rmtree(flash)
        shutil.copytree(root / 'etc/persistent', flash / 'persistent')
        shutil.copy2(src, flash / 'system.cfg')
        return
    if mode == '-r':
        source = flash if (flash / 'system.cfg').is_file() else root / 'sim' / 'factory'
        if not (source / 'system.cfg').is_file():
            sys.stderr.write('no flash image\n')
            sys.exit(1)
        dest = Path(prefix)
        persisted = dest / 'persistent'
        if persisted.exists():
            shutil.rmtree(persisted)
        shutil.copytree(source / 'persistent', persisted)
        shutil.copy2(source / 'system.cfg', src)
        if source == flash and (root / 'sim/mode-readback').exists():
            src.chmod((src.stat().st_mode & 0o7777) ^ 0o040)
        if source == flash and (root / 'sim/corrupt-readback').exists():
            with src.open('ab') as out:
                out.write(b'changed-readback=1\n')
        return
    sys.exit(2)

if name == 'cfgmtd':
    cfgmtd()
elif name == 'netstat':
    if (root / 'sim/listeners-up').exists():
        for exe, addr in [('utr-web', '127.0.0.1:8080'), ('utr-gateway-lan', '192.168.29.1:8443')]:
            owner = ''
            pidfile = root / 'sim' / (exe + '.pid')
            if ('-lntp' in sys.argv or (root / 'sim/strict-listeners').exists()) and not pidfile.exists():
                continue
            if '-lntp' in sys.argv:
                owner = pidfile.read_text().strip() + '/' + exe
            print('tcp 0 0', addr, '0.0.0.0:* LISTEN', owner)
        if ('-lnt' in sys.argv and (root / 'sim/delay-web-stop').exists()
                and (root / 'etc/persistent/utr-enhanced/service.sh.disabled').exists()):
            (root / 'sim/sampled-during-stop').touch()
elif name == 'pidof':
    custom = {'utr40-render', 'utr40-guard', 'utr94-boot'}
    if any(arg in custom for arg in sys.argv[1:]):
        sys.exit(0 if (root / 'sim/lose-before-lcd').exists() else 1)
    ids = {'lcm-display': '123', 'ulcmd': '124'}
    found = [ids[arg] for arg in sys.argv[1:] if arg in ids]
    if not found:
        sys.exit(1)
    print(' '.join(found))
elif name == 'ip':
    print('    inet 192.168.29.1/24 brd 192.168.29.255 scope global br-lan')
elif name == 'iwpriv':
    dev = sys.argv[1] if len(sys.argv) > 1 else 'ath0'
    print('%s get_hide_ssid:0' % dev)
elif name == 'ethtool':
    print('generic-receive-offload: off')
elif name in ('iptables', 'ip6tables'):
    state = root / 'sim' / (name + '.rules')
    if state.exists():
        lines = state.read_text().splitlines()
        args = sys.argv[1:]
        if args == ['-S']:
            print('\n'.join(lines))
            sys.exit(0)
        if args[0] in ('-D', '-X'):
            line = ' '.join((['-A'] if args[0] == '-D' else ['-N']) + args[1:])
            if line not in lines:
                sys.exit(1)
            lines.remove(line)
            state.write_text('\n'.join(lines) + '\n')
            sys.exit(0)
    sys.exit(0 if sys.argv[1:] == ['-S', 'INPUT'] else 1)
elif name == 'killall':
    if 'utr-web' in sys.argv and (root / 'sim/unrelated.pid').exists():
        os.kill(int((root / 'sim/unrelated.pid').read_text()), signal.SIGTERM)
    for listener in ('utr-web', 'utr-gateway-lan'):
        pidfile = root / 'sim' / (listener + '.pid')
        if listener in sys.argv[1:] and pidfile.exists():
            os.kill(int(pidfile.read_text()), signal.SIGTERM)
            pidfile.unlink()
    if any(arg in ('utr-web', 'utr-gateway-lan') for arg in sys.argv[1:]):
        stamp = root / 'sim' / 'listeners-up'
        if stamp.exists():
            stamp.unlink()
    sys.exit(0)
else:
    sys.stderr.write('unexpected router command %s\n' % name)
    sys.exit(2)
'''

ENTER_SH = r'''#!/bin/bash
set -euo pipefail
fake=$1
cmd=$2
mount --bind /bin "$fake/bin"
mount --bind /lib "$fake/lib"
mount --bind /lib64 "$fake/lib64"
mount --bind /usr/bin "$fake/usr/bin"
mount --bind /usr/lib "$fake/usr/lib"
if [ -d /usr/lib64 ]; then mount --bind /usr/lib64 "$fake/usr/lib64"; fi
mount --bind /etc/alternatives "$fake/etc/alternatives"
mount --bind /dev/null "$fake/dev/null"
mount --bind /dev/null "$fake/dev/fb0"
exec chroot "$fake" /usr/bin/env -i PATH=/opt/mock/bin:/usr/bin:/bin MOCK_ROOT=/ HOME=/tmp /bin/bash -c "$cmd"
'''

SSH_PY = r'''#!/usr/bin/python3
import os, subprocess, sys
from pathlib import Path
fake = Path(os.environ['STOCK90_FAKE'])
args = sys.argv[1:]
pos = []
i = 0
while i < len(args):
    if args[i] == '-o':
        i += 2
        continue
    if args[i].startswith('-'):
        i += 1
        continue
    pos.append(args[i])
    i += 1
if len(pos) != 2 or pos[0] != 'utr':
    sys.stderr.write('unexpected ssh args %r\n' % sys.argv)
    sys.exit(2)
# The simulator uses host libraries for the shell and Python.
# Probe an isolated stand-in for the ARM loader without executing target code.
cmd = pos[1].replace('/lib/ld-musl-arm.so.1', '/sim/ld-musl-arm.so.1')
cmd = cmd.replace('/usr/lib/libssl.so.1.1', '/sim/libssl.so.1.1')
for fault, boundary in [('lose-before-lcd', 'touch /tmp/utr94-boot-once'),
                        ('lose-before-stop', 'remove_chain(){')]:
    if (fake / 'sim' / fault).exists() and boundary in cmd:
        (fake / 'tmp/utr123-operation').rename(fake / 'sim/lost-journal')
with (fake / 'sim' / 'ssh.log').open('a') as fh:
    fh.write(cmd.replace('\n', ' | ')[:500] + '\n')
data = b'' if sys.stdin.isatty() else sys.stdin.buffer.read()
# id -u and the chroot need a user and mount namespace. Ubuntu denies the
# uid_map write until kernel.apparmor_restrict_unprivileged_userns=0.
# The host-tests job clears that sysctl. Do not replace this with the host root.
proc = subprocess.run(
    ['unshare', '--user', '--map-root-user', '--mount', 'bash', str(fake / 'sim' / 'enter.sh'), str(fake), cmd],
    input=data)
if proc.returncode == 0 and cmd.lstrip().startswith('nohup '):
    stamp = fake / 'sim' / 'listeners-up'
    for _ in range(50):
        if stamp.exists():
            break
        import time
        time.sleep(0.05)
    if not stamp.exists():
        sys.exit(1)
sys.exit(proc.returncode)
'''

SCP_PY = r'''#!/usr/bin/python3
import os, shutil, sys
from pathlib import Path
fake = Path(os.environ['STOCK90_FAKE'])
args = sys.argv[1:]
files = []
i = 0
while i < len(args):
    a = args[i]
    if a in ('-q', '-O', '-r'):
        i += 1
        continue
    if a == '-o':
        i += 2
        continue
    files.append(a)
    i += 1
dest_spec = files[-1]
sources = files[:-1]

def resolve(spec):
    if spec.startswith('utr:'):
        rel = spec[4:]
        if not rel.startswith('/'):
            sys.exit(2)
        return fake / rel[1:]
    return Path(spec)

dest = resolve(dest_spec)
dest_dir = dest_spec.endswith('/') or dest.is_dir()
log = fake / 'sim' / 'scp.log'
with log.open('a') as fh:
    for src_spec in sources:
        src = resolve(src_spec)
        target = dest / src.name if dest_dir else dest
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, target)
        fh.write('%s -> %s\n' % (src_spec, dest_spec))
'''

CURL_WRAP = r'''#!/usr/bin/python3
import os, sys
os.environ['MOCK_ROOT'] = os.environ['STOCK90_FAKE']
os.execv(sys.executable, [sys.executable, os.environ['STOCK90_CURL'], *sys.argv[1:]])
'''


def write_exec(path, text):
    path.write_text(text)
    path.chmod(0o755)


def build_bundle(path):
    v05 = path / 'v05'
    v05.mkdir(parents=True)
    (v05 / 'utr-web.gz').write_bytes(gzip.compress(PAGE))
    (v05 / 'utr-gateway-lan').write_bytes(b'not-a-router-binary\n')
    scripts = [
        'status.sh', 'action.sh', 'apply.sh', 'scan11.sh', 'recovery11.sh',
        'connect20.sh', 'scan20.sh', 'display30.sh', 'tools30.sh', 'lcd-recover40.sh',
    ]
    for name in scripts:
        (v05 / name).write_text('#!/bin/sh\nexit 0\n')
    (v05 / 'health09.sh').write_text(
        '#!/bin/sh\n# UTR_RC3_GUARD_BEGIN\ncase "${1:-}" in --guard-only|--guard-check) exit 0;; esac\nexit 0\n'
    )
    (path / 'service.sh').write_text(r'''#!/bin/sh
set -e
if [ -e /sim/locked-watchdog ]; then
    exec 8>>/var/run/utr-enhanced.lock
    flock -n 8
    trap 'exec 8>&-; touch /sim/watchdog-stopped; exit 0' TERM
    echo "$$" > /var/run/utr-enhanced.pid
    mkdir -p "/proc/$$/fd"
    ln -s /bin/sh "/proc/$$/exe"
    ln -s /var/run/utr-enhanced.lock "/proc/$$/fd/8"
    printf '%s\0' /bin/sh "$0" > "/proc/$$/cmdline"
fi
if [ -e /sim/strict-listeners ]; then
    for listener in utr-web utr-gateway-lan; do
        /opt/mock/bin/listener "$listener" </dev/null >/dev/null 2>&1 &
        pid=$!
        while [ ! -f "/sim/$listener.pid" ]; do kill -0 "$pid"; sleep 0.05; done
    done
fi
if [ -e /sim/locked-watchdog ]; then
    touch /sim/listeners-up
    wait
else
    touch /sim/listeners-up
fi
''')
    with (path / 'SHA256SUMS').open('w') as sums:
        subprocess.run(
            [sys.executable, str(ROOT / 'tools/runtime-manifest.py')],
            cwd=path, check=True, stdout=sums,
        )


def prepare_fake(fake):
    for rel in (
        'etc/persistent', 'var/run', 'tmp', 'proc/123', 'proc/124', 'dev', 'bin', 'lib', 'lib64',
        'usr/bin', 'usr/lib', 'usr/lib64', 'usr/etc', 'etc/alternatives', 'opt/mock/bin', 'sim', 'sbin',
    ):
        (fake / rel).mkdir(parents=True, exist_ok=True)
    (fake / 'proc/123/status').write_text('State:\tS (sleeping)\n')
    (fake / 'proc/124/status').write_text('State:\tS (sleeping)\n')
    (fake / 'proc/mtd').write_text('mtd10: 00100000 00010000 "cfg"\n')
    (fake / 'etc/version').write_text('BZ.6.6.118\n')
    (fake / 'etc/passwd').write_text('root:x:0:0:root:/root:/bin/bash\n')
    (fake / 'etc/group').write_text('root:x:0:\n')
    (fake / 'etc/nsswitch.conf').write_text('passwd: files\ngroup: files\n')
    cfg = 'cron.status=disabled\n' + '\n'.join(V4 + V6) + '\n'
    (fake / 'tmp/system.cfg').write_text(cfg)
    api = fake / 'usr/etc/utr_api.sh'
    api.write_text('#!/bin/sh\nexit 0\n')
    api.chmod(0o755)
    for name in ('null', 'fb0', 'urandom'):
        (fake / 'dev' / name).touch()
    mock = fake / 'opt/mock/bin'
    write_exec(mock / 'listener', r'''#!/usr/bin/python3
import fcntl, os, signal, sys, time
from pathlib import Path
listener = sys.argv[1]
pid = os.getpid()
proc = Path('/proc') / str(pid)
proc.mkdir(exist_ok=True)
exe = '/tmp/utr-web' if listener == 'utr-web' else '/etc/persistent/utr-enhanced/v05/utr-gateway-lan'
(proc / 'exe').symlink_to(exe)
pidfile = Path('/sim') / (listener + '.pid')
def stop(*args):
    if Path('/sim/watchdog-stopped').exists():
        with open('/var/run/utr-enhanced.lock', 'a') as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                Path('/sim/inherited-lock-held').touch()
    if listener == 'utr-web' and Path('/sim/delay-web-stop').exists():
        # Keep the simulated socket bound through the first shutdown inspection.
        while not Path('/sim/sampled-during-stop').exists():
            time.sleep(0.05)
    pidfile.unlink()
    if not any(Path('/sim').glob('utr-*.pid')):
        Path('/sim/listeners-up').unlink(missing_ok=True)
    sys.exit(0)
signal.signal(signal.SIGTERM, stop)
pidfile.write_text(str(pid))
signal.alarm(180)
signal.pause()
''')
    write_exec(mock / 'curl', CURL_PY)
    write_exec(mock / 'router.py', ROUTER_PY)
    for name in ('iptables', 'ip6tables', 'netstat', 'pidof', 'ip', 'iwpriv', 'ethtool', 'cfgmtd', 'killall'):
        (mock / name).symlink_to('router.py')
    write_exec(fake / 'sim/enter.sh', ENTER_SH)
    factory = fake / 'sim' / 'factory'
    shutil.copytree(fake / 'etc/persistent', factory / 'persistent')
    shutil.copy2(fake / 'tmp/system.cfg', factory / 'system.cfg')


def host_bin(fake, directory):
    write_exec(directory / 'ssh', SSH_PY)
    write_exec(directory / 'scp', SCP_PY)
    write_exec(directory / 'curl', CURL_WRAP)
    env = os.environ.copy()
    env['PATH'] = str(directory) + os.pathsep + env['PATH']
    env['STOCK90_FAKE'] = str(fake)
    env['STOCK90_CURL'] = str(fake / 'opt/mock/bin/curl')
    env['HOME'] = str(directory.parent / 'home')
    (directory.parent / 'home').mkdir()
    return env


def run(cmd, env, check=True, timeout=180):
    proc = subprocess.run(
        cmd, env=env, text=True, capture_output=True, timeout=timeout, stdin=subprocess.DEVNULL,
    )
    if check and proc.returncode != 0:
        extra = ''
        sim = Path(env['STOCK90_FAKE']) / 'sim'
        for name in ('ssh.log', 'curl.log', 'cfgmtd.log', 'scp.log'):
            path = sim / name
            if path.exists():
                extra += '\n== %s\n%s' % (name, path.read_text()[-4000:])
        raise SystemExit(
            '%s failed (%s)\n%s\n%s%s' % (cmd, proc.returncode, proc.stdout[-4000:], proc.stderr[-4000:], extra)
        )
    return proc


def secret_leaks(fake, home, secret):
    allowed = {'auth-secret'}
    roots = [fake / 'tmp', fake / 'sim', home]
    for base in roots:
        for path in base.rglob('*'):
            if not path.is_file() or path.name in allowed:
                continue
            if secret in path.read_bytes():
                return path
    return None


def native_of(text):
    return tuple(ln for ln in text.splitlines() if ln.startswith(('iptables.', 'ip6tables.')))


def require_native(text, label):
    found = native_of(text)
    require(found == NATIVE, '%s changed native firewall entries: %s' % (label, found))


def backup_dirs(fake):
    return sorted(p for p in (fake / 'tmp').iterdir() if p.is_dir() and (p.name == 'utr90-removed' or p.name.startswith('utr90-removed.')))


def require_sentinels(fake):
    require((fake / 'tmp/utr90-removed/utr-enhanced/sentinel').read_text() == 'rc4-removal\n', 'stale removal backup was modified')
    require((fake / 'tmp/utr90-removed.previous/utr-enhanced/sentinel').read_text() == 'older-removal\n', 'older removal backup was modified')


def auth_temps(fake):
    return [p.name for p in (fake / 'tmp').iterdir() if p.name.startswith(('utr90-loop', 'utr90-page'))]


def wait_listeners(fake, present, seconds=3):
    stamp = fake / 'sim/listeners-up'
    deadline = time.time() + seconds
    while time.time() < deadline:
        if stamp.is_file() == present:
            return
        time.sleep(0.05)
    require(stamp.is_file() == present, 'listeners were %s' % ('down' if present else 'still up'))


def assert_migrated(fake, home):
    token = (fake / 'etc/persistent/utr-enhanced/v05/auth-token').read_bytes()
    legacy = (fake / 'sim/legacy-token').read_bytes()
    secret_path = fake / 'etc/persistent/utr-enhanced/v05/auth-secret'
    backups = list((home / 'utr-private-backups').glob('stock90-*'))
    require(backups, 'expected a private backup')
    pw = (backups[-1] / 'admin-password').read_text().strip()
    require(base64.b64decode(legacy, validate=True) == b'admin:' + pw.encode(), 'legacy bearer does not match the backup password')
    require(len(legacy) == 72, 'legacy bearer was %s bytes' % len(legacy))
    require(token == P2, 'auth-token was not migrated to the p2$ verifier')
    try:
        base64.b64decode(token, validate=True)
    except binascii.Error:
        pass
    else:
        raise SystemExit('migrated verifier still decodes as Base64')
    require(secret_path.read_bytes() == SECRET, 'loopback secret was not created')
    require(stat.S_IMODE(secret_path.stat().st_mode) == 0o600, 'auth-secret mode is not 0600')
    require(stat.S_IMODE((fake / 'etc/persistent/utr-enhanced/v05/auth-token').stat().st_mode) == 0o600, 'auth-token mode is not 0600')
    require(secret_leaks(fake, home, SECRET) is None, 'auth-secret left the router filesystem')
    require('auth-secret' not in (fake / 'sim/scp.log').read_text(), 'scp copied auth-secret')
    require(auth_temps(fake) == [], 'auth material or dashboard output was left in /tmp: %s' % auth_temps(fake))
    return token


def experimental_trial():
    with tempfile.TemporaryDirectory() as raw:
        work = Path(raw)
        fake = work / 'router'
        bundle = work / 'bundle'
        bins = work / 'bin'
        bins.mkdir()
        prepare_fake(fake)
        build_bundle(bundle)
        env = host_bin(fake, bins)
        # Give this simulated checkout matching fixture scripts. Its service
        # raises a listener flag and its guard runs against fake firewall tools.
        checkout = work / 'checkout'
        (checkout / 'src/runtime').mkdir(parents=True)
        (checkout / 'web').mkdir()
        (checkout / 'tools').mkdir()
        for name in ('stock90.sh', 'runtime-manifest.py', 'storage-budget.sh', 'qualify123.sh',
                     'qualify123-device.sh', 'qualification123.py'):
            shutil.copy2(ROOT / 'tools' / name, checkout / 'tools' / name)
        shutil.copy2(ROOT / 'install.sh', checkout)
        for script in [bundle / 'service.sh', *(bundle / 'v05').glob('*.sh')]:
            dest = 'web' if script.name == 'lcd-recover40.sh' else 'src/runtime'
            shutil.copy2(script, checkout / dest / script.name)
        install = str(checkout / 'install.sh')
        original_cfg = (fake / 'tmp/system.cfg').read_bytes()
        version = fake / 'etc/version'
        opted = dict(env, UTR_EXPERIMENTAL_6_6_123='1')
        for unsupported in ('BZ.6.6.124', 'BZ.6.6.123-extra'):
            version.write_text(unsupported + '\n')
            refused = run([install, 'check'], opted, check=False)
            require(refused.returncode and 'Unsupported firmware' in refused.stderr, refused.stderr)
        version.write_text('BZ.6.6.123\n')
        refused = run([install, 'trial', str(bundle), '--confirm-stock'],
                      dict(env, UTR_EXPERIMENTAL_6_6_123=''), check=False)
        require(refused.returncode and 'requires UTR_EXPERIMENTAL' in refused.stderr, refused.stderr)
        refused = run([install, 'check'], opted, check=False)
        require(refused.returncode and 'prerequisites failed' in refused.stderr, refused.stderr)
        loader = fake / 'sim/ld-musl-arm.so.1'
        (fake / 'sim/libssl.so.1.1').touch()
        write_exec(loader, '#!/bin/sh\nexit 0\n')
        run([install, 'check'], opted)
        expected = checkout / 'src/runtime/action.sh'
        expected.write_text('# different checkout\n')
        refused = run([install, 'trial', str(bundle), '--confirm-stock'], opted, check=False)
        require(refused.returncode and 'same-checkout script' in refused.stderr, refused.stderr)
        require(not (fake / 'etc/persistent/utr-enhanced').exists(), 'mismatch staged a trial')
        shutil.copy2(bundle / 'v05/action.sh', expected)
        run([install, 'trial', str(bundle), '--confirm-stock'], opted)
        # Replay the previous host's EXIT cleanup after reboot cleared /tmp
        # and a new installer has created its directory, before its marker.
        release = next(cmd for cmd in reversed((fake / 'sim/ssh.log').read_text().splitlines())
                       if '&& rmdir /tmp/utr123-operation/' in cmd)
        replacement = fake / 'tmp/utr123-operation'
        replacement.mkdir()
        run(['ssh', 'utr', release], opted, check=False)
        require(replacement.is_dir(), 'late cleanup removed the replacement lock')
        replacement.rmdir()
        refused = run([install, 'commit', '--confirm-flash'], opted, check=False)
        require(refused.returncode and 'commit is disabled' in refused.stderr, refused.stderr)
        app = fake / 'etc/persistent/utr-enhanced'
        cron = app / 'stock90-cron'
        cron.write_text('disabled\n')
        refused = run([install, 'remove', '--confirm-remove'], opted, check=False)
        require(refused.returncode and 'Cron marker found' in refused.stderr, refused.stderr)
        cron.unlink()
        saved_app = fake / 'sim/factory/persistent/utr-enhanced'
        saved_app.mkdir()
        shutil.copy2(app / 'stock90-owner', saved_app)
        refused = run([install, 'remove', '--confirm-remove'], opted, check=False)
        require(refused.returncode and 'already present in flash' in refused.stderr, refused.stderr)
        shutil.rmtree(saved_app)
        factory_cfg = fake / 'sim/factory/system.cfg'
        factory_cfg.rename(factory_cfg.with_suffix('.offline'))
        refused = run([install, 'remove', '--confirm-remove'], opted, check=False)
        require(refused.returncode and 'Could not read flash' in refused.stderr, refused.stderr)
        require((fake / 'sim/listeners-up').exists(), 'readback failure stopped service')
        factory_cfg.with_suffix('.offline').rename(factory_cfg)
        mock_grep = fake / 'opt/mock/bin/grep'
        for config in ('/tmp/system.cfg', '/tmp/utr123-check.*/system.cfg'):
            write_exec(mock_grep, '#!/bin/sh\ncase "$2:$3" in /etc/persistent/utr-enhanced:'
                       + config + ') exit 2;; esac\nexec /usr/bin/grep "$@"\n')
            refused = run([install, 'remove', '--confirm-remove'], opted, check=False)
            require(refused.returncode and 'Could not read flash' in refused.stderr
                    and (app / 'service.sh').is_file() and (fake / 'sim/listeners-up').exists()
                    and not (fake / 'sim/flash').exists(), 'inspection error allowed removal')
        mock_grep.unlink()
        loader.unlink()  # A broken runtime must still permit owned cleanup.
        run([install, 'remove', '--confirm-remove'], opted)
        require(not (fake / 'etc/persistent/utr-enhanced').exists(), 'experimental cleanup failed')
        require(not (fake / 'sim/flash').exists(), 'experimental flow wrote flash')
        require((fake / 'tmp/system.cfg').read_bytes() == original_cfg, 'experimental flow changed config')
        write_exec(loader, '#!/bin/sh\nexit 0\n')
        (checkout / 'build/host').mkdir(parents=True)
        for binary in ('utr-web.gz', 'utr-gateway-lan'):
            shutil.copy2(bundle / 'v05' / binary, checkout / 'build/host' / binary)
        trial = run([install, 'trial', str(bundle), '--confirm-stock'], opted)
        backup = Path(trial.stdout.split('private backup: ')[1].splitlines()[0])
        commit = [install, 'persist123', str(backup), '--confirm-persist123']
        remove = [install, 'uninstall123', str(backup), '--confirm-uninstall123']
        require(run(commit[:-1], opted, check=False).returncode, 'missing confirmation accepted')
        require(run(remove, opted, check=False).returncode, 'trial removed as committed')
        version.write_text('BZ.6.6.118\n')
        require(run(commit, opted, check=False).returncode, 'qualification crossed firmware gates')
        version.write_text('BZ.6.6.123\n')
        op = fake / 'tmp/utr123-operation'
        op.mkdir()
        require(run(commit, opted, check=False).returncode, 'interrupted operation ignored')
        op.rmdir()
        live_cfg = fake / 'tmp/system.cfg'
        live_cfg.write_bytes(original_cfg + b'changed=1\n')
        require(run(commit, opted, check=False).returncode, 'stale native baseline accepted')
        require(not (fake / 'sim/flash').exists(), 'stale trial wrote flash')
        # Restore this fixture to its pre-attempt snapshot for the next injection.
        live_cfg.write_bytes(original_cfg)
        shutil.rmtree(backup / 'commit')
        shutil.rmtree(op)
        cfg_mode = stat.S_IMODE(live_cfg.stat().st_mode)
        live_cfg.chmod(cfg_mode ^ 0o040)
        refused = run(commit, opted, check=False)
        require(refused.returncode and 'private baseline' in refused.stderr
                and not (fake / 'sim/flash').exists() and not cron.exists(),
                'live configuration mode drift allowed staging')
        live_cfg.chmod(cfg_mode)
        shutil.rmtree(backup / 'commit')
        shutil.rmtree(op)
        unexpected = app / 'v05/unreviewed.sh'
        unexpected.touch()
        require(run(commit, opted, check=False).returncode, 'unreviewed runtime file accepted')
        require(not (fake / 'sim/flash').exists(), 'unreviewed runtime wrote flash')
        unexpected.unlink()
        shutil.rmtree(backup / 'commit')
        shutil.rmtree(op)
        # Drive the shared reserve check with a simulated oversized measurement.
        # The real storage ceiling and reserve remain unchanged.
        mock_wc = fake / 'opt/mock/bin/wc'
        # The fixture has a fake /proc. Identify the compressed input by its gzip
        # signature without depending on kernel fd paths.
        write_exec(mock_wc, '#!/usr/bin/python3\nimport sys\ndata=sys.stdin.buffer.read()\n'
                   'print(380001 if data.startswith(bytes.fromhex("1f8b")) else len(data))\n')
        refused = run(commit, opted, check=False)
        require(refused.returncode and 'storage precheck failed' in refused.stderr, 'reserve bypassed')
        require(not cron.exists() and not (fake / 'sim/flash').exists(), 'storage refusal changed state')
        mock_wc.unlink()
        shutil.rmtree(backup / 'commit')
        shutil.rmtree(op)
        guard = ['-N UTR_RC3', '-A INPUT -j UTR_RC3',
                 '-A UTR_RC3 -i lo -j RETURN', '-A UTR_RC3 -i br-lan -j RETURN']
        guard += [f'-A UTR_RC3 -p tcp -m tcp --dport {port} -j DROP' for port in (22, 8080, 8443)]
        v05 = ['-N UTR_V05', '-A INPUT -p tcp -m tcp --dport 8443 -j UTR_V05',
               '-A UTR_V05 -s 192.168.29.0/24 -i br-lan -j ACCEPT', '-A UTR_V05 -j DROP']
        def restore_firewall():
            for family, rules in [('iptables', guard + v05), ('ip6tables', guard)]:
                (fake / 'sim' / (family + '.rules')).write_text('\n'.join(rules) + '\n')
        restore_firewall()
        rules = fake / 'sim/iptables.rules'
        ordered = rules.read_text()
        intervening = '-A INPUT -i br-lan -p tcp -m tcp --dport 8443 -j ACCEPT'
        for drift in (ordered + '-A UTR_V05 -j RETURN\n',
                      ordered.replace(v05[1], intervening + '\n' + v05[1])):
            rules.write_text(drift)
            refused = run(commit, opted, check=False)
            require(refused.returncode and 'Pre-write check failed' in refused.stderr
                    and not (fake / 'sim/flash').exists() and not cron.exists()
                    and not (backup / 'commit/verified').exists(), 'commit accepted firewall drift')
            restore_firewall()
            shutil.rmtree(backup / 'commit')
            shutil.rmtree(op)
        (fake / 'sim/fail-write').touch()
        refused = run(commit, opted, check=False)
        require(refused.returncode and 'Original flash verified' in refused.stderr and
                not (backup / 'commit/verified').exists(), 'failed write outcome: ' + refused.stderr[-400:])
        require(live_cfg.read_bytes() == original_cfg and not cron.exists(), 'RAM rollback failed')
        require(run(commit, opted, check=False).returncode, 'interrupted write retried')
        (fake / 'sim/fail-write').unlink()
        shutil.rmtree(backup / 'commit')
        shutil.rmtree(op)
        # Report success from cfgmtd -w, then return inconsistent readback.
        for fault in ('corrupt-readback', 'mode-readback'):
            corrupt = fake / 'sim' / fault
            corrupt.touch()
            refused = run(commit, opted, check=False)
            require(refused.returncode and (fake / 'sim/flash').exists(), 'readback injection missed write')
            require(not (backup / 'commit/verified').exists() and op.exists(), 'bad readback verified')
            if fault == 'mode-readback':
                journal, = op.iterdir()
                reads = list(journal.glob('read.*/system.cfg'))
                require(any(path.read_bytes() == live_cfg.read_bytes()
                            and stat.S_IMODE(path.stat().st_mode) == (cfg_mode ^ 0o040)
                            for path in reads), 'fixture did not produce metadata-only readback drift')
            require(run(remove, opted, check=False).returncode, 'uncertain flash allowed removal')
            # Restore the simulated pre-commit image, never write compensating flash.
            corrupt.unlink()
            shutil.rmtree(fake / 'sim/flash')
            live_cfg.write_bytes(original_cfg)
            cron.unlink()
            shutil.rmtree(backup / 'commit')
            shutil.rmtree(op)
        def check_late_cleanup():
            release = (fake / 'sim/ssh.log').read_text().splitlines()[-1]
            require(not op.exists(), 'successful qualification retained the lock')
            op.mkdir()
            require(run(['ssh', 'utr', release], opted, check=False).returncode and op.is_dir(),
                    'late qualification cleanup released an empty successor lock')
            journal = op / ('a' * 32)
            journal.mkdir()
            evidence = journal / 'installed.record'
            evidence.write_bytes(b'successor')
            require(run(['ssh', 'utr', release], opted, check=False).returncode
                    and evidence.read_bytes() == b'successor', 'successor journal lost')
            shutil.rmtree(op)

        # At the last rmdir, owner evidence has been removed. Model manual
        # removal of the empty parent and try the actual successor acquisition.
        acquire = next(cmd for cmd in (fake / 'sim/ssh.log').read_text().splitlines()
                       if "&& mkdir '/tmp/utr123-operation'" in cmd)
        (fake / 'sim/acquire').write_text(acquire)
        mock_rmdir = fake / 'opt/mock/bin/rmdir'
        write_exec(mock_rmdir, '#!/bin/sh\nset -eu\n/usr/bin/rmdir "$@"\n'
                   'if sh /sim/acquire; then exit 1; fi\nmkdir "$1"\n/usr/bin/rmdir "$1"\ntouch /sim/serialized-cleanup\n')
        run(commit, opted)
        require((fake / 'sim/serialized-cleanup').is_file(), 'cleanup boundary was missed')
        mock_rmdir.unlink()
        commit_release = (fake / 'sim/ssh.log').read_text().splitlines()[-1]
        check_late_cleanup()
        flash = fake / 'sim/flash'
        require_native((flash / 'system.cfg').read_text(), 'experimental commit')
        require((backup / 'commit/verified').is_file(), 'missing commit receipt')
        cfg = (flash / 'system.cfg').read_bytes()
        (flash / 'system.cfg').write_bytes(cfg.replace(b'cron.1.user=ui', b'cron.1.user=other'))
        require(run(remove, opted, check=False).returncode, 'external flash cron edit accepted')
        require((fake / 'sim/listeners-up').exists(), 'ambiguous removal stopped service')
        (flash / 'system.cfg').write_bytes(cfg)
        shutil.rmtree(backup / 'removal')
        shutil.rmtree(op)
        settings = flash / 'persistent/utr-enhanced/v05/settings'
        installed_mode = stat.S_IMODE(settings.stat().st_mode)
        require(installed_mode != 0o640, 'fixture already has drift mode')
        settings.chmod(0o640)
        refused = run(remove, opted, check=False)
        require(refused.returncode and 'private baseline' in refused.stderr
                and (app / 'service.sh').is_file(), 'preparation accepted flash mode drift')
        settings.chmod(installed_mode)
        shutil.rmtree(backup / 'removal')
        shutil.rmtree(op)
        (fake / 'sim/strict-listeners').touch()
        run(['ssh', 'utr', '/etc/persistent/utr-enhanced/service.sh'], opted)
        for family, extra in [('iptables', '-A UTR_V05 -j RETURN'),
                              ('iptables', '-A OUTPUT -g UTR_V05'), ('ip6tables', '-A OUTPUT -j UTR_RC3')]:
            rules = fake / 'sim' / (family + '.rules')
            drift = rules.read_text() + extra + '\n'
            rules.write_text(drift)
            refused = run(remove, opted, check=False)
            require(refused.returncode and 'Could not stop the owned service' in refused.stderr
                    and rules.read_text() == drift and (app / 'service.sh').exists(),
                    'firewall drift changed live rules or stopped service')
            restore_firewall()
            shutil.rmtree(backup / 'removal')
            shutil.rmtree(op)
        pid = (fake / 'sim/utr-web.pid').read_text()
        exe = fake / 'proc' / pid / 'exe'
        exe.unlink()
        exe.symlink_to('/other/utr-web')
        refused = run(remove, opted, check=False)
        require(refused.returncode and (app / 'service.sh').exists(), 'foreign listener accepted')
        os.kill(int(pid), 0)
        exe.unlink()
        exe.symlink_to('/tmp/utr-web')
        shutil.rmtree(backup / 'removal')
        shutil.rmtree(op)
        watchdog_pid = fake / 'var/run/utr-enhanced.pid'
        watchdog_pid.write_text(pid)  # Live listener, stale watchdog identity.
        tables = {path: path.read_bytes() for path in (fake / 'sim').glob('*.rules')}
        refused = run(remove, opted, check=False)
        require(refused.returncode and 'Could not stop the owned service' in refused.stderr
                and (app / 'service.sh').is_file(), 'stale watchdog disabled startup')
        for listener in ('utr-web', 'utr-gateway-lan'):
            os.kill(int((fake / 'sim' / (listener + '.pid')).read_text()), 0)
        require(all(path.read_bytes() == data for path, data in tables.items())
                and (flash / 'system.cfg').read_bytes() == cfg
                and (flash / 'persistent/utr-enhanced/service.sh').is_file(),
                'stale watchdog refusal changed firewall or flash')
        watchdog_pid.unlink()
        shutil.rmtree(backup / 'removal')
        shutil.rmtree(op)
        # A busy lock with no recorded watchdog must preserve the live service.
        listeners = {record: record.read_text() for record in
                     (fake / 'sim/utr-web.pid', fake / 'sim/utr-gateway-lan.pid')}
        watchdog_lock = fake / 'var/run/utr-enhanced.lock'
        for fault in ('lose-before-lcd', 'lose-before-stop'):
            injection = fake / 'sim' / fault
            injection.touch()
            refused = run(remove, opted, check=False)
            require(refused.returncode and (fake / 'sim/lost-journal').is_dir(),
                    'missing journal did not interrupt ' + fault)
            require((app / 'service.sh').is_file() and all(path.read_bytes() == data
                    for path, data in tables.items()) and (flash / 'system.cfg').read_bytes() == cfg
                    and not (backup / 'removal/verified').exists(), 'stale teardown mutated installation')
            for record, original_pid in listeners.items():
                require(record.read_text() == original_pid, 'stale teardown stopped a listener')
                os.kill(int(original_pid), 0)
            for marker in ('utr94-boot-once', 'utr40-display.stop'):
                require(not (fake / 'tmp' / marker).exists(), 'stale LCD handoff changed live state')
            injection.unlink()
            shutil.rmtree(fake / 'sim/lost-journal')
            shutil.rmtree(backup / 'removal')
        for lock_path in (watchdog_lock, fake / 'tmp/utr93-guard.lock'):
            with lock_path.open('a') as holder:
                fcntl.flock(holder, fcntl.LOCK_EX)
                refused = run(remove, opted, check=False)
            require(refused.returncode and 'Could not stop the owned service' in refused.stderr,
                    'removal accepted a busy teardown lock')
            require(live_cfg.read_bytes() == cfg and (flash / 'persistent/utr-enhanced').is_dir(),
                    'busy teardown lock allowed removal staging')
            require(op.exists() and not (backup / 'removal/verified').exists(),
                    'busy teardown lock released the removal journal')
            require((app / 'service.sh').is_file(), 'busy teardown lock disabled startup')
            for record, original_pid in listeners.items():
                require(record.read_text() == original_pid, 'busy teardown lock stopped a listener')
                os.kill(int(original_pid), 0)
            require(all(path.read_bytes() == data for path, data in tables.items())
                    and (flash / 'system.cfg').read_bytes() == cfg, 'lock contention changed rules or flash')
            shutil.rmtree(backup / 'removal')
            shutil.rmtree(op)
        delay = fake / 'sim/delay-web-stop'
        delay.touch()
        (fake / 'sim/fail-write').touch()
        refused = run(remove, opted, check=False)
        require(refused.returncode and 'Original flash verified' in refused.stderr,
                'refused removal lacked verified rollback')
        require((fake / 'sim/sampled-during-stop').exists() and
                not (fake / 'sim/listeners-up').exists(),
                'removal did not wait for delayed listener shutdown')
        delay.unlink()
        require(live_cfg.read_bytes() == cfg and (app / 'service.sh.disabled').exists(),
                'removal rollback lost config or enabled the stopped service')
        require(not (backup / 'removal/verified').exists() and op.exists(),
                'ambiguous removal cleared its journal')
        require(run(remove, opted, check=False).returncode, 'unverified removal retried')
        # Exercise the device recovery boundary again with the stopped image.
        journal, = op.iterdir()
        device = f'cd /tmp/utr123-operation/{journal.name} && sh qualify123-device.sh '
        run(['ssh', 'utr', device + 'stage installed'], opted)
        inject = fake / 'sim/drift-on-failure'
        inject.touch()
        refused = run(['ssh', 'utr', device + 'write installed'], opted, check=False)
        require(refused.returncode and 'Original flash verified' not in refused.stderr
                and settings.stat().st_mode & 0o777 == 0o640
                and live_cfg.read_bytes() == original_cfg and not app.exists()
                and (journal / 'removed/service.sh.disabled').exists()
                and not (backup / 'removal/verified').exists(),
                'metadata-only failed write released staged state')
        inject.unlink()
        settings.chmod(installed_mode)
        staged_settings = journal / 'removed/v05/settings'
        require(run(['ssh', 'utr', commit_release], opted, check=False).returncode
                and staged_settings.is_file(), 'late commit cleanup deleted staged removal')
        staged_settings.chmod(0o640)
        refused = run(['ssh', 'utr', device + 'cancel installed'], opted, check=False)
        require(refused.returncode and not app.exists() and live_cfg.read_bytes() == original_cfg,
                'rollback restored a staged application with different metadata')
        staged_settings.chmod(installed_mode)
        run(['ssh', 'utr', device + 'cancel installed'], opted)
        # Reload only the simulated router from its known, verified flash image.
        (fake / 'sim/fail-write').unlink()
        shutil.rmtree(app)
        shutil.copytree(flash / 'persistent/utr-enhanced', app)
        shutil.rmtree(backup / 'removal')
        shutil.rmtree(op)
        restore_firewall()
        (fake / 'sim/locked-watchdog').touch()
        run(['ssh', 'utr', 'nohup /etc/persistent/utr-enhanced/service.sh >/dev/null 2>&1 </dev/null &'], opted)
        records = [watchdog_pid, fake / 'sim/utr-web.pid', fake / 'sim/utr-gateway-lan.pid']
        deadline = time.monotonic() + 5
        while not all(record.is_file() and record.read_text().strip().isdigit() for record in records):
            require(time.monotonic() < deadline, 'watchdog and listeners failed to start')
            time.sleep(0.05)
        lock_check = ['flock', '-n', str(watchdog_lock), 'true']
        require(run(lock_check, opted, check=False).returncode == 1, 'watchdog lock was free')
        unrelated = work / 'utr-web'
        shutil.copy2(shutil.which('sleep'), unrelated)
        with subprocess.Popen([unrelated, '120']) as other:
            try:
                (fake / 'sim/unrelated.pid').write_text(str(other.pid))
                run(remove, opted)
                check_late_cleanup()
                require(other.poll() is None, 'same-name unrelated process was signalled')
            finally:
                other.terminate()
        require((fake / 'sim/inherited-lock-held').exists(),
                'listeners did not retain the stopped watchdog lock')
        run(lock_check, opted)
        wait_listeners(fake, False)
        for listener in ('utr-web', 'utr-gateway-lan'):
            require(not (fake / 'sim' / (listener + '.pid')).exists(), listener + ' survived removal')
        require((flash / 'system.cfg').read_bytes() == original_cfg, 'removal changed native bytes')
        require(not (flash / 'persistent/utr-enhanced').exists(), 'removal left persistent app')
        for family in ('iptables', 'ip6tables'):
            require(not (fake / 'sim' / (family + '.rules')).read_text().strip(),
                    family + ' retained owned rules')
        require((backup / 'removal/verified').is_file(), 'missing removal receipt')
        print('PASS simulated BZ.6.6.123 opt-in, refusal, rollback, readback and owned removal')


def main():
    audit_credential_consumers()
    require(len(P2) == 100 and len(SECRET) == 64 and len(NATIVE) == 14, 'fixture lengths drifted')
    sample = 'cron.status=disabled\n' + '\n'.join(NATIVE) + '\nradio.hide24=0\n'
    with tempfile.TemporaryDirectory() as scratch:
        src = Path(scratch) / 'in'
        dst = Path(scratch) / 'out'
        src.write_text(sample)
        subprocess.run([sys.executable, str(ROOT / 'tools/stock-config90.py'), 'add', str(src), str(dst)], check=True, capture_output=True, text=True)
        added = dst.read_text()
        require_native(added, 'stock-config90 add')
        slot = 'disabled'
        src.write_text(added)
        subprocess.run([sys.executable, str(ROOT / 'tools/stock-config90.py'), 'remove', str(src), str(dst), slot], check=True, capture_output=True, text=True)
        require_native(dst.read_text(), 'stock-config90 remove')
        require('radio.hide24=0' in dst.read_text(), 'stock-config90 dropped a non-cron line')
    with tempfile.TemporaryDirectory() as raw:
        work = Path(raw)
        fake = work / 'router'
        bundle = work / 'bundle'
        bins = work / 'bin'
        fake.mkdir()
        bins.mkdir()
        prepare_fake(fake)
        build_bundle(bundle)
        env = host_bin(fake, bins)
        install = str(ROOT / 'install.sh')
        original_cfg = (fake / 'tmp/system.cfg').read_bytes()
        stale = fake / 'tmp/utr90-removed/utr-enhanced'
        stale.mkdir(parents=True)
        (stale / 'sentinel').write_text('rc4-removal\n')
        older = fake / 'tmp/utr90-removed.previous/utr-enhanced'
        older.mkdir(parents=True)
        (older / 'sentinel').write_text('older-removal\n')
        home = Path(env['HOME'])
        run([install, 'check'], env)
        unowned = run([install, 'remove', '--confirm-remove'], env, check=False)
        require(unowned.returncode != 0 and 'does not own' in unowned.stderr, unowned.stderr)
        require_sentinels(fake)
        run([install, 'trial', str(bundle), '--confirm-stock'], env)
        assert_migrated(fake, home)
        require(not (fake / 'sim/flash').exists(), 'trial wrote flash')
        require(not (fake / 'etc/persistent/utr-enhanced/stock90-cron').exists(), 'trial wrote the cron marker')
        require_native((fake / 'tmp/system.cfg').read_text(), 'trial')
        require((fake / 'tmp/system.cfg').read_bytes() == original_cfg, 'trial rewrote system.cfg')
        require_sentinels(fake)
        blocked = run([install, 'check'], env, check=False)
        require(blocked.returncode != 0 and 'Stock check failed' in blocked.stderr, blocked.stderr)
        # trial, remove, trial, remove, then a third trial. No reboot between them.
        for expected in (1, 2):
            removed = run([install, 'remove', '--confirm-remove'], env)
            require('PASS listeners removed' in removed.stdout, removed.stderr)
            require(not (fake / 'etc/persistent/utr-enhanced').exists(), 'removal left the application directory')
            wait_listeners(fake, False)
            require(not (fake / 'sim/flash').exists(), 'uncommitted removal wrote flash')
            require_native((fake / 'tmp/system.cfg').read_text(), 'removal %s' % expected)
            require_sentinels(fake)
            fresh = [p for p in backup_dirs(fake) if p.name not in ('utr90-removed', 'utr90-removed.previous')]
            require(len(fresh) == expected, 'expected %s new removal backups, found %s' % (expected, [p.name for p in fresh]))
            require((fresh[-1] / 'utr-enhanced/stock90-owner').is_file(), 'new backup does not hold the removed installation')
            checked = run([install, 'check'], env)
            require('PASS stock preflight' in checked.stdout, checked.stderr)
            run([install, 'trial', str(bundle), '--confirm-stock'], env)
            require(auth_temps(fake) == [], 'verify_web left auth or dashboard files after trial')
            require_native((fake / 'tmp/system.cfg').read_text(), 'later trial')
            require_sentinels(fake)
        token = (fake / 'etc/persistent/utr-enhanced/v05/auth-token').read_bytes()
        (fake / 'sim/fail-write').write_text('1\n')
        refused = run([install, 'commit', '--confirm-flash'], env, check=False)
        require(refused.returncode != 0, 'refused flash write still exited 0')
        require('Flash write failed' in refused.stderr, refused.stderr)
        require('Bad token format' not in refused.stdout + refused.stderr, 'commit still rejects the verifier')
        require('Loopback dashboard authentication failed' not in refused.stdout + refused.stderr, refused.stderr)
        require('PASS certificate-verified HTTPS, loopback dashboard, and listener bindings' in refused.stdout, 'refused commit did not verify the dashboard')
        require('PASS flash readback' not in refused.stdout, 'failed cfgmtd still reported readback')
        require((fake / 'tmp/system.cfg').read_bytes() == original_cfg, 'failed cfgmtd left the new system.cfg in place')
        require(not (fake / 'sim/flash').exists(), 'failed cfgmtd kept a flash snapshot')
        require(not (fake / 'etc/persistent/utr-enhanced/stock90-cron').exists(), 'failed commit left the cron marker')
        require((fake / 'sim/listeners-up').is_file(), 'failed commit stopped the service')
        require_sentinels(fake)
        require(auth_temps(fake) == [], 'failed commit left auth or dashboard files')
        (fake / 'sim/fail-write').unlink()
        committed = run([install, 'commit', '--confirm-flash'], env)
        require('PASS flash readback' in committed.stdout, 'commit did not read flash back')
        flash_token = (fake / 'sim/flash/persistent/utr-enhanced/v05/auth-token').read_bytes()
        flash_secret = (fake / 'sim/flash/persistent/utr-enhanced/v05/auth-secret').read_bytes()
        require(flash_token == token and flash_secret == SECRET, 'flash readback bytes differ from the live verifier or secret')
        flashed_cfg = (fake / 'sim/flash/system.cfg').read_text()
        require_native(flashed_cfg, 'flash readback')
        require_native((fake / 'tmp/system.cfg').read_text(), 'commit')
        require('cron.1.job.1.cmd=/etc/persistent/utr-enhanced/service.sh' in flashed_cfg, 'cron command missing from flash')
        require_sentinels(fake)
        writes = (fake / 'sim/cfgmtd.log').read_text().count('-w')
        # Reboot restores the flashed tree and drops runtime listeners.
        stamp = fake / 'sim/listeners-up'
        stamp.unlink()
        for child in (fake / 'tmp').iterdir():
            if child.is_dir():
                shutil.rmtree(child)
            else:
                child.unlink()
        live = fake / 'etc/persistent'
        shutil.rmtree(live)
        shutil.copytree(fake / 'sim/flash/persistent', live)
        (fake / 'tmp/system.cfg').write_bytes((fake / 'sim/flash/system.cfg').read_bytes())
        require(not stamp.exists(), 'listeners stayed up across the simulated reboot')
        run([bins / 'ssh', '-T', 'utr', '/etc/persistent/utr-enhanced/service.sh'], env)
        require(stamp.exists(), 'service.sh did not restart listeners after reboot')
        require((live / 'utr-enhanced/v05/auth-token').read_bytes() == P2, 'reboot did not restore the verifier')
        require((live / 'utr-enhanced/v05/auth-secret').read_bytes() == SECRET, 'reboot did not restore auth-secret')
        require_native((fake / 'tmp/system.cfg').read_text(), 'reboot')
        again = run([install, 'commit', '--confirm-flash'], env, check=False)
        require(again.returncode != 0, 'second commit ignored the existing cron marker')
        require('Commit refused' in again.stderr and 'stock90-cron' in again.stderr, again.stderr)
        require('PASS certificate-verified HTTPS, loopback dashboard, and listener bindings' in again.stdout, 'post-reboot verification failed')
        require('Bad token format' not in again.stdout + again.stderr, 'post-reboot verification rejected the verifier')
        require('PASS flash readback' not in again.stdout, 'second commit wrote flash again')
        require((fake / 'sim/cfgmtd.log').read_text().count('-w') == writes, 'post-reboot commit called cfgmtd -w')
        curl_log = (fake / 'sim/curl.log').read_text()
        require('lan authorization' not in curl_log, 'installer sent Authorization to the LAN listener')
        require('lan secret' not in curl_log, 'installer sent auth-secret to the LAN listener')
        require('loop verifier' not in curl_log and 'loop reject' not in curl_log, 'loopback auth was rejected during the install')
        require(curl_log.count('lan 303') >= 6 and curl_log.count('loop ok') >= 6, curl_log)
        # Negative: the verifier and a wrong secret are not the loopback credential.
        curl = str(fake / 'opt/mock/bin/curl')
        neg = os.environ.copy()
        neg['MOCK_ROOT'] = str(fake)
        wrong = work / 'wrong.cfg'
        wrong.write_text('header = "X-UTR-Auth: %s"\n' % ('22' * 32))
        os.chmod(wrong, 0o600)
        proc = subprocess.run([curl, '-K', str(wrong), '-o', str(work / 'body'), '-w', '%{http_code}', 'http://127.0.0.1:8080/'], env=neg, text=True, capture_output=True, check=True)
        require(proc.stdout.strip() == '401', 'wrong secret was accepted')
        verifier = work / 'verifier.cfg'
        verifier.write_text('header = "X-UTR-Auth: %s"\n' % P2.decode())
        os.chmod(verifier, 0o600)
        proc = subprocess.run([curl, '-K', str(verifier), '-o', str(work / 'body'), '-w', '%{http_code}', 'http://127.0.0.1:8080/'], env=neg, text=True, capture_output=True, check=True)
        require(proc.stdout.strip() == '401', 'stored verifier was accepted on loopback')
        good = work / 'good.cfg'
        good.write_text('header = "X-UTR-Auth: %s"\n' % SECRET.decode())
        os.chmod(good, 0o600)
        body = work / 'page'
        proc = subprocess.run([curl, '-K', str(good), '-o', str(body), '-w', '%{http_code}', 'http://127.0.0.1:8080/'], env=neg, text=True, capture_output=True, check=True)
        require(proc.stdout.strip() == '200' and b'0.9 Beta 4' in body.read_bytes(), 'valid loopback secret did not return the dashboard')
        proc = subprocess.run([curl, '-H', 'X-UTR-Auth: ' + SECRET.decode(), '-o', '/dev/null', '-w', '%{http_code}', 'https://192.168.29.1:8443/'], env=neg, text=True, capture_output=True, check=True)
        require(proc.stdout.strip() == '401', 'auth-secret was accepted on the LAN listener')
        secret_path = fake / 'etc/persistent/utr-enhanced/v05/auth-secret'
        secret_path.rename(secret_path.with_name('auth-secret.aside'))
        remote = stock_loopback()
        missing = run([bins / 'ssh', '-T', 'utr', remote], env, check=False)
        require(missing.returncode != 0, 'missing auth-secret still authenticated')
        require(auth_temps(fake) == [], 'failed loopback auth left secret or dashboard files')
        secret_path.with_name('auth-secret.aside').rename(secret_path)
        require(secret_leaks(fake, home, SECRET) is None, 'negative checks left auth-secret outside the router files')
        (fake / 'etc/persistent/utr-enhanced/txn-marker').write_text('this-transaction\n')
        flash_before = (fake / 'sim/flash/system.cfg').read_bytes()
        cfg_before = (fake / 'tmp/system.cfg').read_bytes()
        (fake / 'sim/fail-write').write_text('1\n')
        failed_remove = run([install, 'remove', '--confirm-remove'], env, check=False)
        require(failed_remove.returncode != 0, 'refused removal still exited 0')
        match = re.search(r'/tmp/utr90-removed\.[A-Za-z0-9]+', failed_remove.stderr)
        require(match, failed_remove.stderr)
        used = match.group(0)
        require('Restored this installation from %s/utr-enhanced' % used in failed_remove.stderr, failed_remove.stderr)
        backup = fake / used.lstrip('/')
        require(backup.is_dir(), 'rollback deleted the transaction backup')
        require(not (backup / 'utr-enhanced').exists(), 'rollback left the installation in the backup')
        require((fake / 'etc/persistent/utr-enhanced/txn-marker').read_text() == 'this-transaction\n', 'rollback restored a different tree')
        require((fake / 'etc/persistent/utr-enhanced/service.sh').is_file(), 'rollback did not restore service.sh')
        require(not (fake / 'etc/persistent/utr-enhanced/service.sh.disabled').exists(), 'rollback left the service disabled')
        wait_listeners(fake, True)
        require((fake / 'tmp/system.cfg').read_bytes() == cfg_before, 'rollback restored the wrong system.cfg')
        require((fake / 'sim/flash/system.cfg').read_bytes() == flash_before, 'refused removal changed flash')
        require_native((fake / 'tmp/system.cfg').read_text(), 'failed removal')
        (fake / 'sim/fail-write').unlink()
        finished = run([install, 'remove', '--confirm-remove'], env)
        require('PASS listeners removed' in finished.stdout, finished.stderr)
        require(not (fake / 'etc/persistent/utr-enhanced').exists(), 'committed removal left the application directory')
        wait_listeners(fake, False)
        require(not (fake / 'sim/flash/persistent/utr-enhanced').exists(), 'flash still contains the application')
        require_native((fake / 'sim/flash/system.cfg').read_text(), 'removal flash readback')
        require_native((fake / 'tmp/system.cfg').read_text(), 'removal')
        require('/etc/persistent/utr-enhanced/service.sh' not in (fake / 'sim/flash/system.cfg').read_text(), 'removal left the service command in flash')
        held = [p for p in backup_dirs(fake) if (p / 'utr-enhanced/txn-marker').is_file()]
        require(len(held) == 1, 'committed removal did not keep the archived installation')
        checked = run([install, 'check'], env)
        require('PASS stock preflight' in checked.stdout, checked.stderr)
        run([install, 'trial', str(bundle), '--confirm-stock'], env)
        run([install, 'remove', '--confirm-remove'], env)
        wait_listeners(fake, False)
        require(not (fake / 'etc/persistent/utr-enhanced').exists(), 'post-commit trial removal left the directory')
        require_native((fake / 'tmp/system.cfg').read_text(), 'post-commit trial removal')
        require(not (fake / 'sim/flash/persistent/utr-enhanced').exists(), 'post-commit trial removal wrote the application to flash')
    print('PASS simulated stock trial, removal, commit, rollback, flash readback, and reboot')


def stock_loopback():
    text = (ROOT / 'tools/stock90.sh').read_text()
    start = text.index("result=$(r 'set -euo pipefail\n")
    body = text[start + len("result=$(r '"):]
    end = body.index("\n') || fail 'Loopback dashboard authentication failed'")
    return body[:end]


if __name__ == '__main__':
    experimental_trial()
    main()
