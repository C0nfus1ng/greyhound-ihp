#!/usr/bin/env python
"""Extract data points from .fst simlulation files.
"""

import argparse
import json
import re
import pylibfst
from pathlib import Path

def extract_result(result_paths: list[str]):
    result_path = result_paths[0]
    path = (Path.cwd() / result_path).resolve()

    if path.is_file():
        with path.open("r", encoding="utf-8") as file:
            results = {"tests": [], "summary": {}}
            
            test_pattern = re.compile(r"^\*\*\s+(\S+)\s+(PASS|FAIL|SKIP)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+"
                                      r"(SUCCESS|TIMEOUT|HUNGUP|KILLED|NOT_FOUND|UNKNOWN)\s+\((-?\d+)\)\s+\*\*\s*$")
            summary_pattern = re.compile(r"TESTS=(\d+)\s+PASS=(\d+)\s+FAIL=(\d+)\s+SKIP=(\d+)\s+SUCCESS=(\d+)\s+TIMEOUT=(\d+)\s+HUNGUP=(\d+)"
                                         r"\s+KILLED=(\d+)\s+NOT_FOUND=(\d+)\s+UNKNOWN=(\d+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)")
            summary_keys = ["tests", "pass", "fail", "skip", "success", "timeout", "hungup", "killed", "not_found", "unknown"]

            for line in file:
                test_match = test_pattern.match(line)
                summary_match = summary_pattern.search(line)

                if test_match:
                    (test_name, status, sim_time, real_time, ratio, return_status, return_value) = test_match.groups()
                    results["tests"].append({
                        "test": test_name,
                        "status": status,
                        "sim_time_ns": float(sim_time),
                        "real_time_s": float(real_time),
                        "ratio_ns_per_s": float(ratio),
                        "return_status": return_status,
                        "return_value": int(return_value)
                    })
                elif summary_match:
                    values = summary_match.groups()

                    results["summary"] = {
                        **{key: int(value) for key, value in zip(summary_keys, values[:10])},
                        "sim_time_ns": float(values[10]),
                        "real_time_s": float(values[11]),
                        "ratio_ns_per_s": float(values[12])
                    }
                elif (line.strip() == "") or (set(line.strip()) == {"*"}) or ("** TEST " in line):
                    continue
                else:
                    results = {"unknown_file_format": str(path)}
                    break
    else:
        results = {"file_not_found": str(path)}

    dump_json(results, result_path, f"simulation/results_GL.json" if "GL" in result_path else f"simulation/results.json")


def extract_bitstream(bitstream_paths: list[str]):
    extracted_bitstreams = []

    for bitstream_path in bitstream_paths:
        path = (Path.cwd() / bitstream_path).resolve()
        
        if not path.is_file():
            extracted_bitstreams.append({"file_not_found": str(path)})
            continue

        if path.suffix == ".bit":
            with open(path, 'rb') as file_in:
                data = file_in.read()
        elif path.suffix == ".hex":
            with open(path, 'r') as file_in:
                data = bytes.fromhex(file_in.read())
        else:
            extracted_bitstreams.append({"unknown_file_format": str(path)})
            continue

        seek_word = int.from_bytes(data[:4], "big")
        seek_stream_start = False
        column_headers = 0
        i_byte = 1
        while_break = False
        while 0xFAB0FAB1 != seek_word:
            if seek_stream_start and ((seek_word & 0xFFF00000) == (0x5E7<<20)):
                column_headers += 1

            if seek_word == 0x00AAFF01:
                seek_stream_start = True

            if len(data) < (i_byte+4):
                while_break = True
                break

            seek_word = int.from_bytes(data[i_byte:i_byte+4], "big")
            i_byte += 1

        if while_break:
            extracted_bitstreams.append({"unknown_file_format": str(path)})
            continue

        i_byte += 3
        payload_start = i_byte
        while_break = False
        cols = set()
        while 0x00100000 != seek_word:
            if len(data) < (i_byte+4):
                while_break = True
                break

            seek_word = int.from_bytes(data[i_byte:i_byte+4], "big")
            if 0x00100000 != seek_word:
                cols.add(seek_word&0xF800_0000)
                i_byte += 76

        if while_break:
            extracted_bitstreams.append({"unknown_file_format": str(path)})
            continue

        frames = int((i_byte-payload_start)/(19*4)) # Only Greyhound v2
        print(f"Len cols: {len(cols)}. Cols {cols}")
        full_size = int(4+payload_start+len(cols)*20*19*4)
        extracted_bitstreams.append({"name": bitstream_path, "column_headers": column_headers, "frames": frames, "size": len(data), "full_size": full_size})

    dump_json(extracted_bitstreams, bitstream_paths[0], f"simulation/bitstream_info.json")


def extract_synth(synth_path: str, cell_sizes_arg: list[str]):
    path = (Path.cwd() / synth_path).resolve()
    cell_sizes = cell_sizes_arg[0]
    path_cells = (Path.cwd() / cell_sizes).resolve()

    metrics = cell_sizes_arg[1]
    patch_metrics = (Path.cwd() / metrics).resolve()

    if path.is_file() and path_cells.is_file():
        with path.open("r", encoding="utf-8") as file:
            extracted_synth = json.load(file)

        modules = extracted_synth.get("modules", {})
        extracted_module_cells = {}
        extracted_module_cells["spi_controller"] = extracted_synth["modules"]["\\fabric_spi_controller$FMD_QNC_greyhound_ihp.i_greyhound_ihp.fabric_spi_controller"]["num_cells_by_type"]
        extracted_module_cells["soc"] = extracted_synth["design"]["num_cells_by_type"]

        with path_cells.open("r", encoding="utf-8") as file:
            extracted_cells = json.load(file)

        cells = {}
        for module_cells_name, module_cells in extracted_module_cells.items():
            cells[module_cells_name] = {}
            for module_cell_name, module_cell_count in module_cells.items():
                if module_cell_name in ["sg13g2_a21o_1", "sg13g2_a21oi_1", "sg13g2_a221oi_1", "sg13g2_a22oi_1", "sg13g2_and2_1", "sg13g2_and3_1", "sg13g2_and4_1", "sg13g2_dfrbpq_1", "sg13g2_inv_1", 
                                        "sg13g2_lgcp_1", "sg13g2_mux2_1", "sg13g2_mux4_1", "sg13g2_nand2_1", "sg13g2_nand2b_1", "sg13g2_nand3_1", "sg13g2_nand3b_1", "sg13g2_nand4_1", "sg13g2_nor2_1", 
                                        "sg13g2_nor2b_1", "sg13g2_nor3_1", "sg13g2_nor4_1", "sg13g2_o21ai_1", "sg13g2_or2_1", "sg13g2_or3_1", "sg13g2_or4_1", "sg13g2_xnor2_1", "sg13g2_xor2_1"]:

                    cells[module_cells_name][module_cell_name] = {"count": module_cell_count, "area_per": extracted_cells["modules"][module_cell_name]["attributes"]["area"]}
    else:
        cells = {"file_not_found": str(path)}

    dump_json(cells, synth_path, f"synthesis/yosys_stat.json")

    if patch_metrics.is_file():
        with patch_metrics.open("r", encoding="utf-8") as file:
            extracted_metrics = json.load(file)

        metrics = {"area": {"logic": {"inv": extracted_metrics["design__instance__area__class:inverter"], "clk_gates": extracted_metrics["design__instance__area__class:clock_gate_cell"], "sequential": extracted_metrics["design__instance__area__class:sequential_cell"], "combinational": extracted_metrics["design__instance__area__class:multi_input_combinational_cell"]},
                            "cts": {"repair_buffer": extracted_metrics["design__instance__area__class:timing_repair_buffer"], "clock_buffer": extracted_metrics["design__instance__area__class:clock_buffer"], "clock_inverter": extracted_metrics["design__instance__area__class:clock_inverter"]}},
                   "timing": {"fast_corner": {"hold_slack": extracted_metrics["timing__hold__ws__corner:nom_fast_1p32V_m40C"] , "setup_slack": extracted_metrics["timing__setup__ws__corner:nom_fast_1p32V_m40C"]},
                              "typ_corner": {"hold_slack": extracted_metrics["timing__hold__ws__corner:nom_typ_1p20V_25C"] , "setup_slack": extracted_metrics["timing__setup__ws__corner:nom_typ_1p20V_25C"]},
                              "slow_corner": {"hold_slack": extracted_metrics["timing__hold__ws__corner:nom_slow_1p08V_125C"] , "setup_slack": extracted_metrics["timing__setup__ws__corner:nom_slow_1p08V_125C"]}}}
    else:
        metrics = {"file_not_found": str(path)}

    dump_json(metrics, synth_path, f"synthesis/metrics.json")

def extract_fst(fst_path: str, waveform_names: list[str]):
    path = (Path.cwd() / fst_path).resolve()
    fst = pylibfst.lib.fstReaderOpen(str(path).encode("UTF-8"))

    if fst != pylibfst.ffi.NULL:
        _, waveforms = pylibfst.get_scopes_signals2(fst)

        results = []
        results_by_handle = {}

        for name in waveform_names:
            waveform = waveforms.by_name.get(name)
            if waveform is None:
                results.append({"waveform_not_found": name})
                continue

            result = {"name": name, "values": []}
            results.append(result)
            results_by_handle[int(waveform.handle)] = result

        previous_values = {}

        def record_change(time, handle, value):
            result = results_by_handle.get(int(handle))

            if result is None:
                return

            if isinstance(value, bytes):
                value = value.decode("utf-8", errors="replace")
            else:
                value = pylibfst.helpers.string(value)

            if previous_values.get(handle) == value:
                return

            previous_values[handle] = value
            result["values"].append((int(time), value))

        def value_change_callback(data, time, handle, value):
            record_change(time, handle, value)

        def value_change_callback_varlen(data, time, handle, value, length):
            raw = pylibfst.ffi.buffer(value, length)[:]
            record_change(time, handle, raw)

        pylibfst.lib.fstReaderClrFacProcessMaskAll(fst)

        for handle in results_by_handle.keys():
            pylibfst.lib.fstReaderSetFacProcessMask(fst, handle)

        pylibfst.helpers.fstReaderIterBlocks2(fst, value_change_callback, value_change_callback_varlen)
        pylibfst.lib.fstReaderClose(fst)

    else:
        results = [{"file_not_found": str(path)}]

    dump_json(results, fst_path, f"simulation/{Path(fst_path).parent.name}.json")


def dump_json(result, result_path: str, output_file_rel: str):
    results_dir = Path("results")

    if "greyhound_v1" in result_path:
        output_dir = results_dir / "greyhound_v1"
    elif "greyhound_v2_base" in result_path:
        output_dir = results_dir / "greyhound_v2_base"
    elif "greyhound_v2_coprocessor" in result_path:
        output_dir = results_dir / "greyhound_v2_coprocessor"
    else:
        output_dir = results_dir

    output_path = output_dir / output_file_rel
    with output_path.open("w", encoding="utf-8") as f:
        json.dump(result, f, indent=2)


if __name__ == "__main__":
    arg_parser = argparse.ArgumentParser(description="Extract results for verification.")
    arg_parser.add_argument("--bit", action="store_true", help="Extract frame info from bitstream files (.hex/.bit).")
    arg_parser.add_argument("--fst", help="Extract given waveforms from an .fst file, append the waveforms to extract.")
    arg_parser.add_argument("--log", action="store_true", help="Extract simulation result from result.log file.")
    arg_parser.add_argument("--synth", help="Extract yosys synth from .json file, append the cell area .json file and final .json file.")
    arg_parser.add_argument("additional", nargs="+", help="Additional arguments for a switch to extract data from.")

    args = arg_parser.parse_args()
    if args.fst:
        extract_fst(args.fst, args.additional)

    if args.synth:
        extract_synth(args.synth, args.additional)

    if args.bit:
        extract_bitstream(args.additional)
    
    if args.log:
        extract_result(args.additional)
