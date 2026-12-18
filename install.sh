#!/usr/bin/env bash
set -euo pipefail
ROOT=$(cd "$(dirname "$0")" && pwd)
case "${1:-help}" in
 check) exec "$ROOT/tools/stock90.sh" check;;
 trial) [[ ${3:-} == --confirm-stock ]] || { echo "Usage: ./install.sh trial runtime --confirm-stock"; exit 2; }; exec "$ROOT/tools/stock90.sh" trial "${2:-$ROOT/runtime}" --confirm-stock;;
 persist123|uninstall123) exec "$ROOT/tools/stock90.sh" "$@";;
 commit) [[ ${2:-} == --confirm-flash ]] || { echo 'Pass --confirm-flash to write persistent storage'; exit 2; }; exec "$ROOT/tools/stock90.sh" commit --confirm-flash;;
 remove) [[ ${2:-} == --confirm-remove ]] || { echo 'Pass --confirm-remove to remove owned installation'; exit 2; }; exec "$ROOT/tools/stock90.sh" remove --confirm-remove;;
 *) printf '%s\n' 'Usage: ./install.sh check | trial runtime --confirm-stock | commit --confirm-flash | remove --confirm-remove | persist123 BACKUP --confirm-persist123 | uninstall123 BACKUP --confirm-uninstall123' 'Set UTR_TARGET to your SSH alias (default: utr). BZ.6.6.123 trials require UTR_EXPERIMENTAL_6_6_123=1 (see BUILD.md).'; exit 2;;
esac
