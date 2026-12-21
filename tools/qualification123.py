"""Prepare the exact comparisons used for a single BZ.6.6.123 trial."""
import hashlib
import os
import re
import stat
import sys
import tarfile
from pathlib import Path

RUNTIME = ('action.sh apply.sh connect20.sh display30.sh health09.sh lcd-recover40.sh '
           'recovery11.sh scan11.sh scan20.sh status.sh tools30.sh utr-gateway-lan utr-web.gz').split()


def hashes(path, names):
    result = {}
    for line in path.read_text().splitlines():
        digest, name = line.split('  ')
        if name in result or not re.fullmatch('[a-f0-9]{64}', digest):
            raise ValueError('invalid trial digest')
        result[name] = digest
    if set(result) != set(names):
        raise ValueError('unexpected trial manifest')
    return result


def prepare(backup, stage, repo):
    if backup.stat().st_uid != os.getuid() or backup.stat().st_mode & 0o077:
        raise ValueError('trial backup must be private to this owner')
    names = ('system.cfg', 'system.cfg.meta', 'persistent.tar.gz', 'generated.sha256', 'runtime.sha256',
             'auth.sha256', 'utr.crt', 'admin-password')
    baseline = hashes(backup / 'baseline.sha256', names)
    for name in names:
        path = backup / name
        info = path.lstat()
        if (not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077 or info.st_uid != os.getuid()
                or info.st_size == 0 or hashlib.sha256(path.read_bytes()).hexdigest() != baseline[name]):
            raise ValueError('incomplete or changed private trial backup')
    hashes(backup / 'auth.sha256', ['v05/auth-token', 'v05/auth-secret'])
    records = hashes(backup / 'runtime.sha256', ['service.sh', *('v05/' + n for n in RUNTIME)])
    for name, digest in records.items():
        if name.endswith('.sh'):
            source = (repo / 'web' if name.endswith('/lcd-recover40.sh') else
                      repo / 'src/runtime') / Path(name).name
        else:
            source = repo / 'build/host' / Path(name).name
        if hashlib.sha256(source.read_bytes()).hexdigest() != digest:
            raise ValueError('checkout or local build differs from trial')
    records['v05/service.sh'] = records['service.sh']
    records.update(hashes(backup / 'generated.sha256',
                          ['stock90-owner', 'v05/settings', 'v05/utr.key', 'v05/utr.crt']))
    (stage / 'files.sha256').write_text(''.join(f'{v}  {k}\n' for k, v in records.items()))

    seen = set()
    with tarfile.open(backup / 'persistent.tar.gz', 'r:gz') as archive:
        for entry in archive:
            parts = entry.name.split('/')
            if (parts[0] != 'persistent' or not all(re.fullmatch(r'[\w.-]+', p) and
                    p not in ('.', '..') for p in parts) or parts[1:2] == ['utr-enhanced']
                    or entry.name in seen or not (entry.isfile() or entry.isdir())):
                raise ValueError('ambiguous private baseline archive')
            seen.add(entry.name)
    if 'persistent' not in seen:
        raise ValueError('empty private baseline archive')

    native = (backup / 'system.cfg').read_bytes()
    if (b'/etc/persistent/utr-enhanced' in native or not native.endswith(b'\n')
            or b'\r' in native or b'\0' in native or
            not all(re.search(rb'^' + family + rb'\.\d+\.', native, re.M)
                    for family in (b'iptables', b'ip6tables'))):
        raise ValueError('unreviewed native configuration format or missing firewall family')
    cron = [s for s in native.splitlines() if s.lstrip().startswith(b'cron.')]
    if cron not in ([], [b'cron.status=disabled'], [b'cron.status=enabled']):
        raise ValueError('existing or ambiguous cron configuration')
    data = native + b'cron.status=enabled\n' if not cron else b''.join(
        b'cron.status=enabled\n' if line == b'cron.status=disabled\n' else line
        for line in native.splitlines(keepends=True))
    data += (b'cron.1.status=enabled\ncron.1.user=ui\ncron.1.job.1.status=enabled\n'
             b'cron.1.job.1.schedule=* * * * *\ncron.1.job.1.cmd=/etc/persistent/utr-enhanced/service.sh\n')
    (stage / 'installed.cfg').write_bytes(data)


if __name__ == '__main__':
    prepare(*(Path(p) for p in sys.argv[1:]))
