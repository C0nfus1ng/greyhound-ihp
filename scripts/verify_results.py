#!/usr/bin/env python
"""Verify the included results against regenerated ones.

Checks all files for integrity and runs against the created file's evidence.
"""


import argparse
import json
import hashlib
from pathlib import Path
from enum import Enum

def verify(file_paths: list[str], integrity_only: bool):
    # Verify included files integrity with hash
    log(Tag.INFO, f"=== Verify file integrity")
    verify_manifest(file_paths)

    if integrity_only:
        return

    log(Tag.INFO, f"=== Verify results")

    sim_results = {"results/greyhound_v1/simulation/results.json": [{"name": "greyhound_ihp_top_tb.test_fpga_blinky"}, {"name": "greyhound_ihp_top_tb.test_partial_2slots"}, {"name": "greyhound_ihp_top_tb.test_partial"}],
                   "results/greyhound_v2_base/simulation/results.json": [{"name": "FMD_QNC_greyhound_ihp_tb.test_hello_world"}, {"name": "FMD_QNC_greyhound_ihp_tb.test_fpga_blinky"}],
                   "results/greyhound_v2_coprocessor/simulation/results.json": [{"name": "FMD_QNC_greyhound_ihp_tb.test_hello_world"}, {"name": "FMD_QNC_greyhound_ihp_tb.test_fpga_all_ones"}, {"name": "FMD_QNC_greyhound_ihp_tb.test_fpga_all_zeros"}, {"name": "FMD_QNC_greyhound_ihp_tb.test_jtag_cpu"}, {"name": "FMD_QNC_greyhound_ihp_tb.test_jtag_upload"}, {"name": "FMD_QNC_greyhound_ihp_partial_tb.test_partial_extension_jtag"}, {"name": "FMD_QNC_greyhound_ihp_partial_tb.test_partial_2slots_jtag"}, {"name": "FMD_QNC_greyhound_ihp_partial_tb.test_trigger_slots"}, {"name": "FMD_QNC_greyhound_ihp_partial_tb.test_partial_extension_cpu"}, {"name": "FMD_QNC_greyhound_ihp_partial_tb.test_flash_image"}],
                   "results/greyhound_v2_coprocessor/simulation/results_GL.json": [{"name": "FMD_QNC_greyhound_ihp_partial_tb.test_partial_extension_jtag"}, {"name": "FMD_QNC_greyhound_ihp_partial_tb.test_trigger_slots"}]}

    sim_results_extracted = []

    for sim_log, sim_tests in sim_results.items():
        try:
            with Path(sim_log).resolve().open("r", encoding="utf-8") as f:
                try:
                    results_log = json.load(f)
                    for sim_test in sim_tests:
                        sim_test["done"] = False
                        sim_test["result"] = False

                    for sim_result_test in results_log["tests"]:
                        for sim_test in sim_tests:
                            if (sim_test["name"] == sim_result_test["test"]):
                                sim_test["done"] = True
                                sim_test["result"] = (sim_result_test["status"] == "PASS") and (sim_result_test["return_status"] == "SUCCESS")
                                break

                    for sim_test in sim_tests:
                        if sim_test["done"] and sim_test["result"]:
                            log(Tag.PASS, f"Simulation completed: {sim_log} --- {sim_test["name"]}")

                            def sim_check(result_wave, reference_wave, result_info, reference_info, wave_name_key, info_standalone):
                                with (Path(result_wave).resolve().open("r", encoding="utf-8") as wave, Path(result_info).resolve().open("r", encoding="utf-8") as info,
                                     Path(reference_wave).resolve().open("r", encoding="utf-8") as wave_ref, Path(reference_info).resolve().open("r", encoding="utf-8") as info_ref):
                                    wave_load = json.load(wave)
                                    wave_load_ref = json.load(wave_ref)
                                    info_load = json.load(info)
                                    info_load_ref = json.load(info_ref)

                                    def wave_check():
                                        for wave in wave_load:
                                            if "name" in wave.keys() and wave["name"] == wave_name_key:
                                                for wave_ref in wave_load_ref:
                                                    if "name" in wave_ref.keys() and wave_ref["name"] == wave_name_key:
                                                        if len(wave["values"]) != len(wave_ref["values"]):
                                                            log(Tag.FAIL, f"Simulation waveform range differs {sim_test["name"]}")
                                                            return
                                                        
                                                        for wave_val_i in range(len(wave_ref["values"])):
                                                            if wave["values"][wave_val_i][1] != wave_ref["values"][wave_val_i][1]:
                                                                log(Tag.FAIL, f"Simulation waveform non-confirming {sim_test["name"]}")
                                                                return
                                        
                                        log(Tag.PASS, f"Verified simulation waveform {sim_test["name"]}")

                                    def info_check():
                                        for info in info_load:
                                            if "name" in info.keys() and (("standalone" in info["name"])^info_standalone):
                                                for info_ref in info_load_ref:
                                                    if "name" in info_ref.keys() and info["name"] == info_ref["name"]:
                                                        if info["column_headers"] != info_ref["column_headers"] or info["frames"] != info_ref["frames"] or info["size"] != info_ref["size"]:
                                                            log(Tag.FAIL, f"Simulation bitstreams differ {sim_test["name"]}")
                                                            return

                                        log(Tag.PASS, f"Verified simulation bitstream size {sim_test["name"]}")

                                    wave_check()
                                    info_check()

                            if sim_test["name"] in ["FMD_QNC_greyhound_ihp_partial_tb.test_trigger_slots"] and "GL" not in sim_log:
                                sim_check("results/greyhound_v2_coprocessor/simulation/trigger_slots.json", "reference/greyhound_v2_coprocessor/simulation/trigger_slots.json", 
                                          "results/greyhound_v2_coprocessor/simulation/bitstream_info.json", "reference/greyhound_v2_coprocessor/simulation/bitstream_info.json",
                                          "FMD_QNC_greyhound_ihp_partial_tb.FMD_QNC_greyhound_ihp.i_greyhound_ihp.fabric_spi_controller.busy_o", False)
                                sim_results_extracted += ["results/greyhound_v2_coprocessor/simulation/trigger_slots.json", "results/greyhound_v2_coprocessor/simulation/bitstream_info.json"]

                            elif sim_test["name"] in ["FMD_QNC_greyhound_ihp_partial_tb.test_flash_image"] and "GL" not in sim_log:
                                sim_check("results/greyhound_v2_coprocessor/simulation/flash_image.json", "reference/greyhound_v2_coprocessor/simulation/flash_image.json", 
                                          "results/greyhound_v2_coprocessor/simulation/bitstream_info.json", "reference/greyhound_v2_coprocessor/simulation/bitstream_info.json",
                                          "FMD_QNC_greyhound_ihp_partial_tb.FMD_QNC_greyhound_ihp.i_greyhound_ihp.fabric_spi_controller.busy_o", True)
                                sim_results_extracted += ["results/greyhound_v2_coprocessor/simulation/bitstream_info.json", "results/greyhound_v2_coprocessor/simulation/flash_image.json"]

                        elif sim_test["done"] and not sim_test["result"]:
                            log(Tag.FAIL, f"Failed simulation: {sim_log} --- {sim_test["name"]}")
                        elif not sim_test["done"] and sim_test["name"] in ["greyhound_ihp_top_tb.test_partial", "FMD_QNC_greyhound_ihp_partial_tb.test_flash_image", "FMD_QNC_greyhound_ihp_partial_tb.test_partial_extension_cpu"]:
                            log(Tag.WARN, f"Simulation not done (Only ran --sim?): {sim_log} --- {sim_test["name"]}")
                            sim_results_extracted += ["results/greyhound_v2_coprocessor/simulation/bitstream_info.json", "results/greyhound_v2_coprocessor/simulation/flash_image.json", "results/greyhound_v2_coprocessor/simulation/partial_extension_cpu.json"]
                        else:
                            log(Tag.WARN, f"Missing simulation: {sim_log} --- {sim_test["name"]}")

                except ValueError:
                    log(Tag.WARN, f"Invalid simulation result {sim_log}")
                    continue
        except OSError as exc:
            log(Tag.WARN, f"No simulation results {sim_log}")

    verify_manifest(file_paths, list(sim_results.keys())+list(set(sim_results_extracted)))


def verify_manifest(file_paths: list[str], results_except=None, ):
    manifest = Path("MANIFEST.sha256").resolve()
    config = Path("reference/recreate_result_values_config.json")

    if results_except:
        file_paths = [path.replace("reference/", "results/", 1) for path in file_paths if path.startswith("reference/") and path.replace("reference/", "results/", 1) not in results_except]

    files_to_check = [Path(p) for p in file_paths if (Path(p).name not in [manifest.name, config.name])]
    expected_hashes: dict[str, str] = {}

    try:
        with manifest.open("r", encoding="utf-8") as f:
            for line_number, line in enumerate(f, start=1):
                line = line.rstrip("\n")

                if not line.strip():
                    continue

                try:
                    expected_hash, file_path = line.split(maxsplit=1)
                except ValueError:
                    log(Tag.WARN, f"Invalid manifest entry at line {line_number}: {line}")
                    continue

                if results_except:
                    file_path = file_path.replace("reference/", "results/", 1)
                
                expected_hashes[file_path.strip()] = expected_hash.lower()

    except OSError as exc:
        log(Tag.FAIL, f"Cannot read manifest {manifest}: {exc}")
        return

    # Verify each requested file.
    for file_path in files_to_check:
        path = str(file_path)

        if not file_path.is_file():
            log(Tag.WARN, f"File does not exist (Only ran --sim? No --synth?): {path}")
            continue

        if path not in expected_hashes:
            log(Tag.WARN, f"File not found in manifest: {path}")
            continue

        try:
            digest = hashlib.sha256()

            with file_path.open("rb") as f:
                for chunk in iter(lambda: f.read(8196), b""):
                    digest.update(chunk)

            actual_hash = digest.hexdigest()
            expected_hash = expected_hashes[path]

            if actual_hash != expected_hash:
                log(Tag.FAIL, f"SHA-256 mismatch for {path}: expected {expected_hash}, got {actual_hash}")
            else:
                log(Tag.PASS, f"Verified: {path}")

        except OSError as exc:
            log(Tag.WARN, f"Cannot read file {path}: {exc}", path, exc)

class Tag(Enum):
    INFO = ("INFO", "\033[0m")
    WARN = ("WARN", "\033[33m")
    FAIL = ("FAIL", "\033[31m")
    PASS = ("PASS", "\033[32m")

def log(tag: Tag, message: str) -> None:
    if tag == Tag.INFO:
        print(message)
        return

    label, color = tag.value
    print(f"{color}{label}{Tag.INFO.value[1]}: {message}")

if __name__ == "__main__":
    arg_parser = argparse.ArgumentParser(description="Verifies against expected output if results are generated beforehand, otherwise only the integrity of the results is verified.")
    arg_parser.add_argument("--integrity", action="store_true", help="Verify integrity of files only.")
    arg_parser.add_argument("files", nargs="+", help="Git tracket files.")

    args = arg_parser.parse_args()

    verify(args.files, args.integrity)
 