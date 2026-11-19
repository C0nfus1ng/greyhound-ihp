#!/usr/bin/env bash
# Build the frozen toolchain Linux x86_64; tested on Ubuntu 24.04
# Needs network access, about 40 GB of disk space and ~40 minutes.
#
#   sudo bash scripts/setup_toolchain.sh --install-deps   # once: Ubuntu/Debian packages
#   bash scripts/setup_toolchain.sh                       # default: Init nix toolchain, clone source code
#
# Applied patches are read from patches/*.
# The script is safe to rerun: finished clones are skipped and patches are applied once.
set -euo pipefail

APT_PACKAGES=(build-essential git curl sed coreutils findutils)

log() { printf '=== %s\n' "$*"; }
add_sub() { # Instanciate submodule
  git -C "$1" update-index --add --cacheinfo 160000,"$2","$3"
  git -C "$1" submodule update -q --init --recursive
}
apply_once() { # dir patch
  if git -C "$1" diff --quiet .; then git -C "$1" apply "$2"; fi
  git -C "$1" apply --reverse --check "$2"
}
clone() { # url dir commit
  test -d "$2/.git" || git clone -q --filter=blob:none "$1" "$2"
  git -C "$2" checkout -q --detach "$3"
  apply_once "$2" "$4"
}

if test "${1:-}" = "--install-deps"; then
  log "Install system packages: ${APT_PACKAGES[@]}"
  export DEBIAN_FRONTEND=noninteractive
  apt-get update
  apt-get install -y "${APT_PACKAGES[@]}"

  log "Install Nix"
  curl --proto '=https' --tlsv1.2 -fsSL https://artifacts.nixos.org/nix-installer | sh -s -- install --no-confirm --extra-conf "
      extra-substituters = https://nix-cache.fossi-foundation.org
      extra-trusted-public-keys = nix-cache.fossi-foundation.org:3+K59iFwXqKsL7BNu6Guy0v+uTlwsxYQxjspXzqLYQs=
      extra-experimental-features = nix-command flakes
  "

  log "Installed Nix"
  exit 0;
fi

log "Init Git"
if ! git -C . rev-parse 2>/dev/null; then
  git init --quiet && git add .
fi

mkdir -p "./src"

log "Prefetch Nix flakes"
bash -lc "nix develop --accept-flake-config --command true"

log "Setup Greyhound v1"
clone https://github.com/mole99/greyhound-ihp-v1 "./src/greyhound_v1" "3a31c932639cea8188fd75012f038e7c2a1efb8b" "../../patches/greyhound_v1.patch"
git -C "./src/greyhound_v1" submodule update -q --init --recursive
apply_once "./src/greyhound_v1/ip/fabulous_fabric" "../../../../patches/greyhound_v1_makefile.patch"
apply_once "./src/greyhound_v1/ip/fabulous_fabric/fabulous_tiles" "../../../../../patches/greyhound_v1_tiles.patch"

log "Setup Greyhound v2 base"
clone https://github.com/mole99/greyhound-ihp-v2 "./src/greyhound_v2_base" "3d4d6bee0b309814c74ddb3bbdd95a7f254ae3a8" "../../patches/greyhound_v2_base.patch"
add_sub "./src/greyhound_v2_base/" "ee4b5c07704398efec045a90f653816b1a170bb8" "ip/riscv-dbg"
apply_once "./src/greyhound_v2_base/ip/tile_library" "../../../../patches/greyhound_v2_tiles.patch"

log "Setup Greyhound v2 coprocessor"
clone https://github.com/mole99/greyhound-ihp-v2 "./src/greyhound_v2_coprocessor" "3d4d6bee0b309814c74ddb3bbdd95a7f254ae3a8" "../../patches/greyhound_v2_coprocessor.patch"
add_sub "./src/greyhound_v2_coprocessor/" "ee4b5c07704398efec045a90f653816b1a170bb8" "ip/riscv-dbg"
apply_once "./src/greyhound_v2_coprocessor/ip/tile_library" "../../../../patches/greyhound_v2_tiles.patch"

log "Setup PDK"
nix develop --accept-flake-config --command bash -c "pushd src/greyhound_v2_base; make clone-pdk; popd;
                                                     pushd src/greyhound_v2_coprocessor; make clone-pdk; popd;"

log "Toolchain ready"
