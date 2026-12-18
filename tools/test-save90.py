import pathlib, tempfile, subprocess, sys
patch=pathlib.Path(__file__).resolve().parents[1]/'web/save90.py'
with tempfile.TemporaryDirectory() as td:
 p=pathlib.Path(td)/'action.sh'
 p.write_text('case "$1" in\n save) tar -czf /tmp/utr-v05-save-size.tgz -C /etc persistent; cfgmtd -f /tmp/system.cfg -w -p /etc/;;\n other) echo untouched;;\nesac\n')
 subprocess.run([sys.executable,str(patch),str(p)],check=True)
 first=p.read_bytes(); assert b'other) echo untouched;;' in first and b'20000' in first and b'400000' in first and b'PRE-DEPLOYMENT ABORT' in first and b'350000' not in first and b'330000' not in first and b'cfgmtd -n' not in first
 subprocess.run([sys.executable,str(patch),str(p)],check=True); assert first==p.read_bytes()
 subprocess.run(['sh','-n',str(p)],check=True)
 version = pathlib.Path(td) / 'version'
 version.write_text('BZ.6.6.123\n')
 script = first.decode().replace('/etc/version', str(version))
 rejected = subprocess.run(['sh', '-c', script, 'action.sh', 'save'], capture_output=True, text=True)
 assert rejected.returncode and 'Dashboard flash save requires' in rejected.stdout
 p.write_text('case "$1" in\n save) echo unknown;;\nesac\n'); old=p.read_bytes(); assert subprocess.run([sys.executable,str(patch),str(p)],capture_output=True).returncode!=0; assert p.read_bytes()==old
 print('PASS original save upgrade, repeat upgrade, shell syntax, unknown implementation rejection')
