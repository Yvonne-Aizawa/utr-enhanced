# UTR Enhanced

[![Prerelease v0.9.0-beta.4, source only](https://img.shields.io/static/v1?label=Prerelease&message=v0.9.0-beta.4%20%C2%B7%20source&color=orange&style=for-the-badge)](https://github.com/Wnt2Fly/utr-enhanced/releases/tag/v0.9.0-beta.4)
[![Prebuilt installer v0.9.0-beta.3](https://img.shields.io/static/v1?label=Prebuilt%20installer&message=v0.9.0-beta.3&color=1f6feb&style=for-the-badge)](https://github.com/Wnt2Fly/utr-enhanced/releases/download/v0.9.0-beta.3/utr-enhanced-beta3.tar.gz)
[![All releases](https://img.shields.io/static/v1?label=All%20releases&message=GitHub&color=6e7781&style=for-the-badge)](https://github.com/Wnt2Fly/utr-enhanced/releases)

UTR Enhanced is an unofficial local HTTPS dashboard and LCD renderer for the UniFi Travel Router. It runs beside stock firmware. It does not replace the kernel or the bootloader. Commit writes persistent configuration. This is a spare-router beta, not a Ubiquiti product.

## Download

**Latest prerelease: v0.9.0-beta.4, source only.** The Prerelease badge opens that prerelease. It stays marked as a prerelease. The tag attaches no installer and no runtime binary. GitHub's automatic source archives are the git tree. They are not an installable package. Hardware qualification of Beta 4 is not done. Licensing clearance is still required before any binary publication. Build from a checkout with [BUILD.md](BUILD.md). Licensing and the release gates are [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md) and [docs/RELEASE-CHECKLIST.md](docs/RELEASE-CHECKLIST.md).

**Latest prebuilt installer: v0.9.0-beta.3.** The Prebuilt installer badge downloads `utr-enhanced-beta3.tar.gz`. Use a spare router on firmware `BZ.6.6.118`. This archive was not run on a router. The supported migration from a stock-owned install is removal, then a fresh install. `v0.9.0-beta.2` is superseded. Verify the checksum, then trial, commit, and removal, using [INSTALL.md](INSTALL.md). Open limits are [SECURITY.md](SECURITY.md) and [docs/WAN-BOOT-SSH.md](docs/WAN-BOOT-SSH.md).

For a temporary trial on standard UTR firmware `BZ.6.6.123`, build the current source checkout and follow the [experimental opt-in and removal procedure](BUILD.md#experimental-bz66123-trial). The temporary trial has owner hardware evidence. Persistent installation, reboot and owned uninstall remain experimental under the [owner qualification procedure](BUILD.md#bz66123-persistent-qualification-owner-only).

**All releases.** The All releases badge opens the release list.

[Install](INSTALL.md) · [Build from source](BUILD.md) · [Security](SECURITY.md) · [Changelog](CHANGELOG.md)

> [!WARNING]
> Use a router you can recover. Installation needs root-equivalent SSH and writes flash when you commit. `REG-WAN-SSH-BOOT` is an open historical finding. Cause and attribution remain undetermined. No disclosure process is underway. It was not reproduced on the current hardware-tested configuration. Polling cannot exclude short windows. See [docs/WAN-BOOT-SSH.md](docs/WAN-BOOT-SSH.md).

## What it does

- Local status, wireless, travel, VPN, and diagnostic pages over HTTPS on the LAN.
- Display Studio for the front-panel LCD, including a playlist of custom screens. Continuous custom display stays off until you turn it on.
- Login sessions, a separate loopback credential, and IPv4 and IPv6 management firewall rules beside the stock rules.
- A stock trial that can be committed to flash or removed. The supported migration from a stock-owned install is removal, then a fresh install.

It is not OpenWrt, a firmware image, a UniFi controller, or a VPN service. Native Teleport, WireGuard, and OpenVPN stay responsible for VPN connectivity.

![Overall status dashboard 7.9; network identifiers redacted](docs/images/overall-status-v79.png)

*7.9 desktop capture. Network identifiers are redacted. Some sampled metrics had not populated yet.*

<details>
<summary>Mobile dashboard</summary>

<img src="docs/images/mobile-overall-status-v79.png" width="360" alt="Mobile overall status dashboard">

</details>

## Display Studio

![Display Studio 7.9, SSID redacted](docs/images/display-studio-v79.png)

![Eight real LCD captures in preview mode](docs/images/lcd-gallery-v79.png)

*7.9 screenshots. Network and VPN site names are redacted.*

| Network | Traffic | System | VPN |
|---|---|---|---|
| ![Network](docs/images/lcd-network-v79.png) | ![Traffic](docs/images/lcd-traffic-v79.png) | ![System](docs/images/lcd-system-v79.png) | ![VPN](docs/images/lcd-vpn-v79.png) |
| **Clock** | **Branding** | **Route** | **Memory** |
| ![Clock](docs/images/lcd-clock-v79.png) | ![Branding](docs/images/lcd-branding-v79.png) | ![Route](docs/images/lcd-route-v79.png) | ![Memory](docs/images/lcd-memory-v79.png) |

<details>
<summary>Earlier development screenshots (v4)</summary>

![Overall status v4](docs/images/overall-status-v4.png)

![Display Studio v4](docs/images/display-studio-v4.png)

<img src="docs/images/lcd-branding-v4.png" width="135" alt="LCD branding v4">

</details>

![Administration 7.9](docs/images/administration-v79.png)

Day-to-day use of the pages is [docs/USAGE.md](docs/USAGE.md). Supported hardware and hosts are [docs/COMPATIBILITY.md](docs/COMPATIBILITY.md).

## If I uninstall, is the router exactly as it was?

No. Uninstall removes UTR Enhanced. It does not return every router setting to the moment before installation.

From the directory where you ran the installer, on your computer:

```bash
./install.sh remove --confirm-remove
```

Success ends with:

```text
PASS listeners removed. Native configuration changes explicitly made during usage are not reverted. Reboot to reset runtime driver settings.
```

A trial that was never saved to flash also prints `Trial removed; flash readback checked.`

Uninstall removes the Enhanced files, its service, the startup job this installer added, the dashboard listeners, and its firewall rules. Stock Ubiquiti firmware stays in place. The installer never replaced it.

Settings you changed while Enhanced was in use stay, including Save settings to flash and changes made in the UniFi app. Reboot clears temporary driver settings that were not saved. It does not restore the earlier configuration.

Trial saved a private copy on your computer under `~/utr-private-backups/`. The directory is mode `0700`. The files are mode `0600`: `system.cfg` and `persistent.tar.gz` from the moment trial started, plus the generated `admin-password` and `utr.crt`. `auth-secret` and `utr.key` are not in that folder. Delete old backup directories yourself. The installer does not copy that folder back onto the router.

Factory reset is the router's own reset. It removes the router's existing configuration. Use it only when that is what you want.

The checks after uninstall are in [INSTALL.md](INSTALL.md#will-uninstall-put-the-router-back-exactly).

## Install

Follow [INSTALL.md](INSTALL.md) for the v0.9.0-beta.3 archive: SSH, checksum, trial, the generated admin password, certificate checks, commit, reboot, and removal. The Prebuilt installer badge at the top of this page is that archive. [docs/STOCK-INSTALL-90.md](docs/STOCK-INSTALL-90.md) only points at the guide.

To compile from a checkout, use [BUILD.md](BUILD.md). Tag v0.9.0-beta.4 is the source-only prerelease. It is not the published installer, and hardware qualification of Beta 4 is not done.

## Security and risk

The service runs as root. Commit writes the router's persistent configuration. Rollback of a developer upgrade restores application files. It is not a factory restore. Owned removal applies only to an install this stock installer created.

`REG-WAN-SSH-BOOT` is an open historical finding. Cause and attribution remain undetermined. No disclosure process is underway. It was not reproduced on the current hardware-tested configuration. Polling cannot exclude short windows. The WAN measurements are in [docs/WAN-BOOT-SSH.md](docs/WAN-BOOT-SSH.md) and [SECURITY.md](SECURITY.md). The published Beta 3 tarball was not installed on hardware. The LAN SSH candidate is experimental and undeployed. Reporting and the other open limits are in [SECURITY.md](SECURITY.md).

## Project links

Questions and install help go to [GitHub Discussions](https://github.com/Wnt2Fly/utr-enhanced/discussions), including [Q&A](https://github.com/Wnt2Fly/utr-enhanced/discussions/categories/q-a). Feature suggestions go to [Ideas](https://github.com/Wnt2Fly/utr-enhanced/discussions/categories/ideas). Bugs go to [GitHub Issues](https://github.com/Wnt2Fly/utr-enhanced/issues). Vulnerability reports follow [SECURITY.md](SECURITY.md). Pull requests follow [CONTRIBUTING.md](CONTRIBUTING.md). Do not attach credentials, VPN profiles, private backups, or unredacted screenshots.

Independent project. UniFi and Ubiquiti are names of their owner. Original project code is [MIT](LICENSE). Notices are in [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md). The short product warning is [DISCLAIMER.md](DISCLAIMER.md).

<a href="https://buymeacoffee.com/wnt2fly"><img src="https://cdn.buymeacoffee.com/buttons/v2/default-orange.png" alt="Buy me a coffee" height="40" width="auto"></a>
