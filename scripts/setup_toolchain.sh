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

log "Prefetch Nix flakes"
bash -lc "nix develop --accept-flake-config --command true"


log "Init submodules"
git submodule update -q --init --recursive

log "Apply patches"
apply_once "./src/greyhound_v1/ip/fabulous_fabric" "../../../../patches/greyhound_v1_makefile.patch"
apply_once "./src/greyhound_v1/ip/fabulous_fabric/fabulous_tiles" "../../../../../patches/greyhound_v1_tiles.patch"
apply_once "./src/greyhound_v2_base/ip/tile_library" "../../../../patches/greyhound_v2_tiles.patch"
apply_once "./src/greyhound_v2_coprocessor/ip/tile_library" "../../../../patches/greyhound_v2_tiles.patch"

log "Setup PDK"
nix develop --accept-flake-config --command bash -c "pushd src/greyhound_v2_base; make clone-pdk; popd;
                                                     pushd src/greyhound_v2_coprocessor; make clone-pdk; popd;"

log "Toolchain ready"
