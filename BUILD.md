# Build UTR Enhanced yourself

This page is how to compile the ARM programs from this git tree and how to install a runtime directory you built. It does not use the precompiled binaries in `utr-enhanced-beta3.tar.gz`.

Tag `v0.9.0-beta.4` is the source-only prerelease. This page builds the current checkout, which can be newer than that tag. The tag attaches no installer and no runtime binary. Hardware qualification of Beta 4 is not done. A binary you compile here is not the published installer. Licensing clearance is still required before any binary publication. See [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md) and [docs/RELEASE-CHECKLIST.md](docs/RELEASE-CHECKLIST.md).

The prebuilt installer is tag `v0.9.0-beta.3`, commit `a7b09aba21d08e82b1b37ad9ce7f0631c9f5824f`. Installing that archive is [INSTALL.md](INSTALL.md). That archive was built with `./web/build-host.sh`, `gcc-arm-linux-gnueabihf`, and the `zopfli` module from the tree at that commit. It was not run on a router. It does not include a separate source tarball. The runtime archive does include `RELINK.md`. Do not mix that archive's `install.sh` with a runtime built from this later tree.

A checksum of a published archive is integrity of the downloaded bytes. It is not publisher authenticity. Where the Beta 3 release notes say two host rebuilds matched, that match is reproducibility. It is not CI provenance. The quality workflow does not build the archive.

The older tag `v0.9.0-beta.2` is commit `1de943a`. Its release notes say both application executables were cross-compiled with `arm-linux-gnueabihf-gcc` 13.3.0 and `libc6-dev-armhf-cross` 2.39-0ubuntu8cross1, then reproduced from `utr-enhanced-beta2-source.tar.gz`. `utr-enhanced-beta2-third-party-source.tar.gz` is the glibc and GCC source named in `RELINK.md` inside that older runtime archive. That file is not in the git tag. Modified-library relinking was not exercised. This guide does not repeat that reproduction, and it does not claim a new byte-for-byte match with Beta 2.

Questions about building or installing go to [Q&A](https://github.com/Wnt2Fly/utr-enhanced/discussions/categories/q-a). `REG-WAN-SSH-BOOT` stays an open historical finding in [docs/WAN-BOOT-SSH.md](docs/WAN-BOOT-SSH.md). Cause and attribution remain undetermined. No disclosure process is underway.

## Dependencies

Host tools used by `web/build-host.sh`:

| Tool | Role |
|---|---|
| `arm-linux-gnueabihf-gcc` | Cross-compiler. The script's message says to install the Debian/Ubuntu package `gcc-arm-linux-gnueabihf`. |
| `python3` | Extracts the compile section and replays installer slices. |
| `gzip` | Checks `utr-web.gz`. |

On Debian or Ubuntu:

```bash
sudo apt-get update
sudo apt-get install -y gcc-arm-linux-gnueabihf python3 gzip
```

The optional `zopfli` Python module is used by `web/utr-v90-install.sh` when it imports. `web/build-host.sh` replays that compile section. If the module is absent, the script still gzip-compresses the backend. This page does not require Zopfli.

`CC` overrides the compiler name. The default is `arm-linux-gnueabihf-gcc`.

The gateway link line in `web/utr-v90-install.sh` is `-fno-stack-protector -fno-builtin -fPIE -pie -Wl,-z,now -nostdlib` with `-Wl,--dynamic-linker=/lib/ld-musl-arm.so.1`. `-Wl,-z,lazy` is absent. Stack protection stays off. The backend line includes `-static -Os -mcpu=cortex-a7`. Those flags are in the installer. Building them does not add stack protection.

## Compile from this repository

From the repository root:

```bash
./web/build-host.sh
```

The script compiles the tracked files in `src/shipped/` with the compiler lines from `web/utr-v90-install.sh`. `tools/test-shipped-source.py` checks those files against a fresh run of that installer's compile section. When `arm-linux-gnueabihf-gcc` is installed, the same test checks that rebuilding `src/shipped/` matches the binaries from that section. The script then replays the shell installers. It stops before any SSH or router copy. On success it prints the compiler version line and:

```text
Built build/host/utr-web
Built build/host/utr-web.gz
Built build/host/utr-gateway-lan
```

It also writes the replayed shell scripts into `build/host/`: `status.sh`, `action.sh`, `health09.sh`, `service.sh`, `apply.sh`, `connect20.sh`, `scan20.sh`, `scan11.sh`, `recovery11.sh`, `display30.sh`, `tools30.sh`, and `settings`.

`web/build-host.sh` does not copy `web/lcd-recover40.sh` into `build/host/`. The stock installer on this git tree refuses a bundle that lacks `v05/lcd-recover40.sh`. The tracked file is `web/lcd-recover40.sh`.

`web/gateway.c` includes `auth.h`, and `auth.h` is gitignored. The host build rewrites the gateway so it reads `/etc/persistent/utr-enhanced/v05/auth-token` at runtime. You do not create `auth.h` for this script.

## Beta 2 source archive

The older release file `utr-enhanced-beta2-source.tar.gz` contains generated C and headers plus `build.sh`. It is not a copy of this repository. `RELINK.md` in the Beta 2 runtime archive says to extract it and run `bash build.sh` with the matching ARM compiler. `build.sh` produces `utr-web`, `utr-web.gz`, `utr-gateway-lan`, and `gateway-stub.so`. It does not produce the shell scripts, `service.sh`, or `lcd-recover40.sh`. Beta 3 does not publish that source archive.

Checksum from the published `SHA256SUMS`:

```text
947d940af1de2ee4dd4832a1491b1af5a7bd2a10bea90e07ad1616e9d9fa59a3  utr-enhanced-beta2-source.tar.gz
```

```bash
grep '  utr-enhanced-beta2-source.tar.gz$' SHA256SUMS | sha256sum -c -
tar -xzf utr-enhanced-beta2-source.tar.gz
bash build.sh
```

Run that in the extracted source directory. Those three programs are not a directory `install.sh` can trial. The trial also needs the shell runtime and a manifest.

The third-party source archive is the compiler and libc source named for relinking. Its checksum in the same `SHA256SUMS` is `72a889cf65d03aae209cf4dff52984f70a8fbdd53b52d403d09023ae59c9d9ea`.

The third-party archive was not extracted for this documentation. Relinking steps stay in `RELINK.md` inside the published runtime archive. They were not run here.

## Manifest

`tools/runtime-manifest.py` prints SHA-256 lines for `service.sh` and every file in `v05/`. `tools/stock90.sh` runs it from a staged copy and compares the output with `SHA256SUMS` in the runtime directory. A mismatch stops the trial with `Manifest mismatch`.

The Beta 3 runtime manifest lists `service.sh` and the `v05` files in that archive, including `lcd-recover40.sh`. The superseded Beta 2 manifest does not list `lcd-recover40.sh`. Do not copy a Beta 2 manifest over a Beta 3 tree. Generate a new manifest for any tree you build yourself.

## Runtime directory for the git-tree installer

`install.sh` on this git tree expects a directory shaped like this:

```text
RUNTIME/service.sh
RUNTIME/SHA256SUMS
RUNTIME/v05/utr-web.gz
RUNTIME/v05/utr-gateway-lan
RUNTIME/v05/lcd-recover40.sh
RUNTIME/v05/status.sh
RUNTIME/v05/action.sh
RUNTIME/v05/apply.sh
RUNTIME/v05/health09.sh
RUNTIME/v05/scan11.sh
RUNTIME/v05/recovery11.sh
RUNTIME/v05/connect20.sh
RUNTIME/v05/scan20.sh
RUNTIME/v05/display30.sh
RUNTIME/v05/tools30.sh
```

Assemble that directory from `build/host/` and `web/lcd-recover40.sh`. Do not copy `settings` into the bundle. The trial reads radio and offload state from the router and writes its own `settings` file. Do not copy a certificate, `auth-token`, or `auth-secret` into the bundle. The trial generates those.

**Host**, from the repository root, after `./web/build-host.sh`:

```bash
REPO=$(pwd)
rm -rf "$HOME/utr-built-runtime"
mkdir -p "$HOME/utr-built-runtime/v05"
cp build/host/service.sh "$HOME/utr-built-runtime/service.sh"
for f in utr-web.gz utr-gateway-lan status.sh action.sh apply.sh health09.sh scan11.sh recovery11.sh connect20.sh scan20.sh display30.sh tools30.sh; do
  cp "build/host/$f" "$HOME/utr-built-runtime/v05/$f"
done
cp web/lcd-recover40.sh "$HOME/utr-built-runtime/v05/lcd-recover40.sh"
(
  cd "$HOME/utr-built-runtime"
  python3 "$REPO/tools/runtime-manifest.py" > SHA256SUMS
  sha256sum -c SHA256SUMS
)
```

`runtime-manifest.py` hashes `service.sh` and the files in `v05/`. Every line of `sha256sum -c` should say `OK`.

`tools/release90.sh` is a different export. It copies an already installed tree off a development router over SSH. It is not how you package a host build, and it refuses to overwrite its output directory. Details are in [docs/PACKAGING.md](docs/PACKAGING.md).

## Install the directory you built

Use `install.sh` from the **same git checkout** that produced the bundle. SSH setup, the alias `utr`, and uid `0` are in [INSTALL.md](INSTALL.md). Do not point this installer at the extracted published archive.

### Experimental BZ.6.6.123 trial

Use a spare standard UTR and the **current checkout** for both the installer and the runtime. Complete the cross-build, assembly and manifest verification above. The published Beta 3 runtime predates these restrictions. Keep the runtime local pending redistribution clearance.

The installer compares the staged shell scripts with this checkout as well as verifying the bundle manifest. On 6.6.123 it checks that the musl loader is executable and that `/usr/lib/libssl.so.1.1` is readable. The owner verified certificate-checked HTTPS and dashboard status during the temporary trial recorded in the hardware test plan. During this trial the service skips Dropbear key reconciliation at startup and when applying radio settings.

After completing the owner's baseline checks in [the hardware test plan](docs/SECURITY-TEST-PLAN.md#experimental-bz66123), run these on the **host** using the SSH alias for that router:

```bash
export UTR_EXPERIMENTAL_6_6_123=1
./install.sh check
./install.sh trial "$HOME/utr-built-runtime" --confirm-stock
# Perform the temporary trial checks while retaining physical and LAN access.
./install.sh remove --confirm-remove
unset UTR_EXPERIMENTAL_6_6_123
```

Use the same opt-in and removal command after a failed trial if the installer created the owned directory. Keep the printed private backup and admin password on the host. Avoid native configuration saves, reboot and firmware changes during the trial. A native save can persist the staged directory. Removal reads flash before stopping the service. If readback fails, restore access and retry. If readback finds a saved installation or a cron marker, preserve the backup and arrange owner-reviewed recovery before rebooting. The ordinary commit command and the dashboard Save settings to flash remain blocked on this firmware.

### BZ.6.6.123 persistent qualification (owner only)

Use a fresh trial from this checkout on a spare standard unit. Retain the same local build directory and private backup throughout commit and uninstall. Review the baseline, native firewall entries in both families, native configuration, live guard, LAN authentication, upstream tests and stock LCD handoff first. Have local physical recovery, uninterrupted power and an independent upstream host available. Keep other administrators, native provisioning/saves and dashboard changes out of the maintenance window. Installer locks serialize installer calls only. Stop if that window cannot be assured.

The following commands are separate owner decisions. Use the actual directory printed by the successful trial.

```bash
export UTR_EXPERIMENTAL_6_6_123=1
backup="$HOME/utr-private-backups/stock90-REPLACE-WITH-THIS-TRIAL"
./install.sh persist123 "$backup" --confirm-persist123
```

The installer requires matching live and independently extracted flash baselines, the local ARM build, and the trial receipt for generated settings, TLS files and credentials. Only regular files and directories are admitted to the baseline. Comparison covers directory membership, bytes, owner, group and permission bits. Keep credentials and settings unchanged through uninstall. The native cron configuration may contain at most a single global status. It enables only the reviewed minute job in slot 1 as user `ui`, with the stock service path as its command. Pre-existing jobs, changed native settings and extra application files stop qualification. At startup the existing guard must succeed before the watchdog starts the admin listeners. Native key reconciliation and dashboard flash save remain gated to 6.6.118. Commit verifies the entire native configuration, native tree, application manifest and credential hashes in an independent flash extraction. Preserve the private receipt. Review the physical test plan before authorizing a warm reboot, then a separate cold power cycle.

After both boot observations, use the same host, checkout, build and backup to uninstall.

```bash
./install.sh uninstall123 "$backup" --confirm-uninstall123
```

Compare the removal readback and native service baselines before reboot. Repeat installation with a fresh trial and its own private backup for the reinstall case. Record exact commit, firmware, interfaces and any untested paths.

**Interrupted operation or mismatch.** Stop on any error or missing verification receipt. Keep power and LAN access, the original private backup and both journals (the host's `commit/` or `removal/` and the router's `/tmp/utr123-operation`). Avoid reboot, retry, native save and automatic rollback. Compare a fresh `cfgmtd -r` into a private empty directory with the original and expected images, including both native firewall families, cron, owner, credentials, and the full persistent tree. A refused write with verified original flash restores RAM configuration and the original application directory; a stopped removal service stays disabled. On ambiguous readback, staged RAM and the archived service remain available for owner-reviewed recovery. A successful flash write followed by loss of SSH or receipt is also ambiguous. Establish which image is actually present and reconcile RAM under local supervision before resuming. Never delete a journal just to retry or restore an entire private archive over unrelated native changes. Keep backups and hashes private.

### BZ.6.6.118 installation

On this firmware the commands are:

```bash
./install.sh check
./install.sh trial "$HOME/utr-built-runtime" --confirm-stock
./install.sh commit --confirm-flash
./install.sh remove --confirm-remove
```

Success lines from `tools/stock90.sh` on this git tree differ from the published archive:

| Step | Line this git tree prints |
|---|---|
| Check | `PASS stock preflight` |
| Web check inside trial or commit | `PASS certificate-verified HTTPS, loopback dashboard, and listener bindings` |
| Trial | `Trial running; password and private backup:` and the backup path |
| Commit | `PASS flash readback. Reboot validation still required.` |
| Removal | `PASS listeners removed. Native configuration changes explicitly made during usage are not reverted. Reboot to reset runtime driver settings.` |

The password file is still `admin-password` in that backup directory. Certificate checks in [INSTALL.md](INSTALL.md) use the same `utr.crt` and the same `303` response. Commit on this tree does not print `Bad token format` for a `p2$` verifier. It checks loopback `auth-secret` on the router.

The storage line on this tree is `Storage projection:` and the budget in `tools/storage-budget.sh` is `400000` bytes plus a `20000` byte reserve in the comparison. A failure prints `Storage budget check failed before flash was written` or `PRE-DEPLOYMENT ABORT`.

A host build from this page has not been installed on a router. The physical lifecycle recorded for the corrected installer is summarized in [INSTALL.md](INSTALL.md) and [CHANGELOG.md](CHANGELOG.md). It is one BZ.6.6.118 run of that earlier installer. It is not a result for an untested compiler, macOS, a different firmware, or Beta 4.

## Candidate workflow

`.github/workflows/candidate-build.yml` runs on pull requests and on pushes to `main`. It builds `utr-gateway-lan` and `utr-web.gz` from that run's commit with `./web/build-host.sh`, using `arm-linux-gnueabihf-gcc` (Ubuntu 13.3.0-6ubuntu2~24.04.1) 13.3.0, `libc6-dev-armhf-cross` 2.39-0ubuntu8cross1, and Python `zopfli` 0.4.3. The job builds twice and compares the binaries, writes a candidate installation archive and `SHA256SUMS`, and checks the 400000-byte storage budget and the 20000-byte reserve. Its permissions are `contents: read`, `attestations: write`, and `id-token: write`. Those attestation permissions are not publication permissions. The workflow has no publish job. The quality workflow still does not build this archive.

A downloaded candidate can be checked with `gh attestation verify utr-enhanced-candidate.tar.gz --repo Wnt2Fly/utr-enhanced` when the runner produced an attestation. A green run is a host build of that commit. It is not a router result. It does not replace `v0.9.0-beta.3`, and it does not qualify `v0.9.0-beta.4`.
