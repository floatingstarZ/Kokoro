#!/usr/bin/env bash
# Run only in the lab's Ubuntu VM.
set -euo pipefail
cd "$HOME"
test -f /mnt/sta-deps/cudd.tar.gz
grep -q '^ID=ubuntu' /etc/os-release
if ! grep -qF " $(hostname)" /etc/hosts; then
  echo "127.0.1.1 $(hostname)" | sudo tee -a /etc/hosts >/dev/null
fi
packages=(build-essential cmake ninja-build swig bison flex libfl-dev m4 tcl-dev libeigen3-dev zlib1g-dev libgtest-dev git autoconf automake libtool pkg-config python3 time)
if test -e /mnt/sta-deps/debs/SHA256SUMS; then
  (cd /mnt/sta-deps/debs && sha256sum -c SHA256SUMS >/dev/null)
  offline=$(mktemp -d)
  mkdir "$offline/empty"
  : > "$offline/offline.list"
  sudo env DEBIAN_FRONTEND=noninteractive apt-get -o Dir::Etc::sourcelist="$offline/offline.list" \
    -o Dir::Etc::sourceparts="$offline/empty" install --no-install-recommends -y /mnt/sta-deps/debs/*.deb
else
  sudo sed -i 's|http://ports.ubuntu.com|https://ports.ubuntu.com|g' /etc/apt/sources.list.d/ubuntu.sources
  sudo -E apt-get -o DPkg::Lock::Timeout=180 -o Acquire::Retries=3 update
  sudo -E env DEBIAN_FRONTEND=noninteractive apt-get -o DPkg::Lock::Timeout=180 -o Acquire::Retries=3 install -y --no-install-recommends "${packages[@]}"
fi
mkdir -p cudd-src
tar -xf /mnt/sta-deps/cudd.tar.gz -C cudd-src
(cd cudd-src && autoreconf -fi && ./configure --prefix="$HOME/cudd" --disable-shared CFLAGS="-O2 -fPIC" && make -j4 && make install)
dpkg-query -W -f='${Package}\t${Version}\n' | sort > "$HOME/dpkg.tsv"
git config --global user.email opensta@localhost
git config --global user.name 'OpenSTA Experiment'
git config --global --add safe.directory /mnt/sta/code
