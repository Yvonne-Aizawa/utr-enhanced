# Security test plan

This plan is permanent. It tells a reviewer which checks exist, which level they are, and which defects are still open. Commands below are the CI gates. A hardware case is not given a passing job.

Read `THREAT-MODEL.md` for the assets and the boundaries, and `docs/RELEASE-CHECKLIST.md` before a downloadable release.

## Levels

| Level | Examples | Not this level |
|---|---|---|
| Source-level | `tools/test-boot-ssh93.py` reads the guard, the cron schedule, and the boot-order record, and it checks that the current tree keeps `REG-WAN-SSH-BOOT` an open historical finding without a public reproduction. This documentation change does not edit the test. | An upstream boot probe. |
| Simulated | `tools/test-guard93.py` and `tools/test-v05-firewall.py` drive a fake `iptables`. `tools/test-session90.py` and `tools/test-loop90.py` compile the parsers on the host. The fuzzer sends malformed requests to those parsers. | The router's `ip6tables`. |
| Physical hardware | A named router, firmware, interface, and log. | CI on `ubuntu-24.04`. |

Every security-sensitive change adds three tests at the deepest level the change can reach without a router, and names the hardware gap when the device is required:

- Positive: the allowed principal, family, or recovery path succeeds.
- Negative: a wrong secret, duplicate header, missing flag, or unauthorized caller is rejected.
- Failure-mode: lock contention, a short read, a crashed peer, or a refused command fails closed or takes the documented recovery path.

Do not delete or loosen an existing assertion to land the change.

## What every change considers

| Topic | Host evidence already in the tree | Still needs hardware or a person |
|---|---|---|
| Authentication | `tools/test-session90.py`, `tools/test-cred90.py` | Timing of 100,000 PBKDF2 rounds on the device. |
| Authorization | Session and loopback tests reject the stored verifier and a missing `auth-secret`. | A second local process on the router. |
| Privilege separation | Source review of the root service and the uninstrumented gateway link. | Not covered by host ASan. |
| Credential exposure | Mode `0600` checks in `tools/test-cred90.py` and `tools/test-keys90.py`. | Backup files and the stock wireless argument list on the device. |
| IPv4 and IPv6 | Guard tests apply both `iptables` and `ip6tables` names against a mock. | Upstream probes of both families. |
| Startup ordering | `tools/test-boot-ssh93.py` checks the minute cron and the `ssh22` record. | The boot probe in `docs/WAN-BOOT-SSH.md`. |
| Concurrent operations | Watchdog, xtables lock, LCD flock, and the plain-TCP serial read in `tools/test-avail90.py`. | Two administrators at once on the device. TLS occupancy is not that stand-in. |
| Malformed inputs | Session, loopback, and the HTTP fuzzer. | A hostile client against the TLS listener. |
| Resource exhaustion | Login lockout in the session test and in `tools/test-avail90.py`. Fuzzer RSS and timeout caps. | Flash-full and CPU behavior on the device. The BZ.6.6.118 dashboard checks in `docs/AUTH-AVAILABILITY.md` were not run. |
| Process crashes | `tools/test-lcd-recover40.py`, `tools/test-watchdog90.py`. | The uncovered LCD scenarios below. One simultaneous SIGKILL run is already recorded. |
| Persistent storage | `tools/test-save90.py`, `tools/test-cred90.py`, and `tools/test-storage-budget.py`. The budget test is simulated: a staged archive, an over-budget rejection, and a missing recovery file. | The corrected stock installer on `main` had an independent `cfgmtd` readback on one BZ.6.6.118 router. The 400,000-byte budget is an application cap, not a flash write of a larger image. `v0.9.0-beta.3` packages that installer and was not a new physical run. The published `v0.9.0-beta.2` archive is an earlier installer. |
| Recovery | Rollback text and watchdog restart tests. | Trial failure, owned removal, and reboot on a spare router. |

## CI commands

Run from the repository root. Packages used in GitHub Actions are ShellCheck, cppcheck, gcc, clang, `libclang-rt`, and `g++`.

```bash
bash tools/ci/host-tests.sh
bash tools/ci/shellcheck.sh
python3 tools/ci/scan-secrets.py
bash tools/ci/analyze-c.sh
bash tools/ci/sanitize-host.sh
bash tools/ci/fuzz-http.sh
```

`bash tools/ci/host-tests.sh` runs every `tools/test-*.py`. That includes `tools/test-lcd-recover40.py` and `tools/test-boot-ssh93.py`. The boot test passes when the window is still described as open. A pass is not a closed window.

### Host unit tests

Source-level and simulated. No router. Also rejects a workflow that publishes a GitHub release.

### ShellCheck

Errors fail. Warnings fail when a file's count for a code is above `tools/ci/shellcheck-baseline.txt`. Current baseline, which is not a clean result:

- `tools/backup80.sh` SC2174
- `tools/reboot90.sh` SC2034 and SC2174
- `tools/release90.sh` SC2174

`web/guard93.sh` and `web/restore-keys.sh` have no shebang because they are embedded shell. CI invokes ShellCheck with `-s sh` for those two files. Do not add a shebang that would change how they are sourced.

### Working-tree secret scan

`python3 tools/ci/scan-secrets.py` scans tracked text for private keys, GitHub tokens, `AKIA` cloud keys, and a long `admin:` Basic bearer. It also flags tracked secret filenames. It skips image suffixes. It does not print a matched secret.

`tools/audit-beta.py` walks all git objects and exits non-zero when it sees images or candidate secrets. That exit is a review queue, not a CI failure to be silenced. Run it before a release and read every line.

### C analysis

`bash tools/ci/analyze-c.sh` compiles `web/utr-web.c`, `web/test.c`, and the HTTP parser translation unit with `-Wall -Wextra -Wformat=2 -Wformat-security -Werror`. The parser unit suppresses `-Wno-unused-function` and `-Wno-misleading-indentation` because `web/session90.h` is a block of static functions and one `if` that returns on the same line as the next declaration. Those suppressions are style, not a bounds proof.

cppcheck runs at warning, portability, and performance on `web/*.c` and `web/*.h`. It suppresses `arrayIndexOutOfBoundsCond` on `web/session90.h` lines 92 and 93, and `arrayIndexThenCheck` on line 92. Cppcheck inlines the short token path and then treats the general length check as an out-of-bounds read. Any other cppcheck warning fails the job.

Not in this gate, and not reported as clean:

- `web/gateway.c` and `web/gateway-lan.c` declare 32-bit freestanding `strlen`. Host `-Werror` does not apply. cppcheck still parses them. `auth.h` is gitignored. The 9.0 gateway is the installer rewrite, not a second translation unit.
- `web/libc-stub.c`, `web/gateway-stub.c`, `web/https-test.c`, and `web/tls-test.c` are link and bring-up stubs.
- `./web/build-host.sh` is the ARM cross-compile. CI does not run it.

### Host sanitizers

`bash tools/ci/sanitize-host.sh` puts a `cc` wrapper on `PATH` that calls `gcc -fsanitize=address,undefined`. It then runs the existing session and loopback tests unchanged. A failure is a failure. The other Python suites do not compile C, so they are not inside this sanitizer run.

### HTTP parser fuzz

`bash tools/ci/fuzz-http.sh` builds `tools/fuzz/http_parser_fuzz.c` with libFuzzer, ASan, and UBSan. Each input is copied, capped at 8192 bytes, and NUL-terminated, which matches the checked-in gateway buffer. The target calls `s90_header`, `s90_flag`, `s90_root_redirect`, `s90_lookup`, `s90_basic`, `s90_login`, `loop90_ok`, and `length20`. `length20` is extracted from `web/utr-v90-install.sh` at build time. The script does not edit that installer. It does not call `s90_sync`, so it does not run 100,000 PBKDF2 rounds.

The job uses `-max_len=8192`, `-max_total_time=20`, and `-timeout=10`. Seeds are `tools/fuzz/corpus/`. A crash fails CI. Twenty seconds is a regression run, not an exhaustive campaign, and it does not speak to the TLS stack or the generated backend's action router.

## Permanent hardware regression suite

`bash tools/hardware-regression.sh` prints this list and exits 2. CI must not call it. Record a device run in the release notes. Until that record exists, the status below stays as written.

### REG-WAN-SSH-BOOT

Status: open historical finding. Cause and attribution remain undetermined. Not reproduced on the current hardware-tested configuration.

Historical WAN IPv6 SSH exposure was observed on an earlier development configuration where native IPv6 firewall configuration was missing. Cause and attribution remain undetermined. Factory-reset stock firmware did not reproduce the exposure on a monitored warm reboot. This record does not call it a stock-firmware vulnerability. No disclosure process is underway. The current Enhanced install, removal, reinstall, and flash persistence kept all native firewall entries. Warm and cold boots passed with zero observed successful WAN IPv6 SSH connections. Six steady-state IPv4 and IPv6 WAN management port tests passed. Polling cannot exclude short windows. The LAN SSH candidate is experimental and undeployed. The current-tree statement is `docs/WAN-BOOT-SSH.md`. Older commits are unchanged.

Source-level check: `python3 tools/test-boot-ssh93.py`. It simulates the `ssh22` order record and checks that the current tree keeps this finding an open historical finding without a public reproduction. It does not connect upstream. This plan does not edit that test. Steady-state `tools/wan93.ps1` does not measure boot.

### REG-SSH-LAN-CANDIDATE

Status: open. Experimental and undeployed. Not a retirement of `REG-WAN-SSH-BOOT`.

Host evidence, not a device result:

- Positive: `tools/test-ssh-lan-candidate.py` shows `-p 22` becoming `-p br-lan:22` with the other fixture arguments copied.
- Negative: a missing `br-lan`, an empty listen, or an address passed in as the interface name exits non-zero and prints no listen line.
- Failure-mode: rollback without an open LAN session, or without the stock listener still running, exits non-zero and prints no listener. A permitted rollback prints no Dropbear command and no wildcard listen.

`web/guard93.sh` still drops TCP 22 on the `UTR_RC3` chain for both families. The candidate does not edit iptables. Live steps, including LAN SSH, WAN reject, listener sockets, regeneration, reboot, subnet change, rollback, and the native SSH control, are in `docs/SSH-LAN-CANDIDATE.md`. They were not run.

### REG-LCD-DUAL-KILL

Status: one recorded hardware run of the simultaneous SIGKILL. Host tests still run in CI. The case is not closed for the scenarios that run did not cover.

Confirmed defect on `BZ.6.6.118`, before commit `e87e1c9` was on the router:

- `SIGKILL` of `utr40-render` only: `lcm-display` and `ulcmd` resumed within about two seconds.
- `SIGKILL` of `utr40-render` and `utr40-guard` together: both custom processes died, and `lcm-display` and `ulcmd` stayed in state `T` through 15 checks over 30 seconds.

Simulated check: `python3 tools/test-lcd-recover40.py`. CI runs it. A pass means the host model of the flock and the ownership record behaves as written.

Recorded hardware run, commit `27e4b45`, development router, firmware `BZ.6.6.118`, 40 seconds:

- Both `utr40-render` and `utr40-guard` were SIGKILLed.
- The independent watchdog restored `lcm-display` and `ulcmd` within four seconds.
- Continuous custom rendering restarted within ten seconds with new renderer and guard pids and stayed active for the rest of that test.
- The changelog records that previously confirmed simultaneous-crash defect as resolved in this tested scenario.

That run does not cover a renderer-only kill, other signals, reboot, or a repeated suite. It does not close `REG-WAN-SSH-BOOT`.

Still required before this regression case can be called fully revalidated:

1. Repeat the simultaneous SIGKILL on a standard UTR running this recovery code. Without a reboot and without a flash write, `lcm-display` and `ulcmd` leave state `T` and stay running. A reused pid or a process this software did not stop is not signaled.
2. Repeat a renderer-only kill and confirm the native processes still return.
3. Record firmware, commands, and timestamps for any run beyond the single 40-second result above. Until those records exist, write "one 40-second simultaneous SIGKILL; other crash paths not run."

### REG-AUTH-AVAILABILITY

Status: open as a management-interface limit. No behavior change in the change that added this case. Not a routing outage and not an authentication bypass. Not run on a router.

Host evidence, not a device result:

- Positive: after the lockout window, the correct password succeeds, and a cookie issued before the window still looks up during it. A dead `utr-gateway-lan` pid is started by the `pidof` condition.
- Negative: five failures reject the correct password until the window passes, including when the failures and the correct password are treated as different clients. The session functions take no client address.
- Failure-mode: a plain TCP read with the empty `SIGALRM` handler returns and the same process serves the next client. A zero receive timeout does not; that stand-in is killed. A live pid is not replaced by the five-second loop.

`python3 tools/test-avail90.py` is that host evidence. `python3 tools/test-session90.py` remains the hash and cookie suite. The design and the BZ.6.6.118 checklist are in `docs/AUTH-AVAILABILITY.md`. Those checks were not run. Idle session timeout is not part of this case.

## Release hardware that is not a regression case

These are required before a downloadable release and are also absent from CI.

### Stock trial before flash

Status: physical results recorded on the development router, firmware `BZ.6.6.118`. They are not the host simulation. Historical WAN IPv6 SSH exposure was observed on an earlier development configuration where native IPv6 firewall configuration was missing. Cause and attribution remain undetermined. These results did not reproduce it. `REG-WAN-SSH-BOOT` stays open. Polling cannot exclude short windows.

The bundle was the earlier RC4 dashboard runtime plus `lcd-recover40.sh`. The service started. `verify_web` then failed because that page still contained `9.0 release candidate RC4`. The check still requires `0.9 Beta 4`.

Recorded before that failure: certificate-verified HTTPS returned 303 when unauthenticated, authenticated HTTPS returned 200, both firewall guards exited 0, native IPv4 and IPv6 configuration entries were unchanged, all seven native `ip6tables.*` entries were still present, and native and Enhanced firewall rules were both present.

A later trial at `36fa740` passed those same checks, then `install.sh commit --confirm-flash` stopped with `Bad token format` because `auth-token` had become the `p2$` verifier. No flash write ran on that attempt.

On the physical router, with the runtime built from `36fa740` and the installer at `a788ff7`, a Beta 2 trial passed certificate-verified HTTPS, loopback authentication after the `p2$` migration, both listeners, both guards, and all seven native `ip6tables.*` entries. Native firewall configuration matched the sorted factory-reset baseline. Commit then exited with no message because removal of the earlier RC4 trial had left `/tmp/utr90-removed`. That directory was archived by hand. Commit then exited 0. Independent `cfgmtd` readback matched the factory-reset native IPv4 and IPv6 firewall baseline. A warm reboot and a cold power cycle both kept the seven native `ip6tables.*` entries, started Enhanced from cron, and reported both guards protected. The `UTR_RC3` jump was first in the IPv6 INPUT chain. Native IPv6 WAN DROP rules remained. The Enhanced IPv6 guard dropped TCP 22, 8080, and 8443 off `lo` and `br-lan`. HTTP stayed on `127.0.0.1:8080` and HTTPS stayed on `192.168.29.1:8443`. No successful WAN IPv6 SSH connection was observed on either restart. The finding stays open and was not reproduced on this hardware-tested configuration. Polling cannot exclude short windows.

On that same `a788ff7` installation, browser authentication passed, and six steady-state IPv4 and IPv6 WAN management port tests passed (TCP 22, 8080, and 8443). Those checks are not a continuous boot measurement.

The corrected installer was then run on the same router, firmware `BZ.6.6.118`. This is a physical result, not `tools/test-stock90-commit.py`. Removal of the committed Beta 2 installation exited 0 and left a unique `/tmp/utr90-removed.` directory. Stock preflight exited 0. A fresh trial with no reboot exited 0. Commit with that backup still present exited 0. The flash write and the installer's readback passed, and the backup remained. No directory was archived by hand. All seven native `ip6tables.*` entries were preserved. The diff of the native IPv4 and IPv6 firewall configuration against the sorted factory-reset baseline was empty. Both guards reported protected. Cron startup was the expected record. The storage projection was 323231 bytes, and 343231 bytes with the reserve, inside the 400000-byte budget. The removal-backup lifecycle defect is hardware-validated as fixed on this run. An independent final flash readback passed. Native IPv4 and IPv6 firewall configuration was identical to the factory-reset baseline, and all seven native `ip6tables.*` entries were preserved. A final monitored reboot of this installation passed. Enhanced started automatically. Both guards reported protected. HTTP stayed on `127.0.0.1:8080` and HTTPS stayed on `192.168.29.1:8443`. No WAN IPv6 SSH exposure was observed on that restart. The current Enhanced install, removal, reinstall, and flash persistence kept all native firewall entries. The finding stays open and was not reproduced on this hardware-tested configuration. Polling cannot exclude short windows.

`tools/test-stock90-commit.py` remains a separate host simulation. It does not contact a router.

Still required before a downloadable release, and also absent from CI:

- Fresh installation: `install.sh check`, `trial --confirm-stock`, `commit --confirm-flash` on a separate stock router.
- Upgrade from the previous install, then a forced failure whose rollback restores the previous application files. The 400,000-byte budget is checked by `tools/test-storage-budget.py` on the host. That test does not write flash and does not run `cfgmtd`.
- Reboot, then LAN SSH, LAN HTTPS, native LCD, `iptables`, and `ip6tables`.
- Owned removal and a reboot, with native management exposure understood before an untrusted uplink.
- Artifact reproducibility for the tarball that would be downloaded: revision, toolchain, checksums, and no native firmware.

Keep LAN access and a private backup for each of those runs. Do not factory-reset the development router to obtain them.


## Experimental BZ.6.6.123

During owner-supervised recovery on BZ.6.6.123, hold an exclusive flock on `/var/run/utr123-operation.lock` across inspection and any removal of the operation journal. Leave the mutex file in place for the entire boot. Both installer paths use its inode to serialize journal acquisition and cleanup.

**Simulated — PR #4 follow-up container.** The host suite exited 1 on base revision `eab3024485f0b3dcf4ab10524bee61b49c985f11` with the follow-up changes (SHA-256 of the Git diff for the three changed files under `tools/` was `81fe06189197484bc54d1d113c7f0021ed14654e04e394529fbff9e89361d20f`). The stock fixture failed at its first SSH invocation because the container denied the user-namespace UID mapping. Neither firmware lifecycle completed. One shipped-source binary comparison skipped because the ARM cross-compiler was absent. The passing full-suite requirement remains open.

**Simulated — owner-run Fedora host tests for PR #4.** At commit `23c3f3f546361dc3ae3cccf54b0235691509d0d1`, the owner ran `bash tools/ci/host-tests.sh`. The BZ.6.6.123 persistence, refusal, rollback, flash readback and owned removal cases passed, as did the existing BZ.6.6.118 lifecycle cases. One shipped-source test was skipped. The only failing suite was `tools/test-pr23-lan-auth.py`. On this SELinux host, `ls -l` displayed the token mode as `-rw-------.`. The owner locally changed both token permission checks in `tools/pr23-lan-auth.sh` to use `stat -c %A`, retaining the exact `-rw-------` comparison. The owner reran the affected suite and recorded exit code 0.

**Physical hardware — open, owner performed.** The reported root shell, cfg partition geometry, LAN address, driver queries, framebuffer, daemons, executable API and loader are prerequisite observations. Record the firmware and interfaces for each result. Keep private backups, credentials, raw configuration and captures off issue trackers and CI.

1. Before trial, confirm physical recovery access, a usable private backup, LAN management, normal routing and upstream connectivity. Record native IPv4 and IPv6 firewall rules, listener bindings, driver state and native LCD processes for comparison.
2. Follow the [same-checkout build and trial procedure](../BUILD.md#experimental-bz66123-trial). Verify the Cortex-A7 static backend starts and the PIE gateway loads through `/lib/ld-musl-arm.so.1`, resolves its `libc.so` dependency and loads the required TLS symbols from `/usr/lib/libssl.so.1.1`. Verify the LAN certificate, redirect, login, session and authenticated dashboard. Check loopback-only backend access, file modes, memory and CPU under normal traffic.
3. Compare dashboard values against native read-only outputs for `get-lcm-config`, `get-device-name`, `saved-vpns --list` and `uplink-saved-networks`. Check JSON fields, exit status and timeouts locally. Exercise ordinary Wi-Fi, VPN and routing traffic. Verify ath0/ath1 hide-SSID and eth0/eth1 GRO match their baselines. Leave native configuration saves and API setters that might persist settings for follow-up qualification.
4. Verify native firewall entries survive guard startup and reconciliation. Test management reachability from the LAN and independently from upstream IPv4 and IPv6. Record each family separately. Follow [WAN-BOOT-SSH.md](WAN-BOOT-SSH.md) for the open historical boot-time finding.
5. Check native LCD handoff and recovery on this firmware, including the native daemons and continuous rendering. The one earlier 6.6.118 recovery run does not qualify 6.6.123. Remove the owned trial and compare configuration, listeners, firewall rules, LCD, SSH access and normal routing against baseline.
6. For a separately authorized persistence run, follow the [owner commands and recovery procedure](../BUILD.md#bz66123-persistent-qualification-owner-only). Review the stock cron configuration and minute service command on this unit. Require independent flash readback before reboot. Monitor TCP 22, 8080 and 8443 from upstream before, during and after a warm reboot and a separate cold power cycle. Record IPv4, link-local IPv6 and routable IPv6 separately. Polling can miss short windows. Verify native routing, Wi-Fi, SSH, LCD startup/recovery, LAN authentication, CPU/memory, both firewall families and listener bindings after each boot.
7. Perform owned removal, verify independent flash readback, compare native configuration and persistent tree with the private baseline, then check boot, SSH, LCD, routing and absence of extra listeners. Repeat trial and commit from a fresh backup and record reinstall separately. All persistent hardware cases remain open.

**Physical hardware — temporary trial only.** On 2026-12-18 the owner tested standard UTR BZ.6.6.123 at commit `0d1c5351b339bc4c62e46b527db6d476e0602cd0`. The host build used GCC 13.3.0 in Ubuntu 24.04 via Podman on Fedora. All 14 manifest entries verified. Batch SSH, stock preflight, native API, ARM musl loader and libssl.so.1.1 checks passed. The storage projection was 334569 bytes, or 354569 with reserve against 400000. Certificate-verified HTTPS, loopback dashboard and listener bindings passed. The owner logged into 0.9 Beta 4 and saw live status, Wi-Fi uplink, traffic, system metrics and disconnected Teleport. VPN traffic remains untested. The custom clock/memory screen and handoff from memory to stock display worked. LCD crash recovery and reboot remain open.

An independent upstream host reached the WAN IPv4 address and the WAN IPv6 link-local interface (three of three ping replies). TCP 22, 8080 and 8443 were filtered on both tested paths in steady state. Routable IPv6 and boot-time exposure remain untested on this firmware. Owned trial removal reported flash readback checked and listeners removed. SSH remained reachable. Post-removal IPv4 and IPv6 firewall listings and the bytes of `/tmp/system.cfg` matched their pretrial baselines. The owner did not compare the full device state or private persistent tree. REG-WAN-SSH-BOOT remains an open historical finding.
