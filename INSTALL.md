# Install the prebuilt UTR Enhanced archive

For a temporary trial on standard UTR firmware `BZ.6.6.123`, build the current source checkout and follow the [experimental opt-in and removal procedure](BUILD.md#experimental-bz66123-trial). The temporary trial has owner hardware evidence. Persistent installation, reboot and owned uninstall remain experimental under the [owner qualification procedure](BUILD.md#bz66123-persistent-qualification-owner-only).

This guide installs the prebuilt archive from tag [v0.9.0-beta.3](https://github.com/Wnt2Fly/utr-enhanced/releases/tag/v0.9.0-beta.3) on a standard UniFi Travel Router. The dashboard inside that archive says 0.9 Beta 3. The installer banner says 0.9 Public Beta 3.

[v0.9.0-beta.4](https://github.com/Wnt2Fly/utr-enhanced/releases/tag/v0.9.0-beta.4) is the later prerelease and is source only. A git checkout of that tag has no installer archive. Its dashboard label is 0.9 Beta 4. Hardware qualification of Beta 4 is not done. To compile that tree, use [BUILD.md](BUILD.md). Licensing clearance is still required before any binary publication.

Run the `install.sh` that is inside the Beta 3 archive. Leave the superseded [v0.9.0-beta.2](https://github.com/Wnt2Fly/utr-enhanced/releases/tag/v0.9.0-beta.2) archive unused, and do not replace this `install.sh` with a copy from another commit.

Commands are marked **Host** or **Router**. Host means the computer you are installing from. Router means a shell on the UTR.

The archive packages the corrected installer that was already on `main`. That installer had one recorded lifecycle on firmware `BZ.6.6.118` before this archive was built. This archive itself was not run on a router. That earlier result is summarized under [This archive and the superseded Beta 2 archive](#this-archive-and-the-superseded-beta-2-archive). It is not a new physical run of this download.

The supported migration from a stock-owned install is removal, then a fresh install. There is no in-place upgrade. Use a spare router and keep physical access.

Install questions go to [Q&A](https://github.com/Wnt2Fly/utr-enhanced/discussions/categories/q-a). Feature suggestions go to [Ideas](https://github.com/Wnt2Fly/utr-enhanced/discussions/categories/ideas). Bugs that you can already describe go to [Issues](https://github.com/Wnt2Fly/utr-enhanced/issues). Vulnerability reports follow [SECURITY.md](SECURITY.md).

## Will uninstall put the router back exactly?

No. `./install.sh remove --confirm-remove` removes an install this archive created. It does not make the router identical to the moment before trial.

Enhanced does not replace stock Ubiquiti firmware. The installer checks that `/etc/version` is `BZ.6.6.118`. It does not write a firmware image.

**Host**, from the extracted archive directory:

```bash
./install.sh remove --confirm-remove
```

The command refuses an install this stock installer does not own. Success ends with:

```text
PASS listeners removed. Native configuration changes explicitly made during usage are not reverted. Reboot to reset runtime driver settings.
```

If the trial was never saved to flash, the script also prints:

```text
Trial removed; flash readback checked.
```

What that command removes:

- The Enhanced directory, after moving it to a new `/tmp/utr90-removed.XXXXXX` directory on the router. That directory is mode `0700`. It holds the removed tree, and a failed flash write puts that tree back from it. It stays after success until you delete it or `/tmp` is cleared. Another removal uses a different directory. Removal does not delete `/etc/dropbear/authorized_keys` or `/etc/persistent/.ssh/authorized_keys`, and it does not copy the private backup back. The superseded `v0.9.0-beta.2` archive used a fixed `/tmp/utr90-removed` path and refused a second removal while that path existed. This archive does not.
- The Enhanced service and the dashboard listeners. The script then requires that nothing is listening on ports 8443 or 8080.
- The startup job this installer added at commit, and the saved cron status from before that job. Other lines in the router's configuration file stay.
- Its firewall rules, on both IPv4 and IPv6, when those rules still match what Enhanced installed. If they do not match, removal stops.

What it leaves in place:

- Settings you changed while using Enhanced, including Save settings to flash and changes from the UniFi app. The success line says those native changes are not reverted.
- Files outside the Enhanced directory, including SSH keys already on the router. Removal does not copy the pre-trial files back over them.
- Stock firmware. Nothing in this command replaces it or restores a different firmware.

Reboot, which this command does not do for you, clears temporary runtime driver settings that were not saved. It does not restore the pre-install configuration. After you restart the router, repeat the check below.

The private backup is created at trial, on your computer, before the Enhanced directory is created. The directory is mode `0700`:

```text
~/utr-private-backups/stock90-YYYYMMDD-HHMMSS-PID/
```

| File | What it is |
|---|---|
| `system.cfg` | The router's `/tmp/system.cfg` at the start of trial. |
| `persistent.tar.gz` | A gzip archive of `/etc/persistent` at the start of trial. The script checks that the gzip file is intact. |
| `admin-password` | The dashboard password generated during trial. It is not a previous router password. |
| `utr.crt` | The certificate generated during trial. |

`persistent.tar.gz` is the pre-install tree. `auth-secret` is created later on the router. `utr.key` stays on the router, mode `0600`. Each trial makes a new directory. Delete a directory under `~/utr-private-backups/` yourself when you no longer need that password. Nothing prunes them. Disk encryption, if you want it, is your own tool. The installer does not require one.

The installer has no command that copies `system.cfg` and `persistent.tar.gz` back onto the router. That copy-back is not a verified restore. If the flash write during removal fails, this archive puts the Enhanced directory back, restores the configuration file it was about to write, and starts the service again. It does not apply the private backup. That path has not been validated as an exact return to the pre-install router.

Factory reset is the router's own reset. This installer does not run it. Factory reset removes the router's existing configuration, not only Enhanced. Use it when you intend to erase that configuration. It is not the next step after a normal uninstall.

**Host**, after the success line. This is the same directory and listener check the installer just made:

```bash
ssh -o BatchMode=yes utr 'test ! -e /etc/persistent/utr-enhanced; echo dir:$?; netstat -lnt | grep -E ":(8443|8080)[[:space:]]" || echo listeners-clear'
```

Expected output:

```text
dir:0
listeners-clear
```

`dir:0` means the Enhanced directory is gone. `listeners-clear` means ports 8443 and 8080 are not listening. Opening `https://192.168.29.1:8443/` in a browser should not load the dashboard. If that page loads, removal did not finish.

This archive's removal has not had its own hardware run. The corrected installer this archive packages completed removal once on firmware `BZ.6.6.118`. That run is not a test that the router matched the private backup, and it is not a run of this archive.

## 1. Supported hardware and firmware

| Check | Required |
|---|---|
| Hardware | Standard UniFi Travel Router. UTR-LR and other UniFi devices are not supported. |
| Firmware | `BZ.6.6.118`, exactly, in `/etc/version`. |
| LAN | `192.168.29.1/24` on `br-lan`. |
| Partition | `mtd10` reported as the `cfg` partition in the layout the installer matches. |

Other firmware fails preflight. Compatibility notes are in [docs/COMPATIBILITY.md](docs/COMPATIBILITY.md).

## 2. Windows 11 with WSL2

Install Ubuntu in WSL2, then install the commands the installer looks up. This repository names Ubuntu 24.04 / WSL2 as a developer environment. These package commands were not run on Windows for this guide.

**Host** (Ubuntu shell inside WSL2):

```bash
sudo apt-get update
sudo apt-get install -y openssh-client python3 curl openssl coreutils gzip ca-certificates
```

`openssh-client` provides `ssh` and `scp`. `coreutils` provides `cmp`. The installer also requires `bash`, which Ubuntu already provides. It calls `scp -O`. A client without that option cannot run the copy step.

Do the rest of this guide in that Ubuntu shell, on a network that can reach `192.168.29.1`. WSL2 mirrored or bridged networking is a Windows setting. This guide does not validate a particular WSL network mode.

## 3. Native Linux

On Debian or Ubuntu the package command is the same as the WSL section. Other distributions need `bash`, `ssh`, `scp` (with `-O`), `python3`, `curl`, `openssl`, `gzip`, and `cmp` on `PATH`. Package names outside Debian and Ubuntu were not checked for this guide.

The installer refuses to continue if any of those commands is missing. The message is `Missing dependency:` and the command name.

## 4. macOS

macOS is an intended host in the published archive's README. It has not been tested, and it is not a hardware-validated installer host.

You need the same commands on `PATH`: `bash`, `ssh`, `scp` with `-O`, `python3`, `curl`, `openssl` with `req -addext`, `gzip`, and `cmp`. If `sha256sum` is absent, the checksum step below includes the `shasum` form. Do not treat a successful checksum on a Mac as a test of trial, commit, or removal.

## 5. Enable SSH on the router

UTR Enhanced needs SSH as user `ui` with uid 0. The installer uses `BatchMode` and will not prompt for a password.

This repository's notes identify UniFi Android **10.33.2** as the app build used when SSH was enabled for development. In that app the path was: select the Travel Router, open Device Authentication, enable SSH, and set a unique password. Menu wording can differ. iOS was not validated. Do not install an untrusted or modified app package. An app downgrade is not a router firmware downgrade.

A UniFi Android 10.37.1 community release note says SSH authentication was added on the Device Updates & Settings screen. This project has not confirmed that screen on hardware. If the app you have does not show an SSH control, stop. Do not guess a hidden menu.

After SSH is enabled, connect the computer to the router's LAN.

## 6. Dedicated SSH key

**Host:**

```bash
install -d -m 700 "$HOME/.ssh"
ssh-keygen -t ed25519 -f "$HOME/.ssh/utr-enhanced" -N ""
```

That writes a dedicated key with an empty passphrase so later `BatchMode` SSH can succeed without an agent prompt. The key type was not confirmed against stock Dropbear for this guide. If the router rejects it, stop and do not continue with password prompts. The installer will not accept them.

Install the public key only after the password login in the next section works. The paths below are the Dropbear files Enhanced reads and writes (`/etc/dropbear/authorized_keys` and `/etc/persistent/.ssh/authorized_keys`). The key-install command in this guide has not been run on a router for this page.

**Host** (one public line, appended on the router):

```bash
ssh -o BatchMode=no ui@192.168.29.1 'umask 077; mkdir -p /etc/dropbear /etc/persistent/.ssh; cat >> /etc/dropbear/authorized_keys; cat >> /etc/persistent/.ssh/authorized_keys' < "$HOME/.ssh/utr-enhanced.pub"
```

Use the device SSH password for that one connection. Then set modes.

**Router:**

```sh
chmod 700 /etc/dropbear /etc/persistent/.ssh
chmod 600 /etc/dropbear/authorized_keys /etc/persistent/.ssh/authorized_keys
```

To revoke a key later, delete that line from both files. Enhanced copies a persistent line back onto the runtime file when the runtime file is missing it, and it keeps a runtime line that is no longer in the persistent file. Editing only one file does not revoke the key. Removal does not delete either file.

## 7. Host key and the `utr` alias

Learn the host key before you trust it.

**Host:**

```bash
ssh-keyscan -T 5 192.168.29.1
```

On the first interactive connection, OpenSSH prints a fingerprint. Compare it with the `ssh-keyscan` output. Do not disable host-key checking.

**Host:**

```bash
cat >> "$HOME/.ssh/config" <<'EOF'
Host utr
    HostName 192.168.29.1
    User ui
    IdentityFile ~/.ssh/utr-enhanced
    IdentitiesOnly yes
EOF
chmod 600 "$HOME/.ssh/config"
```

If you already have a `Host utr` block, edit that block instead of appending a second one. Another alias is allowed. The installer reads `UTR_TARGET` and defaults to `utr`. The alias may contain only letters, digits, `_`, `.`, `@`, and `-`.

If Dropbear requires older algorithms, add those options only on this `Host utr` block, and only after the fingerprint matches. This guide does not list algorithm names. None were recorded as required.

## 8. Passwordless root-equivalent SSH

**Host:**

```bash
ssh -o BatchMode=yes utr 'id -u'
```

Expected output:

```text
0
```

`0` means the session is uid 0. Anything else is not a successful check. Password prompts mean the key is not in use. `Permission denied` means the key was rejected. `Connection refused` or a timeout means SSH is not reachable at `192.168.29.1`. Fix this before download. See [Troubleshooting](#troubleshooting).

## 9. Download the prebuilt installer

Download only `v0.9.0-beta.3`. `v0.9.0-beta.4` is source only and has no installer asset. `v0.9.0-beta.2` is still online and is superseded. [BUILD.md](BUILD.md) is how to compile from this git tree. Beta 3 does not include a separate source tarball. Licensing clearance is still required before a later binary publication.

**Host:**

```bash
mkdir -p "$HOME/utr-enhanced-download"
cd "$HOME/utr-enhanced-download"
curl -fL -o SHA256SUMS "https://github.com/Wnt2Fly/utr-enhanced/releases/download/v0.9.0-beta.3/SHA256SUMS"
curl -fL -o utr-enhanced-beta3.tar.gz "https://github.com/Wnt2Fly/utr-enhanced/releases/download/v0.9.0-beta.3/utr-enhanced-beta3.tar.gz"
```

## 10. SHA256 verification

**Host** (Linux, or anywhere `sha256sum` exists):

```bash
grep '  utr-enhanced-beta3.tar.gz$' SHA256SUMS | sha256sum -c -
```

**Host** (macOS, if `sha256sum` is not installed):

```bash
grep '  utr-enhanced-beta3.tar.gz$' SHA256SUMS | shasum -a 256 -c -
```

Expected output:

```text
utr-enhanced-beta3.tar.gz: OK
```

`SHA256SUMS` on this release lists `utr-enhanced-beta3.tar.gz`. A mismatch means stop. Do not extract that file.

The checksum recorded for `utr-enhanced-beta3.tar.gz` is `dabd2190601b918cbdec38bbd706e73fb9c506e765766f03336058f89e488f72`.

A match is integrity of the file against `SHA256SUMS`. It is not a signature and it does not identify the publisher. Two host rebuilds that match are reproducibility. They are not CI provenance. The quality workflow does not build this archive.

## 11. Extract

**Host:**

```bash
tar -xzf utr-enhanced-beta3.tar.gz
cd utr-enhanced-beta3
```

The archive contains `install.sh`, `tools/stock90.sh`, `tools/stock-config90.py`, `tools/runtime-manifest.py`, `tools/storage-budget.sh`, `runtime/` (including `v05/lcd-recover40.sh`), `licenses/`, `LICENSE`, `RELINK.md`, and a short `README.md`. It does not include a separate source tarball. `runtime/SHA256SUMS` is the manifest the trial compares. Check it before trial.

**Host:**

```bash
( cd runtime && sha256sum -c SHA256SUMS )
```

Expected result: every listed file prints `OK`. On macOS, if `sha256sum` is absent, this inner check was not given a tested substitute. Do not skip it by renaming files.

## 12. Installer preflight

The computer must still be on the router LAN. `UTR_TARGET` defaults to `utr`.

**Host:**

```bash
./install.sh check
```

Expected output:

```text
PASS stock preflight
```

That command checks root, firmware `BZ.6.6.118`, the cfg partition, `192.168.29.1/24` on `br-lan`, stock tools, and a clean device: no `/etc/persistent/utr-enhanced`, no `UTR_V05` or `UTR_RC3` chain on IPv4 or IPv6, no listener on 8443 or 8080, and no persistent reference to the application. A firmware or LAN failure prints `Stock preflight failed:`. A device that is already occupied prints `Stock check failed:`. The checks you can run by hand are under [Troubleshooting](#troubleshooting).

## 13. Temporary trial

Trial copies the runtime, generates a password and a self-signed certificate, saves a private backup, and starts the service. It does not itself call `cfgmtd` to commit. Do not use Save settings to flash, do not reboot, and do not change native settings during the trial. A native save can persist the trial anyway.

**Host:**

```bash
./install.sh trial runtime --confirm-stock
```

On success the script prints two lines. The first is:

```text
Trial running; password and private backup: /home/you/utr-private-backups/stock90-YYYYMMDD-HHMMSS-PID
```

The second is:

```text
Do not click Save settings to flash during trial. Commit or discard using this tool. Reboot normally discards trial unless another native operation saves flash.
```

Before those lines, a successful web check prints:

```text
PASS certificate-verified HTTPS, loopback dashboard, and listener bindings
```

The storage line looks like:

```text
Storage projection: N bytes; with reserve: M / 400000 bytes
```

`N` is the measured archive plus configuration. `M` is `N` plus a 20,000-byte reserve. The script stops when `M` is greater than `400000`. There is no separate success word for that line.

The backup directory is mode `0700` under `~/utr-private-backups/`. The files are mode `0600`: `admin-password`, `utr.crt`, `system.cfg`, and `persistent.tar.gz`. `auth-secret` and `utr.key` are not in that folder. Do not publish that directory. Delete old directories yourself. The installer does not prune them.

If the script prints `Trial failed...`, go to [Removal and a failed install](#18-removal-and-a-failed-install). Do not reboot first.

## 14. Print the generated admin password

The trial command is the command that creates the password. It does not have a second subcommand that prints only the password. The password is the file `admin-password` in the directory named on the `Trial running` line.

**Host:**

```bash
BACKUP=/home/you/utr-private-backups/stock90-YYYYMMDD-HHMMSS-PID
cat "$BACKUP/admin-password"
```

Replace the path with the one the trial printed. The username is `admin`. The file is the password. The published script creates it with `openssl rand -hex 24`.

## 15. HTTPS certificate

The trial certificate is self-signed RSA 2048. It lasts 365 days. The subject is `/CN=UTR Enhanced Local` and the subject alternative name is `IP:192.168.29.1`. Those values are what `tools/stock90.sh` passes to `openssl req`. The key is unencrypted so the gateway can start unattended. On the router the key is mode `0600`. The workstation backup receives `utr.crt` and does not receive `utr.key`.

**Host:**

```bash
openssl x509 -in "$BACKUP/utr.crt" -noout -subject -ext subjectAltName -fingerprint -sha256
curl --cacert "$BACKUP/utr.crt" --silent --show-error --output /dev/null --write-out '%{http_code}\n' --connect-timeout 5 --max-time 30 "https://192.168.29.1:8443/"
```

Expected `curl` output:

```text
303
```

`303` is the unauthenticated redirect the installer requires. A certificate error means the file and the router certificate differ, or curl is not using `--cacert`. Do not pass `-k` or an insecure flag. The browser warning in the next step is expected until you compare fingerprints.

## 16. Dashboard login, then commit

On the host's browser, open `https://192.168.29.1:8443/`. The warning is for this self-signed certificate. Compare the SHA-256 fingerprint with the `openssl x509 -fingerprint -sha256` line before you continue. This guide does not give click paths for a particular browser.

Log in as `admin` with the contents of `admin-password`. The page should identify itself as 0.9 Beta 3.

Exercise the pages you care about before commit. Do not use Save settings to flash.

**Host:**

```bash
./install.sh commit --confirm-flash
```

Expected final line:

```text
PASS flash readback. Reboot validation still required.
```

This archive checks the dashboard on the router through the loopback `auth-secret` header `X-UTR-Auth`. It does not send that secret to `192.168.29.1`, and it does not send the on-disk `p2$` verifier as an HTTPS Basic password. The superseded `v0.9.0-beta.2` archive can still stop with `Bad token format`. Do not use that archive for a new install.

Commit refuses to continue when `stock90-cron` already records a cron change. The message is `Commit refused: stock90-cron already records a cron change.` A previous `/tmp/utr90-removed.XXXXXX` directory does not block trial or commit. That directory is a removal backup, not this installation.

## 17. Reboot and startup

This installer does not reboot the router. After `PASS flash readback`, restart the router. The recorded lifecycle for the corrected installer, before this archive was built, included a warm reboot and a cold power cycle on `BZ.6.6.118`. This download was not that run.

When SSH works again:

**Host:**

```bash
ssh -o BatchMode=yes utr 'id -u; cat /etc/version'
curl --cacert "$BACKUP/utr.crt" --silent --show-error --output /dev/null --write-out '%{http_code}\n' --connect-timeout 5 --max-time 30 "https://192.168.29.1:8443/"
```

Expected: uid `0`, firmware `BZ.6.6.118`, and HTTP `303`. Then log in again in the browser. The published installer does not print a post-reboot pass line. `tools/reboot90.sh` is a development-unit script. It is not this install path.

Listeners the service is supposed to bind are HTTP on `127.0.0.1:8080` and HTTPS on `192.168.29.1:8443`. You can check the LAN listener from the host with the curl command above. Checking the loopback listener requires a router shell and is part of the installer's own `verify_web`, which already ran before commit.

## 18. Removal and a failed install

The uninstall command, the success lines, and the checks afterward are in [Will uninstall put the router back exactly?](#will-uninstall-put-the-router-back-exactly).

If trial fails after it has created the application directory, the script prints:

```text
Trial failed. Do not save or reboot until checking the private backup and running stock90.sh remove --confirm-remove if the owned directory exists.
```

Use `./install.sh remove --confirm-remove` from the archive directory. Keep the private backup. If removal fails, do not restore another router's backup and do not factory-reset as an automatic next step. More recovery limits are in [docs/RECOVERY.md](docs/RECOVERY.md).

## This archive and the superseded Beta 2 archive

| | This archive, `v0.9.0-beta.3` | Superseded `v0.9.0-beta.2` |
|---|---|---|
| Commit check | Loopback `auth-secret` with `X-UTR-Auth` on the router. The secret is not sent to `192.168.29.1` | Sends `auth-token` as Basic and can stop with `Bad token format` |
| Storage line | `Storage projection:` against a 400,000-byte budget and a 20,000-byte reserve | `Archive + config + reserve: N / 350000` |
| `lcd-recover40.sh` | In `runtime/v05/` and required | Not in that archive |
| Removal directory | A new `/tmp/utr90-removed.XXXXXX` each time. A failed flash write puts that installation back | Fixed `/tmp/utr90-removed` |
| Hardware lifecycle | Not run as this archive. The behavior it packages had one BZ.6.6.118 lifecycle before the archive was built | Not that run |

On that earlier corrected-installer run, native IPv4 and IPv6 firewall configuration matched the factory-reset baseline, seven native `ip6tables.*` entries stayed, both guards reported protected, and the listeners stayed on `127.0.0.1:8080` and `192.168.29.1:8443`. Enhanced started from cron. Browser authentication passed. Six steady-state IPv4 and IPv6 WAN management port tests passed. Warm and cold boots passed with zero observed successful WAN IPv6 SSH connections. The current Enhanced install, removal, reinstall, and flash persistence kept all native firewall entries. `REG-WAN-SSH-BOOT` is an open historical finding and was not reproduced on that hardware-tested configuration. Cause and attribution remain undetermined. No disclosure process is underway. Polling cannot exclude short windows. The current-tree statement is [docs/WAN-BOOT-SSH.md](docs/WAN-BOOT-SSH.md).

Those sentences are the hardware record for the installer this archive packages. They are not a run of the Beta 3 file itself.

## Troubleshooting

### SSH authentication

- `Connection refused` or timeout: the computer is not on the router LAN, SSH is not enabled, or the address is not `192.168.29.1`.
- `Permission denied` with `BatchMode=yes`: the public key is not in the Dropbear file, the mode is too open, or `IdentityFile` is wrong.
- `id -u` prints something other than `0`: this installer will not use that account.
- Host-key mismatch: stop. Do not accept a changed key until you know why it changed.

**Host:**

```bash
ssh -o BatchMode=yes -v utr 'id -u'
```

Use the verbose log to see which key was offered. Do not post that log if it contains addresses you do not want public.

### Missing prerequisites

**Host:**

```bash
for c in bash ssh scp python3 curl openssl gzip cmp; do command -v "$c" || echo "missing $c"; done
scp -O 2>&1 | head -n 2
openssl req -help 2>&1 | grep -q addext && echo 'openssl req -addext: present'
```

`Missing dependency:` from `install.sh` names the command to install. `scp -O` must be accepted as an option. This check does not log into the router.

### Wrong firmware or LAN

**Host:**

```bash
ssh -o BatchMode=yes utr 'id -u; cat /etc/version; ip -4 addr show dev br-lan'
```

Expected: `0`, then `BZ.6.6.118`, and an address line containing `192.168.29.1/24`. Preflight also requires `/usr/etc/utr_api.sh`, `/dev/fb0`, `cmp`, `gzip`, `cfgmtd`, `iptables`, and `nohup` on the router. The published script does not print which of those failed.

### Storage limit

Trial and commit print `Storage projection: N bytes; with reserve: M / 400000 bytes` and stop when `M` is greater than `400000`. Nothing in this guide raises that limit. Do not pass a flag that skips the `cfgmtd` size check. The superseded Beta 2 archive used a 350,000-byte line. See [BUILD.md](BUILD.md).

### Certificate errors

- `curl` without `--cacert` fails because the certificate is self-signed. Repeat the command in [HTTPS certificate](#15-https-certificate).
- Subject or SAN does not match `/CN=UTR Enhanced Local` and `IP:192.168.29.1`: stop. Do not log in to a different certificate.
- `Certificate-verified HTTPS did not become ready`: the listener did not return `303` with that CA file within the installer's wait. Check that trial got as far as starting the service, and that you are curling `192.168.29.1` from the LAN.

### Failed preflight or a dirty device

`./install.sh check` must print `PASS stock preflight`. If it exits with no line, either the firmware/LAN preflight failed or an application directory, firewall chain, listener, or persistent reference is already present. This stock installer will not adopt an existing developer install.

**Host:**

```bash
ssh -o BatchMode=yes utr 'test ! -e /etc/persistent/utr-enhanced && echo "no application directory" || echo "application directory exists"'
```

If a previous published removal left `/tmp/utr90-removed`, commit and a later removal stop until that directory is gone. Do not delete it unless you understand that it is the only on-router copy of the removed tree. The private backup on the host is separate.

### Lost connectivity

Trial and commit can interrupt management if a firewall or service step fails halfway. Keep the LAN cable or local Wi-Fi path, and keep physical access. Do not reboot while a failed trial still owns `/etc/persistent/utr-enhanced` unless you have already decided to use the removal command and you still have SSH. If SSH is gone, this guide has no further remote step. Use the router's own recovery for the firmware you are running. This project does not document a Ubiquiti factory-reset procedure, and removal is not that procedure.
