#!/usr/bin/env python3
"""Host checks for the checkpoint 4 gateway scripts. No router and no real ssh."""
import hashlib
import os
import shutil
import signal
import subprocess
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LIB = ROOT / 'tools' / 'hw-gateway-swap.sh'
SCRIPTS = {
    'pie': ROOT / 'tools' / 'pr26-pie-gateway.sh',
    'exec': ROOT / 'tools' / 'pr27-bind-now.sh',
}
PASSWORD = 'CANARYPASSWORDVALUE'
SECRET = 'ab' * 20
COMMIT = '0123456789abcdef0123456789abcdef01234567'
V05_NAMES = (
    'utr-web.gz', 'utr-gateway-lan', 'status.sh', 'action.sh', 'apply.sh',
    'health09.sh', 'scan11.sh', 'recovery11.sh', 'connect20.sh', 'scan20.sh',
    'display30.sh', 'tools30.sh', 'lcd-recover40.sh',
)
MAP_OK = (
    'b6f00000-b6f05000 r-xp 00000000 00:01 1 '
    '/etc/persistent/utr-enhanced/v05/utr-gateway-lan'
)
MAP_FIXED = (
    '00010000-0001c000 r-xp 00000000 00:01 1 '
    '/etc/persistent/utr-enhanced/v05/utr-gateway-lan'
)


def require(cond, message):
    if not cond:
        raise SystemExit(message)


def sha(data):
    if isinstance(data, str):
        data = data.encode()
    return hashlib.sha256(data).hexdigest()


def write_exe(path, text):
    path.write_text(text)
    path.chmod(0o755)


def code_lines(text):
    return '\n'.join(line for line in text.splitlines() if not line.lstrip().startswith('#'))


def remote_body():
    text = LIB.read_text()
    start = "<<'REMOTE'\n"
    begin = text.find(start)
    require(begin >= 0, 'remote script missing')
    begin += len(start)
    end = text.find('\nREMOTE\n', begin)
    require(end >= 0, 'remote script unterminated')
    return text[begin:end] + '\n'


def run(home, kind, args, env_extra, bin_dir):
    env = os.environ.copy()
    env['HOME'] = str(home)
    env['PATH'] = str(bin_dir) + os.pathsep + env.get('PATH', '')
    for key in list(env):
        if key.startswith('UTR_HW_'):
            env.pop(key)
    env.update(env_extra)
    return subprocess.run(
        ['bash', str(SCRIPTS[kind]), *args],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )


def assert_secret_free(proc, label):
    blob = proc.stdout + proc.stderr
    require(PASSWORD not in blob, label + ' printed the password')
    require(SECRET not in blob, label + ' printed the loopback secret')


def build_fakes(bin_dir, state):
    write_exe(bin_dir / 'ssh', f'''#!/usr/bin/env python3
import pathlib, sys
log = pathlib.Path({str(state / "ssh.log")!r})
stdin = sys.stdin.read()
with log.open("a") as fh:
    fh.write("ARGV " + " ".join(sys.argv[1:]) + "\\n")
    fh.write(stdin)
    fh.write("\\nEND\\n")
if {PASSWORD!r} in stdin or {SECRET!r} in stdin:
    sys.exit(4)
cmd = " ".join(sys.argv)
if "rm -f /tmp/utr-gw-" in cmd:
    sys.exit(0)
spec = sys.argv[-1]
op = spec.split(":", 1)[0]
if op == "baseline" and pathlib.Path({str(state / "fail-baseline")!r}).exists():
    sys.stderr.write("FAIL: hash\\n")
    sys.exit(1)
if op == "loopback" and pathlib.Path({str(state / "fail-loopback")!r}).exists():
    sys.stdout.write("loopback code=401\\n")
    sys.exit(0)
map_line = pathlib.Path({str(state / "map-line")!r}).read_text().strip()
replies = {{
    "baseline": "iptables=protected\\nip6tables=protected\\nbaseline_ok\\n",
    "snapshot": "snapshots_ok\\n",
    "swap": "gateway_swapped\\n",
    "maps": "gateway_pid:4242\\n" + map_line + "\\nmaps_ok\\n",
    "loopback": "loopback code=200\\n",
    "restore": "gateway_pid:4242\\ngateway_restored\\nkeys_unchanged:yes\\nsettings_unchanged:yes\\niptables=protected\\nip6tables=protected\\n",
}}
if op not in replies:
    sys.stderr.write("unexpected ssh\\n")
    sys.exit(9)
sys.stdout.write(replies[op])
''')
    write_exe(bin_dir / 'scp', f'''#!/usr/bin/env python3
import pathlib, sys
pathlib.Path({str(state / "scp.log")!r}).write_text(" ".join(sys.argv[1:]) + "\\n")
sys.exit(0)
''')
    write_exe(bin_dir / 'curl', f'''#!/usr/bin/env python3
import pathlib, sys, time
args = sys.argv[1:]
log = pathlib.Path({str(state / "curl.log")!r})
codes = pathlib.Path({str(state / "codes")!r})

def flag(name):
    return args[args.index(name) + 1]

if not args or args[0] != "-q":
    sys.exit(28)
url = args[-1]
if url != "https://192.168.29.1:8443/":
    sys.exit(28)
if flag("--connect-timeout") != "5" or flag("--max-time") != "25":
    sys.exit(28)
if "--cacert" not in args:
    sys.exit(28)
with log.open("a") as fh:
    fh.write("START " + url + "\\n")
if "--config" in args:
    cfg_path = pathlib.Path(flag("--config"))
    mode = cfg_path.stat().st_mode & 0o777
    cfg = cfg_path.read_text()
    with log.open("a") as fh:
        fh.write("CFG " + str(cfg_path) + " " + oct(mode) + "\\n")
        fh.write(cfg + "\\n---\\n")
    if pathlib.Path({str(state / "block-curl")!r}).exists():
        deadline = time.time() + 30
        while time.time() < deadline:
            if pathlib.Path({str(state / "release-curl")!r}).exists():
                break
            time.sleep(0.05)
pending = codes.read_text().split()
if not pending:
    sys.exit(28)
codes.write_text("\\n".join(pending[1:]) + ("\\n" if pending[1:] else ""))
sys.stdout.write(pending[0])
''')
    write_exe(bin_dir / 'gh', f'''#!/usr/bin/env python3
import pathlib, sys
args = sys.argv[1:]
log = pathlib.Path({str(state / "gh.log")!r})
with log.open("a") as fh:
    fh.write(" ".join(args) + "\\n")

def val(flag):
    if flag not in args:
        return ""
    i = args.index(flag)
    if i + 1 >= len(args):
        return ""
    return args[i + 1]

expect_ref = pathlib.Path({str(state / "expect-ref")!r}).read_text().strip()
expect_commit = pathlib.Path({str(state / "expect-commit")!r}).read_text().strip()
if args[:2] != ["attestation", "verify"]:
    sys.exit(1)
if val("--repo") != "Wnt2Fly/utr-enhanced":
    sys.exit(1)
if val("--source-ref") != expect_ref:
    sys.exit(1)
if val("--source-digest") != expect_commit:
    sys.exit(1)
sys.exit(0)
''')
    write_exe(bin_dir / 'readelf', f'''#!/usr/bin/env python3
import pathlib, sys
profile = pathlib.Path({str(state / "profile")!r}).read_text().strip()
mode = sys.argv[1]
dyn = {{
    "pie": """  Tag        Type                         Name/Value
 0x00000001 (NEEDED)                     Shared library: [libc.so]
 0x6ffffffb (FLAGS_1)                    Flags: PIE
""",
    "bindnow-pie": """  Tag        Type                         Name/Value
 0x00000001 (NEEDED)                     Shared library: [libc.so]
 0x0000001e (FLAGS)                      BIND_NOW
 0x6ffffffb (FLAGS_1)                    Flags: NOW PIE
""",
    "exec": """  Tag        Type                         Name/Value
 0x00000001 (NEEDED)                     Shared library: [libc.so]
 0x0000001e (FLAGS)                      BIND_NOW
 0x6ffffffb (FLAGS_1)                    Flags: NOW
""",
    "pie-on-exec": """  Tag        Type                         Name/Value
 0x00000001 (NEEDED)                     Shared library: [libc.so]
 0x0000001e (FLAGS)                      BIND_NOW
 0x6ffffffb (FLAGS_1)                    Flags: NOW PIE
""",
    "libc6": """  Tag        Type                         Name/Value
 0x00000001 (NEEDED)                     Shared library: [libc.so.6]
 0x6ffffffb (FLAGS_1)                    Flags: PIE
""",
    "interp": """  Tag        Type                         Name/Value
 0x00000001 (NEEDED)                     Shared library: [libc.so]
 0x6ffffffb (FLAGS_1)                    Flags: PIE
""",
    "stack": """  Tag        Type                         Name/Value
 0x00000001 (NEEDED)                     Shared library: [libc.so]
 0x0000001e (FLAGS)                      BIND_NOW
 0x6ffffffb (FLAGS_1)                    Flags: NOW
""",
}}
headers = {{
    "pie": "  Type:                              DYN (Position-Independent Executable file)\\n",
    "bindnow-pie": "  Type:                              DYN (Position-Independent Executable file)\\n",
    "libc6": "  Type:                              DYN (Position-Independent Executable file)\\n",
    "interp": "  Type:                              DYN (Position-Independent Executable file)\\n",
    "exec": "  Type:                              EXEC (Executable file)\\n",
    "pie-on-exec": "  Type:                              EXEC (Executable file)\\n",
    "stack": "  Type:                              EXEC (Executable file)\\n",
}}
interps = {{
    "interp": "      [Requesting program interpreter: /lib/ld-linux-armhf.so.3]\\n",
}}
if mode == "-h":
    sys.stdout.write(headers[profile])
elif mode == "-d":
    sys.stdout.write(dyn[profile])
elif mode == "-l":
    sys.stdout.write(interps.get(profile, "      [Requesting program interpreter: /lib/ld-musl-arm.so.1]\\n"))
else:
    sys.exit(2)
''')
    write_exe(bin_dir / 'nm', f'''#!/usr/bin/env python3
import pathlib, sys
profile = pathlib.Path({str(state / "profile")!r}).read_text().strip()
if profile == "stack":
    sys.stdout.write("00001234 T __stack_chk_fail\\n")
    sys.exit(0)
sys.exit(1)
''')


def build_tree(home, kind):
    blobs = {
        'main': b'main-gateway',
        'gw': b'candidate-gateway-' + kind.encode(),
        'service': b'service-script',
        'apply': b'apply-script',
        'web': b'web-gzip',
        'orig_gw': b'orig-gateway',
        'orig_web': b'orig-web',
    }
    digests = {name: sha(data) for name, data in blobs.items()}
    folder = 'pr26' if kind == 'pie' else 'pr27'
    base = home / 'utr-hw' / folder
    runtime = base / 'utr-enhanced-candidate' / 'runtime'
    runtime.mkdir(parents=True)
    files = {'service.sh': blobs['service']}
    files['v05/utr-gateway-lan'] = blobs['gw']
    files['v05/utr-web.gz'] = blobs['web']
    files['v05/apply.sh'] = blobs['apply']
    for name in V05_NAMES:
        files.setdefault('v05/' + name, b'file-' + name.encode())
    lines = []
    for rel, data in files.items():
        path = runtime / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        lines.append(f'{sha(data)}  {rel}')
    require(len(lines) == 14, 'fixture manifest count')
    (runtime / 'SHA256SUMS').write_text('\n'.join(lines) + '\n')
    (base / 'utr-enhanced-candidate' / 'CANDIDATE.txt').write_text(
        f'commit: {COMMIT}\nCandidate build record\n'
    )
    tar = base / 'utr-enhanced-candidate.tar.gz'
    subprocess.run(
        ['tar', '-czf', str(tar), '-C', str(base), 'utr-enhanced-candidate'],
        check=True,
    )
    tar_hash = sha(tar.read_bytes())
    (base / 'SHA256SUMS').write_text(f'{tar_hash}  utr-enhanced-candidate.tar.gz\n')
    main_gw = home / 'utr-hw' / 'main' / 'utr-enhanced-candidate' / 'runtime' / 'v05'
    main_gw.mkdir(parents=True)
    (main_gw / 'utr-gateway-lan').write_bytes(blobs['main'])
    backup = home / 'utr-hw' / 'existing'
    backup.mkdir()
    secret = backup / 'admin-password'
    secret.write_text(PASSWORD)
    secret.chmod(0o600)
    (backup / 'utr.crt').write_text('fixture-certificate\n')
    state = home / 'state'
    state.mkdir()
    (state / 'codes').write_text('303\n200\n')
    (state / 'ssh.log').write_text('')
    (state / 'curl.log').write_text('')
    (state / 'scp.log').write_text('')
    (state / 'gh.log').write_text('')
    (state / 'map-line').write_text(MAP_OK + '\n')
    (state / 'profile').write_text('pie\n' if kind == 'pie' else 'exec\n')
    ref = 'refs/pull/26/merge' if kind == 'pie' else 'refs/pull/27/merge'
    (state / 'expect-ref').write_text(ref + '\n')
    (state / 'expect-commit').write_text(COMMIT + '\n')
    env = {
        'UTR_HW_HOST_TEST': '1',
        'UTR_HW_MAIN_HASH': digests['main'],
        'UTR_HW_GW_HASH': digests['gw'],
        'UTR_HW_GW_BYTES': str(len(blobs['gw'])),
        'UTR_HW_SERVICE_HASH': digests['service'],
        'UTR_HW_APPLY_HASH': digests['apply'],
        'UTR_HW_WEB_HASH': digests['web'],
        'UTR_HW_ORIG_GW_HASH': digests['orig_gw'],
        'UTR_HW_ORIG_WEB_HASH': digests['orig_web'],
        'UTR_HW_TAR_HASH': tar_hash,
        'UTR_HW_COMMIT': COMMIT,
    }
    return env, state


def fresh(kind):
    home = Path(tempfile.mkdtemp(prefix='hw-gateway.'))
    bin_dir = home / 'bin'
    bin_dir.mkdir()
    env, state = build_tree(home, kind)
    build_fakes(bin_dir, state)
    return home, bin_dir, env, state


def ssh_ops(state):
    ops = []
    for line in state.joinpath('ssh.log').read_text().splitlines():
        if line.startswith('ARGV '):
            ops.append(line[5:].split()[-1])
    return ops


def test_static():
    lib = LIB.read_text()
    lib_hash = sha(lib)
    require(lib_hash == '4b29e3c867b45d8898b8c5ba06e35b91806ffca3db26389dd199511e3e90e393', 'library hash drifted')
    body = remote_body()
    for kind, path in SCRIPTS.items():
        text = path.read_text()
        lines = [line for line in text.splitlines()[1:] if line.strip() and not line.lstrip().startswith('#')]
        require(lines and lines[0] == 'set +x', kind + ' trace is not disabled first')
        require('set -x' not in code_lines(text), kind + ' enables trace')
        require(f'HW_LIB_HASH={lib_hash}' in text, kind + ' library hash is not pinned')
        require('hw-gateway-swap.sh' in text, kind + ' does not use the shared library')
        require("<<'REMOTE'" not in text, kind + ' duplicated the remote script')
    pie = SCRIPTS['pie'].read_text()
    now = SCRIPTS['exec'].read_text()
    require('HW_GW_HASH=192f5612aba2e636ad264b62c3825ee142487a9a945b7849d1e5c7e2e85552e1' in pie, 'pie hash')
    require('HW_GW_BYTES=17624' in pie, 'pie size')
    require('HW_TAR_HASH=da3d3491ae76e1fc9663dc6d5c70a27432194e983ddea71bc72e469237b1e05b' in pie, 'pie tar')
    require('HW_COMMIT=dc003b2fe25c4cd452b51ec879131a602c10116a' in pie, 'pie commit')
    require('HW_SOURCE_REF=refs/pull/26/merge' in pie, 'pie ref')
    require('HW_REMOTE_TMP=utr-gw-pie' in pie and 'HW_MAP=1' in pie and 'HW_STACK=0' in pie, 'pie mode')
    require('a06a06cab836097ebbdc8f8fbc36c5ae6eb434d1a3adc1664db80f798fd9de5c' in pie, 'pie reject')
    require('HW_GW_HASH=ae80b79a6497bbc1af4ec11acc623abc71a7a135075ef3ca7741c2ff2f69de3e' in now, 'bind hash')
    require('HW_GW_BYTES=17260' in now, 'bind size')
    require('HW_TAR_HASH=26c2b3475eb14fbb0580d4b7f28be12a796517bded1180a99737a502b7b59e7e' in now, 'bind tar')
    require('HW_COMMIT=ba7ae4c9d79f2b1d28f74bc8b08f84dbaaed873d' in now, 'bind commit')
    require('HW_SOURCE_REF=refs/pull/27/merge' in now, 'bind ref')
    require('HW_REMOTE_TMP=utr-gw-now' in now and 'HW_MAP=0' in now and 'HW_STACK=1' in now, 'bind mode')
    require('192f5612aba2e636ad264b62c3825ee142487a9a945b7849d1e5c7e2e85552e1' in now, 'bind reject')
    require('f2c8b3756d347754efc53c7cf3086d577fae0eaafa36721ec9563090db607d26' in pie, 'pie does not reject pr23')
    require('f2c8b3756d347754efc53c7cf3086d577fae0eaafa36721ec9563090db607d26' in now, 'bind does not reject pr23')
    code = code_lines(lib)
    require('set +x' in lib.splitlines(), 'library trace')
    require('set -x' not in code, 'library enables trace')
    require('MAIN=551682b6412854482f50fae5c162ece73a701fa5eb0860bbd98fcb4d190b2c60' in lib, 'main hash')
    require('WEB=a30ac551409e8c3a20066eaa2c53e5aef164acbc5858813dae3924ac8aa7fd57' in lib, 'web hash')
    require('--source-digest "$HW_COMMIT"' in lib, 'attestation digest')
    require('--source-ref "$HW_SOURCE_REF"' in lib, 'attestation ref')
    require('main/extracted/utr-enhanced-candidate/runtime/v05/utr-gateway-lan' in lib, 'extracted main path')
    require('main/utr-enhanced-candidate/runtime/v05/utr-gateway-lan' in lib, 'loose main path')
    require('curl -q ' in lib, 'workstation curl can read curlrc')
    require('curl -q --silent --show-error --config "$loop_cfg"' in body, 'loopback curl ignores curlrc')
    require("trap 'exit 130' INT" in lib and "trap 'exit 143' TERM" in lib, 'signal handlers missing')
    require('trap on_exit EXIT\n' in lib, 'exit handler missing')
    require('trap on_exit EXIT INT TERM' not in lib, 'signals bypass the exit handler')
    require("trap 'exit 130' INT" in body and "trap 'exit 143' TERM" in body, 'remote signals missing')
    require('remote_cleanup' in body and 'loop_cfg' in body, 'loopback config is not trapped')
    require('evidence that this PIE file was\n# relocated' in lib, 'map check wording')
    require('not a measurement of\n# ASLR entropy' in lib, 'map check claims entropy')
    require('--connect-timeout 5' in body and '--max-time 25' in body, 'router timeouts')
    require('http://127.0.0.1:8080/' in body, 'loopback check missing')
    require('https://127.0.0.1' not in code, 'https targets loopback')
    require('auth-token' not in code, 'script handles the verifier')
    require('auth-secret' in body, 'loopback secret is not read on the router')
    require('--guard-check' in body, 'guard check missing')
    require('cfgmtd' not in code and 'sysupgrade' not in code, 'flash tool present')
    require('reboot' not in code and 'install.sh' not in code, 'reboot or installer present')
    require('--guard-only' not in code and '--guard-remove' not in code, 'guard check would change rules')
    require('CONNECT_TIMEOUT=5\n' in lib and 'MAX_TIME=25\n' in lib, 'timeouts changed')
    checked = subprocess.run(['sh', '-n'], input=body, text=True, check=False)
    require(checked.returncode == 0, 'remote script failed sh -n')
    print('static ok')


def test_library_and_usage():
    proc = subprocess.run(['bash', str(LIB)], capture_output=True, text=True, check=False)
    require(proc.returncode == 2, proc.stderr)
    for kind in ('pie', 'exec'):
        home, bin_dir, env, state = fresh(kind)
        try:
            proc = run(home, kind, [], env, bin_dir)
            require(proc.returncode == 2, proc.stderr)
            require(state.joinpath('ssh.log').read_text() == '', 'bare invocation called ssh')
        finally:
            shutil.rmtree(home)
    print('usage ok')


def test_preflight_and_run():
    for kind, dest, pass_line in (
        ('pie', 'utr:/tmp/utr-gw-pie', 'PASS pr26_pie'),
        ('exec', 'utr:/tmp/utr-gw-now', 'PASS pr27_bind_now'),
    ):
        home, bin_dir, env, state = fresh(kind)
        try:
            proc = run(home, kind, ['--preflight'], env, bin_dir)
            assert_secret_free(proc, kind + ' preflight')
            blob = proc.stdout + proc.stderr
            require(proc.returncode == 0, blob)
            require('PASS preflight' in proc.stdout, proc.stdout)
            require(pass_line not in proc.stdout, proc.stdout)
            require(state.joinpath('scp.log').read_text() == '', kind + ' preflight copied a gateway')
            require(ssh_ops(state) == [f'baseline:{dest.rsplit("/", 1)[-1]}'], ssh_ops(state))
            state.joinpath('ssh.log').write_text('')
            proc = run(home, kind, ['--run'], env, bin_dir)
            assert_secret_free(proc, kind + ' run')
            blob = proc.stdout + proc.stderr
            require(proc.returncode == 0, blob)
            for line in (
                'PASS provenance', 'PASS baseline', 'PASS snapshots', 'PASS gateway_swapped',
                'unauth code=303', 'PASS unauth', 'basic code=200', 'PASS basic',
                'loopback code=200', 'PASS loopback', 'PASS restore', pass_line,
            ):
                require(line in proc.stdout.splitlines(), kind + ' missing ' + line + '\n' + proc.stdout)
            if kind == 'pie':
                require('PASS maps' in proc.stdout.splitlines(), proc.stdout)
                require(MAP_OK in proc.stdout, proc.stdout)
            else:
                require('PASS maps' not in proc.stdout, proc.stdout)
                require('no-stack_chk' in proc.stdout.splitlines(), proc.stdout)
            other = 'PASS pr27_bind_now' if kind == 'pie' else 'PASS pr26_pie'
            require(other not in proc.stdout, 'scripts are coupled')
            scp = state.joinpath('scp.log').read_text().split()
            require(scp[0] == '-O' and scp[-1] == dest, scp)
            require('FAIL:' not in proc.stderr, proc.stderr)
            require(ssh_ops(state)[-1].startswith('restore:'), ssh_ops(state))
            curl_log = state.joinpath('curl.log').read_text()
            require(PASSWORD in curl_log, 'password never reached curl')
            require('CFG ' in curl_log, curl_log)
            for line in curl_log.splitlines():
                if line.startswith('CFG '):
                    _tag, cfg_path, cfg_mode = line.split()
                    require(cfg_mode == '0o600', line)
                    require(cfg_path.startswith('/tmp/hw-gateway.'), line)
                    require(not Path(cfg_path).exists(), 'credential file left behind')
        finally:
            shutil.rmtree(home)
    print('preflight and run ok')


def test_elf_rejects_before_ssh():
    cases = (
        ('pie', 'bindnow-pie', 'FAIL:'),
        ('pie', 'interp', 'FAIL: interpreter'),
        ('pie', 'libc6', 'FAIL: needed'),
        ('exec', 'pie-on-exec', 'FAIL: elf flags'),
        ('exec', 'stack', 'FAIL: stack protector'),
    )
    for kind, profile, needle in cases:
        home, bin_dir, env, state = fresh(kind)
        try:
            (state / 'profile').write_text(profile + '\n')
            proc = run(home, kind, ['--preflight'], env, bin_dir)
            blob = proc.stdout + proc.stderr
            require(proc.returncode != 0, blob)
            require(needle in blob, blob)
            require('PASS preflight' not in proc.stdout, proc.stdout)
            require(state.joinpath('ssh.log').read_text() == '', profile + ' called ssh')
            require(state.joinpath('scp.log').read_text() == '', profile + ' copied a gateway')
        finally:
            shutil.rmtree(home)
    print('elf rejects ok')


def test_fixed_base_restores():
    home, bin_dir, env, state = fresh('pie')
    try:
        (state / 'map-line').write_text(MAP_FIXED + '\n')
        proc = run(home, 'pie', ['--run'], env, bin_dir)
        blob = proc.stdout + proc.stderr
        require(proc.returncode != 0, blob)
        require('FAIL: pie base' in blob, blob)
        require(MAP_FIXED in proc.stdout, proc.stdout)
        require('PASS pr26_pie' not in proc.stdout, proc.stdout)
        require('PASS restore' in proc.stdout, proc.stdout)
        require(ssh_ops(state)[-1].startswith('restore:'), ssh_ops(state))
        require('utr-gw-now' not in state.joinpath('scp.log').read_text(), 'pie copied the other gateway')
    finally:
        shutil.rmtree(home)
    print('fixed base ok')


def test_failed_http_and_loopback_restore():
    home, bin_dir, env, state = fresh('exec')
    try:
        (state / 'codes').write_text('500\n')
        proc = run(home, 'exec', ['--run'], env, bin_dir)
        assert_secret_free(proc, 'bad http')
        blob = proc.stdout + proc.stderr
        require(proc.returncode != 0, blob)
        require('FAIL: unauth' in blob, blob)
        require('PASS pr27_bind_now' not in proc.stdout, proc.stdout)
        require('PASS restore' in proc.stdout, proc.stdout)
        require('FAIL: skipped basic' in proc.stderr, proc.stderr)
        require(ssh_ops(state)[-1].startswith('restore:'), ssh_ops(state))
    finally:
        shutil.rmtree(home)
    home, bin_dir, env, state = fresh('pie')
    try:
        (state / 'fail-loopback').write_text('1')
        proc = run(home, 'pie', ['--run'], env, bin_dir)
        blob = proc.stdout + proc.stderr
        require(proc.returncode != 0, blob)
        require('FAIL: loopback' in blob, blob)
        require('PASS pr26_pie' not in proc.stdout, proc.stdout)
        require('PASS restore' in proc.stdout, proc.stdout)
        require(ssh_ops(state)[-1].startswith('restore:'), ssh_ops(state))
    finally:
        shutil.rmtree(home)
    print('failed checks restore ok')


def test_baseline_stops_before_copy():
    home, bin_dir, env, state = fresh('exec')
    try:
        (state / 'fail-baseline').write_text('1')
        proc = run(home, 'exec', ['--run'], env, bin_dir)
        blob = proc.stdout + proc.stderr
        require(proc.returncode != 0, blob)
        require('FAIL: baseline' in blob, blob)
        require(state.joinpath('scp.log').read_text() == '', 'bad baseline copied a gateway')
        require(ssh_ops(state) == ['baseline:utr-gw-now'], ssh_ops(state))
        require('PASS restore' not in proc.stdout, proc.stdout)
    finally:
        shutil.rmtree(home)
    print('baseline stop ok')


def test_bad_archive_and_main_do_not_call_ssh():
    home, bin_dir, env, state = fresh('pie')
    try:
        env['UTR_HW_TAR_HASH'] = '0' * 64
        proc = run(home, 'pie', ['--preflight'], env, bin_dir)
        require(proc.returncode != 0, proc.stderr)
        require('FAIL: checksum list' in proc.stderr, proc.stderr)
        require(state.joinpath('ssh.log').read_text() == '', 'bad tar called ssh')
        gateway = home / 'utr-hw' / 'pr26' / 'utr-enhanced-candidate' / 'runtime' / 'v05' / 'utr-gateway-lan'
        gateway.unlink()
        gateway.symlink_to('/tmp/not-a-gateway')
        env['UTR_HW_TAR_HASH'] = build_tree_tar_hash(home)
        state.joinpath('ssh.log').write_text('')
        proc = run(home, 'pie', ['--preflight'], env, bin_dir)
        require(proc.returncode != 0, proc.stdout + proc.stderr)
        require(state.joinpath('ssh.log').read_text() == '', 'symlink called ssh')
    finally:
        shutil.rmtree(home)
    home, bin_dir, env, state = fresh('exec')
    try:
        main = home / 'utr-hw' / 'main' / 'utr-enhanced-candidate' / 'runtime' / 'v05' / 'utr-gateway-lan'
        main.write_bytes(b'wrong-main-gateway')
        proc = run(home, 'exec', ['--preflight'], env, bin_dir)
        require(proc.returncode != 0, proc.stderr)
        require('FAIL: main gateway hash' in proc.stderr, proc.stderr)
        require(state.joinpath('ssh.log').read_text() == '', 'bad main gateway called ssh')
    finally:
        shutil.rmtree(home)
    print('bad archive ok')


def build_tree_tar_hash(home):
    tar = home / 'utr-hw' / 'pr26' / 'utr-enhanced-candidate.tar.gz'
    return sha(tar.read_bytes())


def test_password_escaping():
    home, bin_dir, env, state = fresh('pie')
    try:
        secret = 'p"a\\b\n'
        password = home / 'utr-hw' / 'existing' / 'admin-password'
        password.write_bytes(secret.encode())
        password.chmod(0o600)
        proc = run(home, 'pie', ['--run'], env, bin_dir)
        blob = proc.stdout + proc.stderr
        require(proc.returncode == 0, blob)
        require('p"a\\b' not in blob, 'escaped password reached the output')
        curl_log = state.joinpath('curl.log').read_text()
        require('user = "admin:p\\"a\\\\b"' in curl_log, curl_log)
    finally:
        shutil.rmtree(home)
    print('password escaping ok')


def test_interrupt_restores():
    home, bin_dir, env, state = fresh('exec')
    proc = None
    try:
        (state / 'block-curl').write_text('1')
        popen_env = os.environ.copy()
        popen_env['HOME'] = str(home)
        popen_env['PATH'] = str(bin_dir) + os.pathsep + popen_env.get('PATH', '')
        for key in list(popen_env):
            if key.startswith('UTR_HW_'):
                popen_env.pop(key)
        popen_env.update(env)
        proc = subprocess.Popen(
            ['bash', str(SCRIPTS['exec']), '--run'],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env=popen_env,
            start_new_session=True,
        )
        deadline = time.time() + 10
        while time.time() < deadline:
            if 'CFG ' in state.joinpath('curl.log').read_text():
                break
            if proc.poll() is not None:
                break
            time.sleep(0.05)
        require('CFG ' in state.joinpath('curl.log').read_text(), 'authenticated curl did not start')
        os.killpg(proc.pid, signal.SIGTERM)
        stdout, stderr = proc.communicate(timeout=10)
        require(proc.returncode != 0, stdout + stderr)
        require('PASS pr27_bind_now' not in stdout, stdout)
        require(ssh_ops(state)[-1].startswith('restore:'), ssh_ops(state))
        require('PASS restore' in stdout, stdout + stderr)
        for line in state.joinpath('curl.log').read_text().splitlines():
            if line.startswith('CFG '):
                require(not Path(line.split()[1]).exists(), 'interrupt left a credential file')
    finally:
        if proc is not None and proc.poll() is None:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.wait(timeout=5)
        shutil.rmtree(home)
    print('interrupt restores ok')


def test_host_test_guard():
    home = Path(tempfile.mkdtemp(prefix='hw-gateway-guard.'))
    try:
        (home / 'utr-hw').mkdir()
        env = os.environ.copy()
        env['HOME'] = str(home)
        env['UTR_HW_HOST_TEST'] = '1'
        proc = subprocess.run(
            ['bash', str(SCRIPTS['pie']), '--preflight'],
            capture_output=True,
            text=True,
            env=env,
            check=False,
        )
        require(proc.returncode != 0, proc.stderr)
        require('FAIL: host test' in proc.stderr, proc.stderr)
    finally:
        shutil.rmtree(home)
    print('host test guard ok')


def router_fakes(bin_dir):
    write_exe(bin_dir / 'netstat', '''#!/bin/sh
echo 'tcp 0 0 192.168.29.1:8443 0.0.0.0:* LISTEN'
echo 'tcp 0 0 127.0.0.1:8080 0.0.0.0:* LISTEN'
''')
    write_exe(bin_dir / 'pidof', '''#!/bin/sh
echo 4242
''')
    write_exe(bin_dir / 'killall', '''#!/bin/sh
exit 0
''')
    write_exe(bin_dir / 'sleep', '''#!/bin/sh
exit 0
''')
    write_exe(bin_dir / 'curl', r'''#!/usr/bin/env python3
import os, sys, time
from pathlib import Path
args = sys.argv[1:]

def flag(name):
    return args[args.index(name) + 1]

if not args or args[0] != '-q':
    sys.exit(9)
if flag('--connect-timeout') != '5' or flag('--max-time') != '25':
    sys.exit(9)
if 'http://127.0.0.1:8080/' not in args:
    sys.exit(9)
cfg = Path(flag('--config'))
text = cfg.read_text()
secret = Path(os.environ['REMOTE_SECRET']).read_text()
if 'X-UTR-Auth' not in text or secret not in text:
    sys.exit(9)
if (cfg.stat().st_mode & 0o777) != 0o600:
    sys.exit(9)
if os.environ.get('REMOTE_CURL_HOLD') == '1':
    Path(os.environ['REMOTE_CURL_MARK']).write_text(str(cfg))
    time.sleep(30)
else:
    Path(os.environ['REMOTE_CURL_MARK']).write_text('ran')
sys.stdout.write('200')
''')


def put(path, data, mode=0o644):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data if isinstance(data, bytes) else data.encode())
    path.chmod(mode)


def run_remote(root, op, blobs, bin_dir, mark, secret_path):
    spec = op + ':utr-gw-pie'
    args = [
        sha(blobs['main']), sha(blobs['gw']), sha(blobs['service']), sha(blobs['apply']),
        sha(blobs['web']), sha(blobs['orig_gw']), sha(blobs['orig_web']), str(root), spec,
    ]
    env = os.environ.copy()
    env['PATH'] = str(bin_dir) + os.pathsep + env.get('PATH', '')
    env['REMOTE_SECRET'] = str(secret_path)
    env['REMOTE_CURL_MARK'] = str(mark)
    return subprocess.run(
        ['sh', '-s', '--', *args],
        input=remote_body(),
        text=True,
        capture_output=True,
        env=env,
        check=False,
    )


def test_remote_router_script():
    home = Path(tempfile.mkdtemp(prefix='hw-gateway-remote.'))
    try:
        bin_dir = home / 'bin'
        bin_dir.mkdir()
        router_fakes(bin_dir)
        blobs = {
            'main': b'main-gateway',
            'gw': b'candidate-gateway',
            'service': b'service-script',
            'apply': b'apply-script',
            'web': b'web-gzip',
            'orig_gw': b'orig-gateway',
            'orig_web': b'orig-web',
        }
        root = home / 'router'
        base = root / 'etc' / 'persistent' / 'utr-enhanced'
        put(base / 'v05' / 'utr-gateway-lan', blobs['main'], 0o700)
        put(base / 'v05' / 'utr-web.gz', blobs['web'])
        put(base / 'v05' / 'service.sh', blobs['service'], 0o755)
        put(base / 'v05' / 'apply.sh', blobs['apply'], 0o755)
        put(base / 'v05' / 'settings', b'settings-v1')
        secret = base / 'v05' / 'auth-secret'
        put(secret, SECRET + '\n', 0o600)
        put(base / 'v05' / 'health09.sh', b'''#!/bin/sh
if [ "$1" != "--guard-check" ]; then
  echo bad-guard >&2
  exit 2
fi
echo iptables=protected
echo ip6tables=protected
exit 0
''', 0o755)
        put(base / 'service.sh', blobs['service'], 0o755)
        put(root / 'etc' / 'version', b'BZ.6.6.118\n')
        put(root / 'etc' / 'dropbear' / 'authorized_keys', b'ssh-ed25519 AAAA fixture\n', 0o600)
        put(root / 'etc' / 'persistent' / '.ssh' / 'authorized_keys', b'ssh-ed25519 AAAA fixture\n', 0o600)
        put(root / 'tmp' / 'utr-gw-main', blobs['main'], 0o700)
        put(root / 'tmp' / 'utr-hw-orig-gateway', blobs['orig_gw'], 0o700)
        put(root / 'tmp' / 'utr-hw-orig-web.gz', blobs['orig_web'])
        put(root / 'tmp' / 'utr-gw-pie', blobs['gw'], 0o700)
        put(root / 'proc' / '4242' / 'maps', MAP_OK + '\n')
        mark = home / 'curl-mark'
        gateway = base / 'v05' / 'utr-gateway-lan'
        health = base / 'v05' / 'health09.sh'

        ok = run_remote(root, 'baseline', blobs, bin_dir, mark, secret)
        require(ok.returncode == 0, ok.stdout + ok.stderr)
        require('baseline_ok' in ok.stdout.splitlines(), ok.stdout)
        require('iptables=protected' in ok.stdout.splitlines(), ok.stdout)
        require('ip6tables=protected' in ok.stdout.splitlines(), ok.stdout)
        saved = health.read_bytes()
        health.write_text('#!/bin/sh\necho iptables=unverified\necho ip6tables=protected\nexit 1\n')
        health.chmod(0o755)
        bad = run_remote(root, 'baseline', blobs, bin_dir, mark, secret)
        require(bad.returncode != 0, 'an unverified guard was accepted')
        require(gateway.read_bytes() == blobs['main'], 'a failed guard check changed the gateway')
        health.write_bytes(saved)
        health.chmod(0o755)

        put(root / 'tmp' / 'utr-gw-pie', b'not-the-candidate', 0o700)
        snap = run_remote(root, 'snapshot', blobs, bin_dir, mark, secret)
        require(snap.returncode == 0 and 'snapshots_ok' in snap.stdout, snap.stderr)
        rejected = run_remote(root, 'swap', blobs, bin_dir, mark, secret)
        require(rejected.returncode != 0, 'bad stage was installed')
        require('stage-rejected' in rejected.stdout, rejected.stdout)
        require(gateway.read_bytes() == blobs['main'], 'live gateway changed on a rejected stage')
        require(list(gateway.parent.glob('utr-gateway-lan.stage.*')) == [], 'stage file left behind')
        put(root / 'tmp' / 'utr-gw-pie', blobs['gw'], 0o700)
        swapped = run_remote(root, 'swap', blobs, bin_dir, mark, secret)
        require(swapped.returncode == 0, swapped.stdout + swapped.stderr)
        require(gateway.read_bytes() == blobs['gw'], 'swap did not install the candidate')
        maps = run_remote(root, 'maps', blobs, bin_dir, mark, secret)
        require(maps.returncode == 0, maps.stdout + maps.stderr)
        require('maps_ok' in maps.stdout.splitlines(), maps.stdout)
        require('b6f00000-b6f05000' in maps.stdout, maps.stdout)

        secret.write_text('not-a-hex-secret\n')
        leaked = run_remote(root, 'loopback', blobs, bin_dir, mark, secret)
        require(leaked.returncode != 0, 'a bad secret was accepted')
        require('not-a-hex-secret' not in leaked.stdout + leaked.stderr, 'secret was printed')
        require(not mark.exists(), 'curl ran for a bad secret')
        secret.write_text(SECRET + '\n')
        secret.chmod(0o600)
        loop = run_remote(root, 'loopback', blobs, bin_dir, mark, secret)
        require(loop.returncode == 0, loop.stdout + loop.stderr)
        require('loopback code=200' in loop.stdout.splitlines(), loop.stdout)
        require(SECRET not in loop.stdout + loop.stderr, 'loopback printed the secret')
        require(mark.read_text() == 'ran', 'loopback curl did not run')
        require(list((root / 'tmp').glob('utr-hw-cfg.*')) == [], 'loopback left a config')

        put(root / 'tmp' / 'utr-gw-main', b'wrong-main', 0o700)
        refused = run_remote(root, 'restore', blobs, bin_dir, mark, secret)
        require(refused.returncode != 0, 'wrong main gateway was installed')
        require(gateway.read_bytes() == blobs['gw'], 'restore changed the gateway before the hash matched')
        put(root / 'tmp' / 'utr-gw-main', blobs['main'], 0o700)
        back = run_remote(root, 'restore', blobs, bin_dir, mark, secret)
        require(back.returncode == 0, back.stdout + back.stderr)
        for line in (
            'gateway_restored', 'keys_unchanged:yes', 'settings_unchanged:yes',
            'iptables=protected', 'ip6tables=protected',
        ):
            require(line in back.stdout.splitlines(), back.stdout)
        require(gateway.read_bytes() == blobs['main'], 'restore did not return the main gateway')
        require(not (root / 'tmp' / 'utr-gw-pie').exists(), 'candidate temp file left behind')

        mark.write_text('')
        held_env = os.environ.copy()
        held_env['PATH'] = str(bin_dir) + os.pathsep + held_env.get('PATH', '')
        held_env['REMOTE_SECRET'] = str(secret)
        held_env['REMOTE_CURL_MARK'] = str(mark)
        held_env['REMOTE_CURL_HOLD'] = '1'
        held = subprocess.Popen(
            ['sh', '-s', '--',
             sha(blobs['main']), sha(blobs['gw']), sha(blobs['service']), sha(blobs['apply']),
             sha(blobs['web']), sha(blobs['orig_gw']), sha(blobs['orig_web']), str(root),
             'loopback:utr-gw-pie'],
            text=True,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=held_env,
            start_new_session=True,
        )
        assert held.stdin is not None
        held.stdin.write(remote_body())
        held.stdin.close()
        held.stdin = None
        deadline = time.time() + 10
        cfg_path = ''
        while time.time() < deadline:
            text = mark.read_text() if mark.exists() else ''
            if text.startswith('/'):
                cfg_path = text.strip()
                break
            if held.poll() is not None:
                break
            time.sleep(0.05)
        require(cfg_path, 'interrupted loopback did not reach curl')
        require(Path(cfg_path).is_file(), 'loopback config was missing before the signal')
        os.killpg(held.pid, signal.SIGTERM)
        held_out, held_err = held.communicate(timeout=10)
        require(held.returncode != 0, held_out + held_err)
        require(not Path(cfg_path).exists(), 'interrupt left the loopback config')
        require(SECRET not in held_out + held_err, 'interrupt printed the secret')
    finally:
        proc = locals().get('held')
        if proc is not None and proc.poll() is None:
            os.killpg(proc.pid, signal.SIGTERM)
            proc.communicate(timeout=10)
        shutil.rmtree(home)
    print('remote script ok')


def main():
    test_static()
    test_library_and_usage()
    test_preflight_and_run()
    test_elf_rejects_before_ssh()
    test_fixed_base_restores()
    test_failed_http_and_loopback_restore()
    test_baseline_stops_before_copy()
    test_bad_archive_and_main_do_not_call_ssh()
    test_password_escaping()
    test_interrupt_restores()
    test_host_test_guard()
    test_remote_router_script()
    print('hw gateway swap ok')


if __name__ == '__main__':
    main()
