# Greyhound DPRR Artifacts

Artifact for the paper *Enabling Dynamic Partial Reconfiguration and Relocation in FABulous eFPGAs* (anonymous submission).

It contains the source code (patches for the SoC repositories [Greyhound v1](https://github.com/mole99/greyhound-ihp-v1) and [Greyhound v2](https://github.com/mole99/greyhound-ihp-v2)). A setup script to apply those patches, setup the toolchain and run the experiments of the paper. It uses a Nix environment fossi cache as in [LibreLane](https://librelane.readthedocs.io/en/latest/installation/nix_installation/installation_linux.html) to freeze package versions. The scripts target Ubuntu based systems as simulation was done on Ubuntu 26.04 LTS. 

The hardware measurements (Greyhound v1's IOs measured with an PicoScope 2205MSO in multiple passes) can be repeated with the patched sources, and the bringup Repository [Greyhound IHP Bringup](https://github.com/mole99/greyhound-ihp-bringup).


## Contents
```text
.gitignore                          Git ignore build source files and extracted results
flake.lock                          Nix flake version lock
flake.nix                           Nix flake configuration
LICENSE                             Applied license
MANIFEST.sha256                     File integrity hashes
README.md                           This file
shell.nix                           Nix shell configuration
nix/                                Folder containing Nix flake package configurations
  cocotbext-jtag.nix                cocotb JTAG integration
  cocotbext-spi.nix                 cocotb SPI integration
  cocotbext-uart.nix                cocotb UART integration
  FABulous-bit-gen.nix              python FABulous bit generation
  fabulous-fpga.nix                 FABulous python configuration parser
  fasm.nix                          FASM python parser
  pylibfst.nix                      GTKWave .fst python library
patches/                            Folder containing source code patches
  greyhound_v1_tiles.patch          eFPGA tile patches for rebuilding
  greyhound_v1.patch                DPRR enabling source code patch including test benches
  greyhound_v2_base.patch           JTAG baseline patch including test benches
  greyhound_v2_coprocessor.patch    DPRR enabling source code patch including test benches
  greyhound_v2_tiles.patch          eFPGA tile patches for rebuilding
reference/                          Reference files for verification
  table3.tex                        Paper LaTeX Table 3
  table4.tex                        Paper LaTeX Table 4
  text_values.tex                   Paper values as used in the paper text
  greyhound_v1/                     Greyhound v1 result/verification files
    bitstreams/                     Pre compiled known good bitstreams
    partitioning/                   Partitioning layout used in the tests, view with scripts/show_partitioning.sh
    simulation/                     Simulation results extracted
  greyhound_v2_base/                Greyhound v2 base version result/verification files
    bitstreams/                     Pre compiled known good bitstreams
    simulation/                     Simulation results extracted
    synthesis/                      Synthesis results extracted
  greyhound_v2_coprocessor/         Greyhound v2 coprocessor version result/verification files
    bitstreams/                     Pre compiled known good bitstreams
    partitioning/                   Partitioning layout used in the tests, view with scripts/show_partitioning.sh
    simulation/                     Simulation results extracted
    synthesis/                      Synthesis results extracted
scripts/                            Scripts for setup/simulation/synthesis commands
  build_sources.sh                  Build and verify source files
  extract_results.py                Extract results for deffered verification
  recreate_result_values.py         Recreate LaTeX tables and values
  setup_toolchain.sh                Install debian packages, setup nix packages, setup and patch source code
  show_partitioning.sh              Show partitioning set used
  verify_results.py                 Verify results against reference
```

## Paper-to-artifact map
| Paper item | Bundled data | Produced by |
|---|---|---|
| Hardware bistreams | `reference/greyhound_v1/bitstreams` | `scripts/build_sources.sh --rebuild` |
| Yosys synthesis values | `reference/greyhound_v2_base/synthesis/yosys_stat.json`,  `reference/greyhound_v2_coprocessor/synthesis/yosys_stat.json` | `scripts/build_sources.sh --extract-only`, `scripts/build_sources.sh --verify` |
| Final synthesis values | `reference/greyhound_v2_base/synthesis/metrics.json`, `reference/greyhound_v2_coprocessor/synthesis/metrics.json` | `scripts/build_sources.sh --extract-only`, `scripts/build_sources.sh --verify` |
| Software substitution and DPRR simulation | `reference/greyhound_v2_coprocessor/simulation/flash_image.json`, `reference/greyhound_v2_coprocessor/simulation/results.json` | `scripts/build_sources.sh --extract-only`, `scripts/build_sources.sh --verify` |
| Relocation overhead | `reference/greyhound_v2_coprocessor/simulation/flash_image.json`, `reference/greyhound_v2_coprocessor/simulation/trigger_slots.json` | `scripts/build_sources.sh --extract-only`, `scripts/build_sources.sh --verify` |
| Relocation bitstream break-even point | `reference/greyhound_v2_coprocessor/simulation/bitstream_info.json`, | `scripts/build_sources.sh --extract-only`, `scripts/build_sources.sh --verify` |
| Table 1 | `reference/greyhound_v1/partitioning/*` | User pre-configured |
| Table 2 | `reference/greyhound_v2_coprocessor/partitioning/*`  |  User pre-configured |
| Table 3 | `reference/greyhound_v2_coprocessor/simulation/bitstream_info.json` | `scripts/build_sources.sh --extract-only`, `scripts/build_sources.sh --verify` |
| Table 4 | `reference/greyhound_v2_coprocessor/simulation/flash_image.json` | `scripts/build_sources.sh --extract-only`, `scripts/build_sources.sh --verify` |


## Source Scripts
The source scripts are used to setup the toolchain, source files and verify the results. A quick setup for Ubuntu is shown below. The script also provides a `--rebuild` flag to rebuild the used bitstreams. The rebuild achieves even with set seeds for nextpnr not the same routing for each run. Thus the verification uses the included bitstreams to achieve determinism. When using the simulation and verification with the rebuild resources the extracted values may change and the verification may fail. A strong indicator for correct functionality using only the included verification is the completion of the simulation as a `PASS`.

```text
sudo bash scripts/setup_toolchain.sh --install-deps
bash scripts/setup_toolchain.sh
bash scripts/build_sources.sh
bash scripts/build_sources.sh --sim
bash scripts/build_sources.sh --synth
bash scripts/build_sources.sh --verify
```

The `--sim` flag does a quick simulation run to check overall implementation. Use the `--sim-full` flag for a complete run recreating all data. A complete rebuild is shown below.

```text
sudo bash scripts/setup_toolchain.sh --install-deps
bash scripts/setup_toolchain.sh
bash scripts/build_sources.sh
bash scripts/build_sources.sh --sim-full
bash scripts/build_sources.sh --synth
bash scripts/build_sources.sh --verify
```

The source simulations recreate all used results, the source contains more simulations than used in this work. Those can be run as specified in the respective README files. Verification passes if all verify messages print PASS. Other possible states include WARN and FAIL. WARN is emitted when not all files have been recreated, like with the quick verification.

The simulation is equipped with checks to determin a simulation stalling by checking the simulation file modification timestamp, and an timeout. The timeout in seconds may be set with the `TIMEOUT` environment varible. The modification timeout is set in seconds by the `MFILE_TIMEOUT`. Those timeouts are applied in the Makefiles under the `tb` folder in the correspoinding source code.


## Scope and limits
* The hardware tests can be performed with the pre-compiled binaries. Uploading the firmware requires manual intervention during uploading for jumper setting.
* Synthesis is limited by the package size of Greyhound, and performed for a 50MHz target frequency.
* DPR is implemented by rewriting the design model files, limiting routing through those files.
* Relocation is limited to homogenous partitions only.
* The same results can be achieved with the packaged bitstreams, as nextpnr even with a set seed produces different wire routings.