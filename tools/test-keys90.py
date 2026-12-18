#!/usr/bin/env python3
"""authorized_keys is rebuilt, and the uplink passphrase stays off argv."""
from pathlib import Path
import shutil, signal, subprocess, tempfile, os
ROOT = Path(__file__).resolve().parents[1]

V06 = r'''#!/bin/sh
# Restore persistent developer public keys to Dropbear's runtime location.
K=/etc/persistent/.ssh/authorized_keys
if [ -s "$K" ]; then
 mkdir -p /etc/dropbear
 umask 077
 touch /etc/dropbear/authorized_keys
 while IFS= read -r key; do
  [ -n "$key" ] || continue
  grep -Fqx "$key" /etc/dropbear/authorized_keys || printf '%s\n' "$key" >> /etc/dropbear/authorized_keys
 done < "$K"
 chmod 600 /etc/dropbear/authorized_keys
fi
echo kept
'''
V20 = r'''#!/bin/sh
echo apply
# Retry key restoration after native initialization; never replace unrelated keys.
K=/etc/persistent/.ssh/authorized_keys
if [ -s "$K" ]; then
 umask 077
 mkdir -p /etc/dropbear
 touch /etc/dropbear/authorized_keys
 while IFS= read -r key; do
  [ -n "$key" ] || continue
  grep -Fqx "$key" /etc/dropbear/authorized_keys || printf '%s\n' "$key" >> /etc/dropbear/authorized_keys
 done < "$K"
 chmod 600 /etc/dropbear/authorized_keys
fi
'''
SERVICE = r'''#!/bin/sh
B=/etc/persistent/utr-enhanced/v05
while true; do
 "$B/apply.sh"
 # Listener is additionally bound to br-lan; if firewall setup fails, stop it.
 sleep 5
done
'''
CONNECT = r'''#!/bin/sh
set -eu
if [ -n "$psk" ]; then
 timeout 15 syswrapper.sh utr-api wireless-uplink-connect-64 "$ssid" "$psk" >/dev/null 2>&1
else
 timeout 15 syswrapper.sh utr-api wireless-uplink-connect-64 "$ssid" >/dev/null 2>&1
fi
'''

def run(cmd, **kw):
    r = subprocess.run(cmd, capture_output=True, text=True, **kw)
    assert r.returncode == 0, (cmd, r.returncode, r.stdout, r.stderr)
    return r

with tempfile.TemporaryDirectory() as d:
    d = Path(d)
    keys = ROOT / 'web/patch-keys90.py'
    svc = d / 'service.sh'
    svc.write_text(V06)
    run(['python3', str(keys), str(svc)])
    text = svc.read_text()
    assert '>> /etc/dropbear/authorized_keys' not in text
    assert 'mv "$tmp" /etc/dropbear/authorized_keys' in text
    assert text.count('echo kept') == 1
    again = text
    run(['python3', str(keys), str(svc)])
    assert svc.read_text() == again
    run(['sh', '-n', str(svc)])
    apply = d / 'apply.sh'
    apply.write_text(V20)
    run(['python3', str(keys), '--append-if-missing', str(apply)])
    assert '>> /etc/dropbear/authorized_keys' not in apply.read_text()
    run(['python3', str(keys), '--append-if-missing', str(apply)])
    assert apply.read_text().count('mv "$tmp"') == 1
    bare = d / 'fresh.sh'
    bare.write_text('#!/bin/sh\necho only\n')
    run(['python3', str(keys), '--prepend-if-missing', str(bare)])
    assert bare.read_text().startswith('#!/bin/sh\n# Replace Dropbear')
    stuck = d / 'stuck.sh'
    stuck.write_text('#!/bin/sh\nprintf "%s\\n" "$key" >> /etc/dropbear/authorized_keys\n')
    bad = subprocess.run(['python3', str(keys), str(stuck)], capture_output=True, text=True)
    assert bad.returncode != 0

    persistent = d / 'persistent-keys'
    dropbear = d / 'dropbear'
    persistent.write_text('ssh-ed25519 AAAA user@one\n\nssh-ed25519 BBBB user@two\n')
    dropbear.mkdir()
    runtime = dropbear / 'authorized_keys'
    runtime.write_text('ssh-ed25519 AAAA user@one\nssh-ed25519 CCCC only-runtime\n')
    restore = (ROOT / 'web/restore-keys.sh').read_text()
    restore = restore.replace('/etc/persistent/.ssh/authorized_keys', str(persistent))
    restore = restore.replace('/etc/dropbear', str(dropbear))
    version = persistent.parent / "version"
    version.write_text("BZ.6.6.118\n")
    restore = restore.replace("/etc/version", str(version))
    script = d / 'restore.sh'
    script.write_text(restore)
    os.environ['UTR_KEYS_LOCK'] = str(d / 'keys.lock')
    original = runtime.read_bytes()
    version.write_text("BZ.6.6.123\n")
    run(['sh', str(script)])
    assert runtime.read_bytes() == original
    version.write_text("BZ.6.6.118\n")
    run(['sh', str(script)])
    assert runtime.read_text() == 'ssh-ed25519 AAAA user@one\nssh-ed25519 CCCC only-runtime\nssh-ed25519 BBBB user@two\n'
    run(['sh', str(script)])
    assert runtime.read_text() == 'ssh-ed25519 AAAA user@one\nssh-ed25519 CCCC only-runtime\nssh-ed25519 BBBB user@two\n'
    runtime.write_text('ssh-ed25519 CCCC only-runtime\nssh-ed25519 CCCC only-runtime\n')
    persistent.write_text('ssh-ed25519 BBBB user@two\n')
    run(['sh', str(script)])
    assert runtime.read_text() == 'ssh-ed25519 CCCC only-runtime\nssh-ed25519 BBBB user@two\n'
    persistent.write_text('')
    runtime.write_text('ssh-ed25519 CCCC only-runtime\n')
    run(['sh', str(script)])
    assert runtime.read_text() == 'ssh-ed25519 CCCC only-runtime\n'

    connect = d / 'connect20.sh'
    connect.write_text(CONNECT)
    run(['python3', str(ROOT / 'web/patch-connect20.py'), str(connect)])
    body = connect.read_text()
    assert 'syswrapper.sh utr-api wireless-uplink-connect-64 "$ssid" "$psk"' not in body
    assert '. /usr/bin/syswrapper.sh' in body
    assert 'timeout 15 syswrapper.sh utr-api wireless-uplink-connect-64 "$ssid"' in body
    run(['python3', str(ROOT / 'web/patch-connect20.py'), str(connect)])
    assert connect.read_text() == body
    run(['sh', '-n', str(connect)])

    service = d / 'watchdog.sh'
    service.write_text(SERVICE)
    run(['python3', str(ROOT / 'web/patch-service90.py'), str(service)])
    patched = service.read_text()
    assert patched.count('UTR_RC3_BOOT_BEGIN') == 1
    assert '--guard-only' in patched
    run(['python3', str(ROOT / 'web/patch-service90.py'), str(service)])
    assert service.read_text() == patched
    run(['sh', '-n', str(service)])
    other = d / 'other.sh'
    other.write_text('#!/bin/sh\necho no-anchor\n')
    warned = subprocess.run(['python3', str(ROOT / 'web/patch-service90.py'), str(other)], capture_output=True, text=True)
    assert warned.returncode == 0 and 'early-boot guard not inserted' in warned.stderr
    assert other.read_text() == '#!/bin/sh\necho no-anchor\n'

    for name in ['utr-v05-install.sh', 'utr-v06-install.sh', 'utr-v20-install.sh', 'utr-v90-install.sh', 'guard93.sh', 'restore-keys.sh']:
        run(['bash', '-n', str(ROOT / 'web' / name)])
    v05 = (ROOT / 'web/utr-v05-install.sh').read_text()
    assert 'UTR_RC3_BOOT_BEGIN' in v05 and '--guard-only' in v05
    v20 = (ROOT / 'web/utr-v20-install.sh').read_text()
    assert 'syswrapper.sh utr-api wireless-uplink-connect-64 "$ssid" "$psk"' not in v20
    assert '. /usr/bin/syswrapper.sh' in v20
    v90 = (ROOT / 'web/utr-v90-install.sh').read_text()
    assert 'X-UTR-Auth' in v90 and 'loop90_ok' in v90 and 'patch-service90.py' in v90
    assert 'guard93 apply >/tmp/utr93-guard.log 2>&1 || true' not in (ROOT / 'web/guard93.sh').read_text()
    token_re = r'''[[ "$TOKEN" =~ ^[A-Za-z0-9+/]{40,100}={0,2}$ || "$TOKEN" =~ ^(s1|p2)\$[0-9a-f]{32}\$[0-9a-f]{64}$ ]]'''
    token = 's1$' + ('ab' * 16) + '$' + ('cd' * 32)
    check = subprocess.run(['bash', '-c', 'TOKEN=$1; '+token_re, 'bash', token])
    assert check.returncode == 0, token
    hashed = 'p2$' + ('ab' * 16) + '$' + ('cd' * 32)
    assert subprocess.run(['bash', '-c', 'TOKEN=$1; '+token_re, 'bash', hashed]).returncode == 0
    bad_token = subprocess.run(['bash', '-c', 'TOKEN=$1; '+token_re, 'bash', 's1$not-a-hash'])
    assert bad_token.returncode != 0
    legacy = 'A' * 44
    assert subprocess.run(['bash', '-c', 'TOKEN=$1; '+token_re, 'bash', legacy]).returncode == 0
    assert '^(s1|p2)\\$[0-9a-f]{32}\\$[0-9a-f]{64}$' in v90

def sh_env(script, extra):
    env = os.environ.copy()
    env.pop('UTR_KEYS_CMP_MARK', None)
    env.pop('UTR_KEYS_INJECT', None)
    env.pop('UTR_KEYS_INJECT_TARGET', None)
    env.update(extra)
    return subprocess.run(['/bin/sh', str(script)], capture_output=True, text=True, env=env)

def prepare_keys(root, persistent_text, runtime_text=None):
    persistent = root / 'persistent-keys'
    dropbear = root / 'dropbear'
    dropbear.mkdir()
    persistent.write_text(persistent_text)
    runtime = dropbear / 'authorized_keys'
    if runtime_text is not None:
        runtime.write_text(runtime_text)
    restore = (ROOT / 'web/restore-keys.sh').read_text()
    restore = restore.replace('/etc/persistent/.ssh/authorized_keys', str(persistent))
    restore = restore.replace('/etc/dropbear', str(dropbear))
    version = persistent.parent / "version"
    version.write_text("BZ.6.6.118\n")
    restore = restore.replace("/etc/version", str(version))
    script = root / 'restore.sh'
    script.write_text(restore)
    return script, persistent, runtime, dropbear

def test_key_reconcile():
    source = (ROOT / 'web/restore-keys.sh').read_text()
    assert '>> /etc/dropbear/authorized_keys' not in source
    assert 'mv "$tmp" /etc/dropbear/authorized_keys' in source
    assert 'An application flock does not stop a native writer that does not take that lock.' in source
    assert 'Revoke a key by deleting that exact line from both files.' in source
    assert 'A runtime line that is absent' in source and 'from the persistent file is kept.' in source
    assert 'A persistent line that' in source and 'is missing from the runtime file is added back.' in source
    assert 'An empty persistent file does not erase the' in source
    assert 'Startup-only is not sufficient.' in source
    assert '/var/run/utr-enhanced.lock' not in source
    assert 'exec 8>>' not in source
    assert 'flock -n 8' not in source
    assert source.count('exec 7>>') == 1
    assert source.count('flock -n 7') == 1
    body = source[source.index('\n (\n'):source.index('\n ) || exit 1\n')]
    assert 'exec 7>>' in body and 'flock -n 7' in body
    assert 'mv "$tmp" /etc/dropbear/authorized_keys' in body
    code = '\n'.join(line for line in source.splitlines() if not line.startswith('#'))
    assert 'ethtool' not in code and 'iwpriv' not in code and 'sleep ' not in code
    stock = (ROOT / 'tools/stock90.sh').read_text()
    assert 'authorized_keys' not in stock
    assert '/etc/dropbear' not in stock
    assert '/etc/persistent/.ssh' not in stock

    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        lock = str(root / 'keys.lock')
        script, persistent, runtime, dropbear = prepare_keys(
            root,
            'ssh-ed25519 AAAA user@one\nssh-ed25519 BBBB user@two\n',
            'ssh-ed25519 CCCC only-runtime\n',
        )
        # Prove the parent does not keep the lock after the block returns.
        script.write_text(script.read_text() + '\nflock -n "$UTR_KEYS_LOCK" true\n')
        union = (
            'ssh-ed25519 CCCC only-runtime\n'
            'ssh-ed25519 AAAA user@one\n'
            'ssh-ed25519 BBBB user@two\n'
        )
        first = sh_env(script, {'UTR_KEYS_LOCK': lock})
        assert first.returncode == 0, (first.returncode, first.stdout, first.stderr)
        assert runtime.read_text() == union
        assert runtime.stat().st_mode & 0o777 == 0o600
        assert [p.name for p in dropbear.iterdir()] == ['authorized_keys']
        ino = runtime.stat().st_ino
        ctime = runtime.stat().st_ctime_ns
        again = sh_env(script, {'UTR_KEYS_LOCK': lock})
        assert again.returncode == 0, again.stderr
        assert runtime.read_text() == union
        assert runtime.stat().st_ino == ino
        assert runtime.stat().st_ctime_ns == ctime
        assert [p.name for p in dropbear.iterdir()] == ['authorized_keys']

        # Mode is tightened without replacing a file whose lines already match.
        os.chmod(runtime, 0o644)
        loose_ino = runtime.stat().st_ino
        fixed = sh_env(script, {'UTR_KEYS_LOCK': lock})
        assert fixed.returncode == 0, fixed.stderr
        assert runtime.stat().st_ino == loose_ino
        assert runtime.stat().st_mode & 0o777 == 0o600
        assert runtime.read_text() == union

        # Deleting BBBB from the runtime file only puts that persistent line back.
        runtime.write_text('ssh-ed25519 CCCC only-runtime\nssh-ed25519 AAAA user@one\n')
        restored = sh_env(script, {'UTR_KEYS_LOCK': lock})
        assert restored.returncode == 0, restored.stderr
        assert runtime.read_text() == union
        # Deleting AAAA from the persistent file only keeps the runtime line.
        persistent.write_text('ssh-ed25519 BBBB user@two\n')
        kept = sh_env(script, {'UTR_KEYS_LOCK': lock})
        assert kept.returncode == 0, kept.stderr
        assert runtime.read_text() == union
        # Deleting BBBB from both files revokes it. CCCC was never persistent.
        persistent.write_text('ssh-ed25519 AAAA user@one\n')
        runtime.write_text('ssh-ed25519 CCCC only-runtime\nssh-ed25519 AAAA user@one\n')
        revoked = sh_env(script, {'UTR_KEYS_LOCK': lock})
        assert revoked.returncode == 0, revoked.stderr
        assert runtime.read_text() == 'ssh-ed25519 CCCC only-runtime\nssh-ed25519 AAAA user@one\n'
        assert 'BBBB' not in runtime.read_text()

        # A later pass repairs a native replacement of the runtime file.
        runtime.write_text('ssh-ed25519 DDDD native-new\n')
        os.chmod(runtime, 0o600)
        repaired = sh_env(script, {'UTR_KEYS_LOCK': lock})
        assert repaired.returncode == 0, repaired.stderr
        assert repaired.stdout == ''
        assert runtime.read_text() == 'ssh-ed25519 DDDD native-new\nssh-ed25519 AAAA user@one\n'
        quiet = runtime.stat().st_ino
        quiet_pass = sh_env(script, {'UTR_KEYS_LOCK': lock})
        assert quiet_pass.returncode == 0
        assert runtime.stat().st_ino == quiet

        # Empty persistent file still does not erase the runtime file.
        persistent.write_text('')
        before = runtime.read_text()
        before_ino = runtime.stat().st_ino
        empty = sh_env(script, {'UTR_KEYS_LOCK': lock})
        assert empty.returncode == 0, empty.stderr
        assert runtime.read_text() == before
        assert runtime.stat().st_ino == before_ino

    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        lock = str(root / 'keys.lock')
        script, persistent, runtime, dropbear = prepare_keys(
            root,
            'ssh-ed25519 BBBB user@two\n',
            'ssh-ed25519 CCCC only-runtime\n',
        )
        held = subprocess.Popen(['flock', lock, 'sleep', '30'], start_new_session=True)
        try:
            acquired = False
            for _ in range(50):
                probe = subprocess.run(['flock', '-n', lock, 'true'])
                if probe.returncode != 0:
                    acquired = True
                    break
                subprocess.run(['sleep', '0.05'], check=True)
            assert acquired
            busy = sh_env(script, {'UTR_KEYS_LOCK': lock})
            assert busy.returncode == 0, (busy.returncode, busy.stderr)
            assert runtime.read_text() == 'ssh-ed25519 CCCC only-runtime\n'
            assert 'BBBB' not in runtime.read_text()
        finally:
            os.killpg(held.pid, signal.SIGTERM)
            held.wait(timeout=5)
        recovered = sh_env(script, {'UTR_KEYS_LOCK': lock})
        assert recovered.returncode == 0, recovered.stderr
        assert runtime.read_text() == 'ssh-ed25519 CCCC only-runtime\nssh-ed25519 BBBB user@two\n'

    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        lock = str(root / 'keys.lock')
        script, persistent, runtime, dropbear = prepare_keys(
            root,
            'ssh-ed25519 BBBB user@two\n',
            'ssh-ed25519 CCCC only-runtime\n',
        )
        bindir = root / 'bin'
        bindir.mkdir()
        for name in ['cmp', 'mkdir', 'mktemp', 'cp', 'grep', 'chmod', 'mv', 'rm', 'dirname', 'ls']:
            os.symlink(shutil.which(name), bindir / name)
        hidden = sh_env(script, {'UTR_KEYS_LOCK': lock, 'PATH': str(bindir)})
        assert hidden.returncode == 0, (hidden.returncode, hidden.stderr)
        assert runtime.read_text() == 'ssh-ed25519 CCCC only-runtime\n'
        assert '>>' not in runtime.read_text()

    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        lock = str(root / 'keys.lock')
        script, persistent, runtime, dropbear = prepare_keys(
            root,
            'ssh-ed25519 BBBB user@two\n',
            'ssh-ed25519 CCCC only-runtime\n',
        )
        bindir = root / 'bin'
        bindir.mkdir()
        for name in ['flock', 'mkdir', 'mktemp', 'cp', 'grep', 'chmod', 'mv', 'rm', 'dirname', 'ls']:
            os.symlink(shutil.which(name), bindir / name)
        hidden = sh_env(script, {'UTR_KEYS_LOCK': lock, 'PATH': str(bindir)})
        assert hidden.returncode == 0, (hidden.returncode, hidden.stderr)
        assert runtime.read_text() == 'ssh-ed25519 CCCC only-runtime\n'

    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        lock = str(root / 'keys.lock')
        script, persistent, runtime, dropbear = prepare_keys(
            root,
            'ssh-ed25519 BBBB user@two\n',
            'ssh-ed25519 CCCC only-runtime\n',
        )
        original = runtime.read_text()
        original_ino = runtime.stat().st_ino
        bindir = root / 'bin'
        bindir.mkdir()
        (bindir / 'mktemp').write_text('#!/bin/sh\nexit 1\n')
        os.chmod(bindir / 'mktemp', 0o755)
        failed = sh_env(script, {'UTR_KEYS_LOCK': lock, 'PATH': str(bindir) + ':/usr/bin:/bin'})
        assert failed.returncode != 0
        assert runtime.read_text() == original
        assert runtime.stat().st_ino == original_ino
        assert 'BBBB' not in runtime.read_text()
        assert [p.name for p in dropbear.iterdir()] == ['authorized_keys']

    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        lock = str(root / 'keys.lock')
        script, persistent, runtime, dropbear = prepare_keys(
            root,
            'ssh-ed25519 BBBB user@two\n',
            'ssh-ed25519 CCCC only-runtime\n',
        )
        bindir = root / 'bin'
        bindir.mkdir()
        mark = root / 'cmp-mark'
        shim = bindir / 'cmp'
        shim.write_text(
            '#!/bin/sh\n'
            'if [ -n "$UTR_KEYS_CMP_MARK" ] && [ ! -f "$UTR_KEYS_CMP_MARK" ]; then\n'
            ' : > "$UTR_KEYS_CMP_MARK"\n'
            ' printf "%s\\n" "$UTR_KEYS_INJECT" >> "$UTR_KEYS_INJECT_TARGET"\n'
            'fi\n'
            'exec /usr/bin/cmp "$@"\n'
        )
        os.chmod(shim, 0o755)
        raced = sh_env(script, {
            'UTR_KEYS_LOCK': lock,
            'PATH': str(bindir) + ':/usr/bin:/bin',
            'UTR_KEYS_CMP_MARK': str(mark),
            'UTR_KEYS_INJECT': 'ssh-ed25519 DDDD native-during-replace',
            'UTR_KEYS_INJECT_TARGET': str(runtime),
        })
        assert raced.returncode == 0, (raced.returncode, raced.stderr)
        assert runtime.read_text() == 'ssh-ed25519 CCCC only-runtime\nssh-ed25519 DDDD native-during-replace\n'
        assert 'BBBB' not in runtime.read_text()
        assert mark.is_file()
        follow = sh_env(script, {'UTR_KEYS_LOCK': lock})
        assert follow.returncode == 0, follow.stderr
        assert runtime.read_text() == (
            'ssh-ed25519 CCCC only-runtime\n'
            'ssh-ed25519 DDDD native-during-replace\n'
            'ssh-ed25519 BBBB user@two\n'
        )

test_key_reconcile()
print('PASS key rebuild, passphrase helper, and early-boot guard')
