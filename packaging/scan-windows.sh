#!/usr/bin/env bash
# Run on a disposable Ubuntu runner. Never publish on scanner or database failure.
set -euo pipefail
file="${1:?expected Windows installer}"
test -s "$file"
sudo apt-get update -qq
sudo apt-get install -y clamav
sudo systemctl stop clamav-freshclam.service
sudo freshclam --stdout
clamscan --fail-if-cvd-older-than=3 "$file"
sha256sum "$file"
