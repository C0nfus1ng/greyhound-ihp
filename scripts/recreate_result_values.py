#!/usr/bin/env python
"""Recreate claimed numbers and tables.

Creates the claimed values and tables from the extracted data, and may recreate the MANIFEST.sha256
"""

import argparse
import json
import hashlib
from pathlib import Path
from enum import Enum
import math

class StaticRelPos(Enum):
    BELOW_ABOVE = 3
    ABOVE       = 2
    BELOW       = 1
    NEITHER     = 0

def calculate_upload_time(dedup_size, i_throughput, c_h=0, f=0, t_jump=1320, t_seq=1320, static_rel_pos=StaticRelPos.NEITHER):
    return (dedup_size/i_throughput)+(calculate_overhead_share(c_h, f, t_jump, t_seq, static_rel_pos)*1e-9)

def calculate_overhead_share(c_h, f, t_jump=1320, t_seq=1320, static_rel_pos=StaticRelPos.BELOW):
    return (2*t_jump + t_seq)*(2 if c_h > 0 and c_h < f else 1)+c_h*t_seq+(t_jump*c_h*(3 if static_rel_pos==StaticRelPos.BELOW_ABOVE else (2 if static_rel_pos==StaticRelPos.ABOVE else (1 if static_rel_pos==StaticRelPos.BELOW else 0))))

def calculate_relocation_bitstreams(s_full, s_real, d_avg, r_pos):
    return math.ceil((s_full-s_real)/(d_avg*(r_pos-1)))

def convert_byte_to_chunk(s_bytes):
    return math.ceil(s_bytes/2048)

def recreate_figures():
    config_path = Path("reference/recreate_result_values_config.json")

    with config_path.open("r", encoding="utf-8") as file:
        config = json.load(file)

    json_files = config["json_files"]
    standalone_order = config["standalone_order"]
    flash_image_order = config["flash_image_order"]
    simulation_dir = Path("greyhound_v2_coprocessor/simulation")

    def load_json_results():
        loaded = {}

        for name, filename in json_files.items():
            loaded[name] = []

            for directory in ("results", "reference"):
                path = (Path.cwd() / directory / simulation_dir / filename).resolve()

                if not path.is_file():
                    continue

                with path.open("r", encoding="utf-8") as file:
                    data = json.load(file)

                for data_entry in data:
                    if "file_not_found" in data_entry:
                        log(Tag.WARN, f"Retrieve some data from reference (Only ran --sim? No --synth?): {str(path)}")
                        path_ref = (Path.cwd() / "reference" / simulation_dir / filename).resolve()
                        
                        with path_ref.open("r", encoding="utf-8") as file_ref:
                            data_ref = json.load(file_ref)

                        data = [d for d in data if "file_not_found" not in d]
                        names_in_data = {d["name"] for d in data}
                        data = data + [d for d in data_ref if d["name"] not in names_in_data]
                        break

                loaded[name] = data
                break

        return loaded

    def get_upload_times(waveforms, busy_wave, table_labels, get_label_funct):
        upload_durations = {}
        upload_timestamps = {}

        for waveform, standalone in waveforms:
            if waveform["name"] != busy_wave:
                continue

            previous_value = 0
            upload_index = 0
            start_time = None

            for timestamp, value in waveform["values"]:
                current_value = int(value)

                if current_value == 1:
                    start_time = timestamp

                elif current_value == 0:
                    end_time = timestamp

                    if previous_value == 1 and start_time is not None:
                        label = get_label_funct(upload_index, standalone, table_labels)
                        duration = end_time - start_time

                        if label != "IGNORE":
                            upload_durations.setdefault(label, []).append(duration)
                            upload_timestamps.setdefault(label, []).append((start_time, end_time))

                        upload_index += 1
                        start_time = None

                previous_value = current_value

        return (upload_timestamps, {label: sum(durations) / len(durations) for label, durations in upload_durations.items()})

    # Load the simulation data
    data = load_json_results()

    def create_table6_5():
        label_index = 0
        labels = ["cpu", "controller", "peripheral", "jtag"]

        def get_label(index, standalone, label):
            nonlocal label_index

            if index == 0:
                label_index += 1
                return label[label_index-1]

            return "IGNORE"

        waveforms = [(waveform, standalone) for key, standalone in (("jtag_cpu", False),("fpga_all_zeros", False),("fpga_all_ones", False),("jtag_upload", False)) for waveform in data[key]]
        _, full_upload_times = get_upload_times(waveforms, "FMD_QNC_greyhound_ihp_tb.FMD_QNC_greyhound_ihp.i_greyhound_ihp.fabric_config_busy", labels, get_label)

        full_throughput = {}

        for key,time in full_upload_times.items():
            full_throughput[key] = 18246/(time*1e-12)

        with Path("results/table6.5.tex").open("w", encoding="utf-8", newline="\n") as file:
            file.write(r"% Generated by scripts/recreate_result_values.py --tables; do not edit."+f"\n"+
                        r"\def\reconfCPU{"+f"{full_upload_times["cpu"]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\reconfController{"+f"{full_upload_times["controller"]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\reconfPeripheral{"+f"{full_upload_times["peripheral"]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\reconfJTAG{"+f"{full_upload_times["jtag"]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\throughputCPU{"+f"{full_throughput["cpu"]*1e-6:.2f}"+r"}"+f"\n"+
                        r"\def\throughputController{"+f"{full_throughput["controller"]*1e-6:.2f}"+r"}"+f"\n"+
                        r"\def\throughputPeripheral{"+f"{full_throughput["peripheral"]*1e-6:.2f}"+r"}"+f"\n"+
                        r"\def\throughputJTAG{"+f"{full_throughput["jtag"]*1e-3:.2f}"+r"}"f"\n")

        return {"throughput": full_throughput, "upload_time": full_upload_times}

    data_table6_5 = create_table6_5()

    def create_figure6_7():
        standalone_labels = ["static", "interleave-slot1", "combine-slot2", "function-slot1"]
        flash_image_labels = ["static-full", "direct-out", "straight-through", "left-shift1", "crossover", "right-shift", "left-shift2", "graycode", "static", "combine-slot2", "interleave-slot1", "function-slot2", "all-zeros"]

        def get_label_controller(index, standalone, label):
            if standalone:
                return f"standalone "+standalone_labels[index]

            return f"flash_image "+flash_image_labels[index]


        controller_busy_waveforms = [(waveform, standalone) for key, standalone in (("trigger_slots", True),("flash_image", False)) for waveform in data[key]]
        controller_busy_upload_timestamps, _ = get_upload_times(controller_busy_waveforms, "FMD_QNC_greyhound_ihp_partial_tb.FMD_QNC_greyhound_ihp.i_greyhound_ihp.fabric_spi_controller.busy_o", [], get_label_controller)


        label_index = 0
        partial_extension_cpu_labels = ["static", "direct-out", "left-shift", "straight-through1", "right-shift", "crossover", "graycode", "straight-through2"]
        partial_extension_jtag_labels = ["static", "direct-out", "straight-through1", "crossover", "graycode", "straight-through2"]
        partial_2slots_jtag_labels = ["static", "interleave-slot1", "combine-slot2", "combine-slot1", "function-slot2"]

        def get_label(index, standalone, label):
            nonlocal label_index

            if index == 0:
                label_index += 1

            if label_index == 1:
                return f"ex_cpu "+partial_extension_cpu_labels[index]
            elif label_index == 2:
                return f"ex_jtag "+partial_extension_jtag_labels[index]
            elif label_index == 3:
                return f"2slots_jtag "+partial_2slots_jtag_labels[index]

            return "IGNORE"

        periph_busy_waveforms = [(waveform, standalone) for key, standalone in (("partial_extension_cpu", False),("partial_extension_jtag", False),("partial_2slots_jtag", False)) for waveform in data[key]]
        periph_busy_upload_timestamps, _ = get_upload_times(periph_busy_waveforms, "FMD_QNC_greyhound_ihp_partial_tb.FMD_QNC_greyhound_ihp.i_greyhound_ihp.fabric_config_busy", [], get_label)

        with Path("results/sim_busy_partial_val.tex").open("w", encoding="utf-8", newline="\n") as file:
            file.write(r"% Generated by scripts/recreate_result_values.py --tables; do not edit."+f"\n"+
                        r"\def\fiTA{"+f"{controller_busy_upload_timestamps["flash_image static-full"][0][0]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\fiTB{"+f"{controller_busy_upload_timestamps["flash_image static-full"][0][1]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\fiTC{"+f"{controller_busy_upload_timestamps["flash_image direct-out"][0][0]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\fiTD{"+f"{controller_busy_upload_timestamps["flash_image direct-out"][0][1]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\fiTE{"+f"{controller_busy_upload_timestamps["flash_image straight-through"][0][0]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\fiTF{"+f"{controller_busy_upload_timestamps["flash_image straight-through"][0][1]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\fiTG{"+f"{controller_busy_upload_timestamps["flash_image left-shift1"][0][0]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\fiTH{"+f"{controller_busy_upload_timestamps["flash_image left-shift1"][0][1]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\fiTI{"+f"{controller_busy_upload_timestamps["flash_image crossover"][0][0]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\fiTJ{"+f"{controller_busy_upload_timestamps["flash_image crossover"][0][1]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\fiTK{"+f"{controller_busy_upload_timestamps["flash_image right-shift"][0][0]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\fiTL{"+f"{controller_busy_upload_timestamps["flash_image right-shift"][0][1]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\fiTM{"+f"{controller_busy_upload_timestamps["flash_image left-shift2"][0][0]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\fiTN{"+f"{controller_busy_upload_timestamps["flash_image left-shift2"][0][1]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\fiTO{"+f"{controller_busy_upload_timestamps["flash_image graycode"][0][0]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\fiTP{"+f"{controller_busy_upload_timestamps["flash_image graycode"][0][1]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\fiTQ{"+f"{controller_busy_upload_timestamps["flash_image static"][0][0]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\fiTR{"+f"{controller_busy_upload_timestamps["flash_image static"][0][1]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\fiTS{"+f"{controller_busy_upload_timestamps["flash_image combine-slot2"][0][0]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\fiTT{"+f"{controller_busy_upload_timestamps["flash_image combine-slot2"][0][1]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\fiTU{"+f"{controller_busy_upload_timestamps["flash_image interleave-slot1"][0][0]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\fiTV{"+f"{controller_busy_upload_timestamps["flash_image interleave-slot1"][0][1]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\fiTW{"+f"{controller_busy_upload_timestamps["flash_image function-slot2"][0][0]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\fiTX{"+f"{controller_busy_upload_timestamps["flash_image function-slot2"][0][1]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\fiTY{"+f"{controller_busy_upload_timestamps["flash_image all-zeros"][0][0]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\fiTZ{"+f"{controller_busy_upload_timestamps["flash_image all-zeros"][0][1]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\pecTA{"+f"{periph_busy_upload_timestamps["ex_cpu static"][0][0]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\pecTB{"+f"{periph_busy_upload_timestamps["ex_cpu static"][0][1]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\pecTC{"+f"{periph_busy_upload_timestamps["ex_cpu direct-out"][0][0]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\pecTD{"+f"{periph_busy_upload_timestamps["ex_cpu direct-out"][0][1]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\pecTE{"+f"{periph_busy_upload_timestamps["ex_cpu left-shift"][0][0]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\pecTF{"+f"{periph_busy_upload_timestamps["ex_cpu left-shift"][0][1]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\pecTG{"+f"{periph_busy_upload_timestamps["ex_cpu straight-through1"][0][0]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\pecTH{"+f"{periph_busy_upload_timestamps["ex_cpu straight-through1"][0][1]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\pecTI{"+f"{periph_busy_upload_timestamps["ex_cpu right-shift"][0][0]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\pecTJ{"+f"{periph_busy_upload_timestamps["ex_cpu right-shift"][0][1]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\pecTK{"+f"{periph_busy_upload_timestamps["ex_cpu crossover"][0][0]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\pecTL{"+f"{periph_busy_upload_timestamps["ex_cpu crossover"][0][1]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\pecTM{"+f"{periph_busy_upload_timestamps["ex_cpu graycode"][0][0]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\pecTN{"+f"{periph_busy_upload_timestamps["ex_cpu graycode"][0][1]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\pecTO{"+f"{periph_busy_upload_timestamps["ex_cpu straight-through2"][0][0]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\pecTP{"+f"{periph_busy_upload_timestamps["ex_cpu straight-through2"][0][1]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\pejTA{"+f"{periph_busy_upload_timestamps["ex_jtag static"][0][0]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\pejTB{"+f"{periph_busy_upload_timestamps["ex_jtag static"][0][1]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\pejTC{"+f"{periph_busy_upload_timestamps["ex_jtag direct-out"][0][0]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\pejTD{"+f"{periph_busy_upload_timestamps["ex_jtag direct-out"][0][1]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\pejTE{"+f"{periph_busy_upload_timestamps["ex_jtag straight-through1"][0][0]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\pejTF{"+f"{periph_busy_upload_timestamps["ex_jtag straight-through1"][0][1]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\pejTG{"+f"{periph_busy_upload_timestamps["ex_jtag crossover"][0][0]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\pejTH{"+f"{periph_busy_upload_timestamps["ex_jtag crossover"][0][1]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\pejTI{"+f"{periph_busy_upload_timestamps["ex_jtag graycode"][0][0]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\pejTJ{"+f"{periph_busy_upload_timestamps["ex_jtag graycode"][0][1]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\pejTK{"+f"{periph_busy_upload_timestamps["ex_jtag straight-through2"][0][0]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\pejTL{"+f"{periph_busy_upload_timestamps["ex_jtag straight-through2"][0][1]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\psjTA{"+f"{periph_busy_upload_timestamps["2slots_jtag static"][0][0]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\psjTB{"+f"{periph_busy_upload_timestamps["2slots_jtag static"][0][1]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\psjTC{"+f"{periph_busy_upload_timestamps["2slots_jtag interleave-slot1"][0][0]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\psjTD{"+f"{periph_busy_upload_timestamps["2slots_jtag interleave-slot1"][0][1]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\psjTE{"+f"{periph_busy_upload_timestamps["2slots_jtag combine-slot2"][0][0]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\psjTF{"+f"{periph_busy_upload_timestamps["2slots_jtag combine-slot2"][0][1]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\psjTG{"+f"{periph_busy_upload_timestamps["2slots_jtag combine-slot1"][0][0]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\psjTH{"+f"{periph_busy_upload_timestamps["2slots_jtag combine-slot1"][0][1]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\psjTI{"+f"{periph_busy_upload_timestamps["2slots_jtag function-slot2"][0][0]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\psjTJ{"+f"{periph_busy_upload_timestamps["2slots_jtag function-slot2"][0][1]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\tsTA{"+f"{controller_busy_upload_timestamps["standalone static"][0][0]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\tsTB{"+f"{controller_busy_upload_timestamps["standalone static"][0][1]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\tsTC{"+f"{controller_busy_upload_timestamps["standalone interleave-slot1"][0][0]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\tsTD{"+f"{controller_busy_upload_timestamps["standalone interleave-slot1"][0][1]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\tsTE{"+f"{controller_busy_upload_timestamps["standalone combine-slot2"][0][0]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\tsTF{"+f"{controller_busy_upload_timestamps["standalone combine-slot2"][0][1]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\tsTG{"+f"{controller_busy_upload_timestamps["standalone function-slot1"][0][0]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\tsTH{"+f"{controller_busy_upload_timestamps["standalone function-slot1"][0][1]*1e-9:.2f}"+r"}"+f"\n")

        return controller_busy_upload_timestamps

    data_figure6_7 = create_figure6_7()

    def create_table6_8():
        orig_bitstreams = {}
        for bitstream in data["bitstream_info"]:
            bitstream_name = Path(bitstream["name"]).name.split("-")[0]
            if bitstream_name in ["all_zeros", "all_ones", "counter", "passthrough", "sram", "peripheral", "peripheral_sram", "custom_instruction", "custom_instruction_and_peripheral", "trigger_irq", "trigger_slot0", "trigger_slot1", "serv", "fazyrv"]:
                orig_bitstreams[bitstream_name] = [bitstream["size"], bitstream["size"]/bitstream["full_size"], calculate_upload_time(bitstream["size"], data_table6_5["throughput"]["controller"]), bitstream["full_size"]]

        with Path("results/table6.8.tex").open("w", encoding="utf-8", newline="\n") as file:
            file.write(r"% Generated by scripts/recreate_result_values.py --tables; do not edit."+f"\n"+
                        r"\def\dedupSizeAllZeros{"+f"{orig_bitstreams["all_zeros"][0]}"+r"}"+f"\n"+
                        r"\def\dedupSizeAllOnes{"+f"{orig_bitstreams["all_ones"][0]}"+r"}"+f"\n"+
                        r"\def\dedupSizeCounter{"+f"{orig_bitstreams["counter"][0]}"+r"}"+f"\n"+
                        r"\def\dedupSizePassthrough{"+f"{orig_bitstreams["passthrough"][0]}"+r"}"+f"\n"+
                        r"\def\dedupSizeSRAM{"+f"{orig_bitstreams["sram"][0]}"+r"}"+f"\n"+
                        r"\def\dedupSizePeripheral{"+f"{orig_bitstreams["peripheral"][0]}"+r"}"+f"\n"+
                        r"\def\dedupSizePeripheralSRAM{"+f"{orig_bitstreams["peripheral_sram"][0]}"+r"}"+f"\n"+
                        r"\def\dedupSizeXIF{"+f"{orig_bitstreams["custom_instruction"][0]}"+r"}"+f"\n"+
                        r"\def\dedupSizeXIFPeriph{"+f"{orig_bitstreams["custom_instruction_and_peripheral"][0]}"+r"}"+f"\n"+
                        r"\def\dedupSizeTriggerIRQ{"+f"{orig_bitstreams["trigger_irq"][0]}"+r"}"+f"\n"+
                        r"\def\dedupSizeTriggerSlotA{"+f"{orig_bitstreams["trigger_slot0"][0]}"+r"}"+f"\n"+
                        r"\def\dedupSizeTriggerSlotB{"+f"{orig_bitstreams["trigger_slot1"][0]}"+r"}"+f"\n"+
                        r"\def\dedupSizeSERV{"+f"{orig_bitstreams["serv"][0]}"+r"}"+f"\n"+
                        r"\def\dedupSizeFazyRV{"+f"{orig_bitstreams["fazyrv"][0]}"+r"}"+f"\n"+
                        r"\def\sizeRedAllZeros{"+f"{orig_bitstreams["all_zeros"][1]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\sizeRedAllOnes{"+f"{orig_bitstreams["all_ones"][1]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\sizeRedCounter{"+f"{orig_bitstreams["counter"][1]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\sizeRedPassthrough{"+f"{orig_bitstreams["passthrough"][1]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\sizeRedSRAM{"+f"{orig_bitstreams["sram"][1]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\sizeRedPeripheral{"+f"{orig_bitstreams["peripheral"][1]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\sizeRedPeripheralSRAM{"+f"{orig_bitstreams["peripheral_sram"][1]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\sizeRedXIF{"+f"{orig_bitstreams["custom_instruction"][1]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\sizeRedXIFPeriph{"+f"{orig_bitstreams["custom_instruction_and_peripheral"][1]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\sizeRedTriggerIRQ{"+f"{orig_bitstreams["trigger_irq"][1]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\sizeRedTriggerSlotA{"+f"{orig_bitstreams["trigger_slot0"][1]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\sizeRedTriggerSlotB{"+f"{orig_bitstreams["trigger_slot1"][1]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\sizeRedSERV{"+f"{orig_bitstreams["serv"][1]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\sizeRedFazyRV{"+f"{orig_bitstreams["fazyrv"][1]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\upTimeAllZeros{"+f"{orig_bitstreams["all_zeros"][2]*1e6:.0f}"+r"}"+f"\n"+
                        r"\def\upTimeAllOnes{"+f"{orig_bitstreams["all_ones"][2]*1e6:.0f}"+r"}"+f"\n"+
                        r"\def\upTimeCounter{"+f"{orig_bitstreams["counter"][2]*1e6:.0f}"+r"}"+f"\n"+
                        r"\def\upTimePassthrough{"+f"{orig_bitstreams["passthrough"][2]*1e6:.0f}"+r"}"+f"\n"+
                        r"\def\upTimeSRAM{"+f"{orig_bitstreams["sram"][2]*1e6:.0f}"+r"}"+f"\n"+
                        r"\def\upTimePeripheral{"+f"{orig_bitstreams["peripheral"][2]*1e6:.0f}"+r"}"+f"\n"+
                        r"\def\upTimePeripheralSRAM{"+f"{orig_bitstreams["peripheral_sram"][2]*1e6:.0f}"+r"}"+f"\n"+
                        r"\def\upTimeXIF{"+f"{orig_bitstreams["custom_instruction"][2]*1e6:.0f}"+r"}"+f"\n"+
                        r"\def\upTimeXIFPeriph{"+f"{orig_bitstreams["custom_instruction_and_peripheral"][2]*1e6:.0f}"+r"}"+f"\n"+
                        r"\def\upTimeTriggerIRQ{"+f"{orig_bitstreams["trigger_irq"][2]*1e6:.0f}"+r"}"+f"\n"+
                        r"\def\upTimeTriggerSlotA{"+f"{orig_bitstreams["trigger_slot0"][2]*1e6:.0f}"+r"}"+f"\n"+
                        r"\def\upTimeTriggerSlotB{"+f"{orig_bitstreams["trigger_slot1"][2]*1e6:.0f}"+r"}"+f"\n"+
                        r"\def\upTimeSERV{"+f"{orig_bitstreams["serv"][2]*1e6:.0f}"+r"}"+f"\n"
                        r"\def\upTimeFazyRV{"+f"{orig_bitstreams["fazyrv"][2]*1e6:.0f}"+r"}"+f"\n")
        return orig_bitstreams
    
    data_table6_8 = create_table6_8()

    def create_table6_9():
        standalone_labels = ["6.3 Static-Static.hex", "6.3 Slot1_2-Interleave.hex", "6.3 Slot1_2-Combine.hex", "6.3 Slot1_2-Function.hex"]
        flash_image_labels = ["4.5 Static-Full.bit", "4.5 Slot1-DirectOut.bit", "4.5 Slot3-StraightThrough.bit", "4.5 Slot2-LeftShift.bit", "4.5 Slot3-Crossover.bit", "4.5 Slot2-RightShift.bit", "4.5 Slot2-LeftShift.bit", "4.5 Slot1-Graycode.bit", "4.7 Static-Static.bit", "4.7 Slot1_2-Combine.bit", "4.7 Slot1_2-Interleave.bit", "4.7 Slot1_2-Function.bit", "all-zeros"]

        def get_label_controller(index, standalone, label):
            if standalone:
                return standalone_labels[index]

            return flash_image_labels[index]


        controller_busy_waveforms = [(waveform, standalone) for key, standalone in (("trigger_slots", True),("flash_image", False)) for waveform in data[key]]
        _, controller_busy_upload_time = get_upload_times(controller_busy_waveforms, "FMD_QNC_greyhound_ihp_partial_tb.FMD_QNC_greyhound_ihp.i_greyhound_ihp.fabric_spi_controller.busy_o", [], get_label_controller)

        dprr_bitstreams = {}
        for bitstream in data["bitstream_info"]:
            bitstream_name = Path(bitstream["name"]).name
            listing = ""

            if "standalone/" in bitstream["name"]:
                listing = "6.3 "
            elif "custom_instr/" in bitstream["name"]:
                listing = "4.5 "
            elif "custom_instr_2slot/" in bitstream["name"]:
                listing = "4.7 "

            if bitstream_name in ["Slot1_2-Combine.hex", "Slot1_2-Function.hex", "Slot1_2-Interleave.hex", "Static-Static.hex", "Static-Static.bit", "Slot1-DirectOut.bit", "Slot1-Graycode.bit", "Slot2-LeftShift.bit", "Slot2-RightShift.bit", "Slot3-Crossover.bit", "Slot3-StraightThrough.bit", "Slot1_2-Combine.bit", "Slot1_2-Function.bit", "Slot1_2-Interleave.bit"]:
                dprr_time = calculate_upload_time(bitstream["size"], data_table6_5["throughput"]["controller"], bitstream["column_headers"], bitstream["frames"], static_rel_pos=StaticRelPos.BELOW if ("Slot3" in bitstream_name or "Slot1_2" in bitstream_name) else StaticRelPos.NEITHER)

                if listing+bitstream_name in controller_busy_upload_time.keys():
                    dprr_time = controller_busy_upload_time[listing+bitstream_name]*1e-12
                
                dprr_bitstreams[listing+bitstream_name] = [bitstream["full_size"], bitstream["size"], bitstream["size"]/bitstream["full_size"], dprr_time]

            if bitstream_name in ["Static-Full.bit"]:
                dprr_bitstreams[listing+bitstream_name] = [bitstream["full_size"], "---", "---", calculate_upload_time(bitstream["full_size"], data_table6_5["throughput"]["controller"])]


        with Path("results/table6.9.tex").open("w", encoding="utf-8", newline="\n") as file:
            file.write(r"% Generated by scripts/recreate_result_values.py --tables; do not edit."+f"\n"+
                        r"\def\fullSizeStaticA{"            + f"{dprr_bitstreams["4.5 Static-Static.bit"][0]}"+r"}"+f"\n"+
                        r"\def\fullSizeDirectOut{"          + f"{dprr_bitstreams["4.5 Slot1-DirectOut.bit"][0]}"+r"}"+f"\n"+ 
                        r"\def\fullSizeGraycode{"           + f"{dprr_bitstreams["4.5 Slot1-Graycode.bit"][0]}"+r"}"+f"\n"+ 
                        r"\def\fullSizeLeftShift{"          + f"{dprr_bitstreams["4.5 Slot2-LeftShift.bit"][0]}"+r"}"+f"\n"+ 
                        r"\def\fullSizeRightShift{"         + f"{dprr_bitstreams["4.5 Slot2-RightShift.bit"][0]}"+r"}"+f"\n"+ 
                        r"\def\fullSizeCrossover{"          + f"{dprr_bitstreams["4.5 Slot3-Crossover.bit"][0]}"+r"}"+f"\n"+ 
                        r"\def\fullSizeStraightThrough{"    + f"{dprr_bitstreams["4.5 Slot3-StraightThrough.bit"][0]}"+r"}"+f"\n"+ 
                        r"\def\fullSizeStaticB{"            + f"{dprr_bitstreams["4.7 Static-Static.bit"][0]}"+r"}"+f"\n"+
                        r"\def\fullSizeCombineA{"           + f"{dprr_bitstreams["4.7 Slot1_2-Combine.bit"][0]}"+r"}"+f"\n"+ 
                        r"\def\fullSizeFunctionA{"          + f"{dprr_bitstreams["4.7 Slot1_2-Function.bit"][0]}"+r"}"+f"\n"+ 
                        r"\def\fullSizeInterleaveA{"        + f"{dprr_bitstreams["4.7 Slot1_2-Interleave.bit"][0]}"+r"}"+f"\n"+ 
                        r"\def\fullSizeStaticC{"            + f"{dprr_bitstreams["6.3 Static-Static.hex"][0]}"+r"}"+f"\n"+
                        r"\def\fullSizeCombineB{"           + f"{dprr_bitstreams["6.3 Slot1_2-Combine.hex"][0]}"+r"}"+f"\n"+ 
                        r"\def\fullSizeFunctionB{"          + f"{dprr_bitstreams["6.3 Slot1_2-Function.hex"][0]}"+r"}"+f"\n"+ 
                        r"\def\fullSizeInterleaveB{"        + f"{dprr_bitstreams["6.3 Slot1_2-Interleave.hex"][0]}"+r"}"+f"\n"+ 
                        r"\def\dedupSizeStaticA{"           + f"{dprr_bitstreams["4.5 Static-Static.bit"][1]}"+r"}"+f"\n"+ 
                        r"\def\dedupSizeDirectOut{"         + f"{dprr_bitstreams["4.5 Slot1-DirectOut.bit"][1]}"+r"}"+f"\n"+ 
                        r"\def\dedupSizeGraycode{"          + f"{dprr_bitstreams["4.5 Slot1-Graycode.bit"][1]}"+r"}"+f"\n"+ 
                        r"\def\dedupSizeLeftShift{"         + f"{dprr_bitstreams["4.5 Slot2-LeftShift.bit"][1]}"+r"}"+f"\n"+ 
                        r"\def\dedupSizeRightShift{"        + f"{dprr_bitstreams["4.5 Slot2-RightShift.bit"][1]}"+r"}"+f"\n"+ 
                        r"\def\dedupSizeCrossover{"         + f"{dprr_bitstreams["4.5 Slot3-Crossover.bit"][1]}"+r"}"+f"\n"+ 
                        r"\def\dedupSizeStraightThrough{"   + f"{dprr_bitstreams["4.5 Slot3-StraightThrough.bit"][1]}"+r"}"+f"\n"+ 
                        r"\def\dedupSizeStaticB{"           + f"{dprr_bitstreams["4.7 Static-Static.bit"][1]}"+r"}"+f"\n"+ 
                        r"\def\dedupSizeCombineA{"          + f"{dprr_bitstreams["4.7 Slot1_2-Combine.bit"][1]}"+r"}"+f"\n"+ 
                        r"\def\dedupSizeFunctionA{"         + f"{dprr_bitstreams["4.7 Slot1_2-Function.bit"][1]}"+r"}"+f"\n"+ 
                        r"\def\dedupSizeInterleaveA{"       + f"{dprr_bitstreams["4.7 Slot1_2-Interleave.bit"][1]}"+r"}"+f"\n"+ 
                        r"\def\dedupSizeStaticC{"           + f"{dprr_bitstreams["6.3 Static-Static.hex"][1]}"+r"}"+f"\n"+ 
                        r"\def\dedupSizeCombineB{"          + f"{dprr_bitstreams["6.3 Slot1_2-Combine.hex"][1]}"+r"}"+f"\n"+
                        r"\def\dedupSizeFunctionB{"         + f"{dprr_bitstreams["6.3 Slot1_2-Function.hex"][1]}"+r"}"+f"\n"+ 
                        r"\def\dedupSizeInterleaveB{"       + f"{dprr_bitstreams["6.3 Slot1_2-Interleave.hex"][1]}"+r"}"+f"\n"+
                        r"\def\sizeRedStaticA{"             + f"{dprr_bitstreams["4.5 Static-Static.bit"][2]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\sizeRedDirectOut{"           + f"{dprr_bitstreams["4.5 Slot1-DirectOut.bit"][2]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\sizeRedGraycode{"            + f"{dprr_bitstreams["4.5 Slot1-Graycode.bit"][2]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\sizeRedLeftShift{"           + f"{dprr_bitstreams["4.5 Slot2-LeftShift.bit"][2]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\sizeRedRightShift{"          + f"{dprr_bitstreams["4.5 Slot2-RightShift.bit"][2]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\sizeRedCrossover{"           + f"{dprr_bitstreams["4.5 Slot3-Crossover.bit"][2]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\sizeRedStraightThrough{"     + f"{dprr_bitstreams["4.5 Slot3-StraightThrough.bit"][2]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\sizeRedStaticB{"             + f"{dprr_bitstreams["4.7 Static-Static.bit"][2]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\sizeRedCombineA{"            + f"{dprr_bitstreams["4.7 Slot1_2-Combine.bit"][2]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\sizeRedFunctionA{"           + f"{dprr_bitstreams["4.7 Slot1_2-Function.bit"][2]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\sizeRedInterleaveA{"         + f"{dprr_bitstreams["4.7 Slot1_2-Interleave.bit"][2]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\sizeRedStaticC{"             + f"{dprr_bitstreams["6.3 Static-Static.hex"][2]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\sizeRedCombineB{"            + f"{dprr_bitstreams["6.3 Slot1_2-Combine.hex"][2]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\sizeRedFunctionB{"           + f"{dprr_bitstreams["6.3 Slot1_2-Function.hex"][2]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\sizeRedInterleaveB{"         + f"{dprr_bitstreams["6.3 Slot1_2-Interleave.hex"][2]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\upTimeStaticA{"              + f"{dprr_bitstreams["4.5 Static-Static.bit"][3]*1e6:.0f}"+r"}"+f"\n"+
                        r"\def\upTimeDirectOut{"            + f"{dprr_bitstreams["4.5 Slot1-DirectOut.bit"][3]*1e6:.0f}"+r"}"+f"\n"+
                        r"\def\upTimeGraycode{"             + f"{dprr_bitstreams["4.5 Slot1-Graycode.bit"][3]*1e6:.0f}"+r"}"+f"\n"+
                        r"\def\upTimeLeftShift{"            + f"{dprr_bitstreams["4.5 Slot2-LeftShift.bit"][3]*1e6:.0f}"+r"}"+f"\n"+
                        r"\def\upTimeRightShift{"           + f"{dprr_bitstreams["4.5 Slot2-RightShift.bit"][3]*1e6:.0f}"+r"}"+f"\n"+
                        r"\def\upTimeCrossover{"            + f"{dprr_bitstreams["4.5 Slot3-Crossover.bit"][3]*1e6:.0f}"+r"}"+f"\n"+
                        r"\def\upTimeStraightThrough{"      + f"{dprr_bitstreams["4.5 Slot3-StraightThrough.bit"][3]*1e6:.0f}"+r"}"+f"\n"+
                        r"\def\upTimeStaticB{"              + f"{dprr_bitstreams["4.7 Static-Static.bit"][3]*1e6:.0f}"+r"}"+f"\n"+
                        r"\def\upTimeCombineA{"             + f"{dprr_bitstreams["4.7 Slot1_2-Combine.bit"][3]*1e6:.0f}"+r"}"+f"\n"+
                        r"\def\upTimeFunctionA{"            + f"{dprr_bitstreams["4.7 Slot1_2-Function.bit"][3]*1e6:.0f}"+r"}"+f"\n"+
                        r"\def\upTimeInterleaveA{"          + f"{dprr_bitstreams["4.7 Slot1_2-Interleave.bit"][3]*1e6:.0f}"+r"}"+f"\n"+
                        r"\def\upTimeStaticC{"              + f"{dprr_bitstreams["6.3 Static-Static.hex"][3]*1e6:.0f}"+r"}"+f"\n"+
                        r"\def\upTimeCombineB{"             + f"{dprr_bitstreams["6.3 Slot1_2-Combine.hex"][3]*1e6:.0f}"+r"}"+f"\n"+
                        r"\def\upTimeFunctionB{"            + f"{dprr_bitstreams["6.3 Slot1_2-Function.hex"][3]*1e6:.0f}"+r"}"+f"\n"+
                        r"\def\upTimeInterleaveB{"          + f"{dprr_bitstreams["6.3 Slot1_2-Interleave.hex"][3]*1e6:.0f}"+r"}"+f"\n")

        return dprr_bitstreams

    data_table6_9 = create_table6_9()

    def create_table6_10():
        dprr_bitstreams_chunks = {"all_zeros": [convert_byte_to_chunk(data_table6_8["all_zeros"][3]), "---"]}
        
        for key,value in data_table6_9.items():
            if "6.3" not in key:
                dprr_bitstreams_chunks[key] = [convert_byte_to_chunk(data_table6_9[key][0]) if data_table6_9[key][0] != "---" else "---", convert_byte_to_chunk(data_table6_9[key][1]) if data_table6_9[key][1] != "---" else "---"]

        with Path("results/table6.10.tex").open("w", encoding="utf-8", newline="\n") as file:
            file.write(r"% Generated by scripts/recreate_result_values.py --tables; do not edit."+f"\n"+
                        r"\def\fullSizeStaticFullA{"+       f"{dprr_bitstreams_chunks["4.5 Static-Full.bit"][0]}"+r"}"+f"\n"+
                        r"\def\fullSizeStaticA{"+           f"{dprr_bitstreams_chunks["4.5 Static-Static.bit"][0]}"+r"}"+f"\n"+
                        r"\def\fullSizeDirectOut{"+         f"{dprr_bitstreams_chunks["4.5 Slot1-DirectOut.bit"][0]}"+r"}"+f"\n"+
                        r"\def\fullSizeGraycode{"+          f"{dprr_bitstreams_chunks["4.5 Slot1-Graycode.bit"][0]}"+r"}"+f"\n"+
                        r"\def\fullSizeLeftShift{"+         f"{dprr_bitstreams_chunks["4.5 Slot2-LeftShift.bit"][0]}"+r"}"+f"\n"+
                        r"\def\fullSizeRightShift{"+        f"{dprr_bitstreams_chunks["4.5 Slot2-RightShift.bit"][0]}"+r"}"+f"\n"+
                        r"\def\fullSizeCrossover{"+         f"{dprr_bitstreams_chunks["4.5 Slot3-Crossover.bit"][0]}"+r"}"+f"\n"+
                        r"\def\fullSizeStraightThrough{"+   f"{dprr_bitstreams_chunks["4.5 Slot3-StraightThrough.bit"][0]}"+r"}"+f"\n"+
                        r"\def\fullSizeStaticFullB{"+       f"{dprr_bitstreams_chunks["4.7 Static-Full.bit"][0]}"+r"}"+f"\n"+
                        r"\def\fullSizeStaticB{"+           f"{dprr_bitstreams_chunks["4.7 Static-Static.bit"][0]}"+r"}"+f"\n"+
                        r"\def\fullSizeCombine{"+           f"{dprr_bitstreams_chunks["4.7 Slot1_2-Combine.bit"][0]}"+r"}"+f"\n"+
                        r"\def\fullSizeFunction{"+          f"{dprr_bitstreams_chunks["4.7 Slot1_2-Function.bit"][0]}"+r"}"+f"\n"+
                        r"\def\fullSizeInterleave{"+        f"{dprr_bitstreams_chunks["4.7 Slot1_2-Interleave.bit"][0]}"+r"}"+f"\n"+
                        r"\def\fullSizeAllZeros{"+          f"{dprr_bitstreams_chunks["all_zeros"][0]}"+r"}"+f"\n"+
                        r"\def\dedupSizeStaticFullA{"+      f"{dprr_bitstreams_chunks["4.5 Static-Full.bit"][1]}"+r"}"+f"\n"+
                        r"\def\dedupSizeStaticA{"+          f"{dprr_bitstreams_chunks["4.5 Static-Static.bit"][1]}"+r"}"+f"\n"+
                        r"\def\dedupSizeDirectOut{"+        f"{dprr_bitstreams_chunks["4.5 Slot1-DirectOut.bit"][1]}"+r"}"+f"\n"+
                        r"\def\dedupSizeGraycode{"+         f"{dprr_bitstreams_chunks["4.5 Slot1-Graycode.bit"][1]}"+r"}"+f"\n"+
                        r"\def\dedupSizeLeftShift{"+        f"{dprr_bitstreams_chunks["4.5 Slot2-LeftShift.bit"][1]}"+r"}"+f"\n"+
                        r"\def\dedupSizeRightShift{"+       f"{dprr_bitstreams_chunks["4.5 Slot2-RightShift.bit"][1]}"+r"}"+f"\n"+
                        r"\def\dedupSizeCrossover{"+        f"{dprr_bitstreams_chunks["4.5 Slot3-Crossover.bit"][1]}"+r"}"+f"\n"+
                        r"\def\dedupSizeStraightThrough{"+  f"{dprr_bitstreams_chunks["4.5 Slot3-StraightThrough.bit"][1]}"+r"}"+f"\n"+
                        r"\def\dedupSizeStaticFullB{"+      f"{dprr_bitstreams_chunks["4.7 Static-Full.bit"][1]}"+r"}"+f"\n"+
                        r"\def\dedupSizeStaticB{"+          f"{dprr_bitstreams_chunks["4.7 Static-Static.bit"][1]}"+r"}"+f"\n"+
                        r"\def\dedupSizeCombine{"+          f"{dprr_bitstreams_chunks["4.7 Slot1_2-Combine.bit"][1]}"+r"}"+f"\n"+
                        r"\def\dedupSizeFunction{"+         f"{dprr_bitstreams_chunks["4.7 Slot1_2-Function.bit"][1]}"+r"}"+f"\n"+
                        r"\def\dedupSizeInterleave{"+       f"{dprr_bitstreams_chunks["4.7 Slot1_2-Interleave.bit"][1]}"+r"}"+f"\n"+
                        r"\def\dedupSizeAllZeros{"+         f"{dprr_bitstreams_chunks["all_zeros"][1]}"+r"}"+f"\n")
        
        return dprr_bitstreams_chunks

    data_table6_10 = create_table6_10()

    def create_table6_11():
        dprr_bitstreams = {}
        for bitstream in data["bitstream_info"]:
            bitstream_name = Path(bitstream["name"]).name
            listing = ""

            if "standalone/" in bitstream["name"]:
                listing = "6.3 "
            elif "custom_instr/" in bitstream["name"]:
                listing = "4.5 "
            elif "custom_instr_2slot/" in bitstream["name"]:
                listing = "4.7 "

            if bitstream_name in ["Slot1_2-Combine.hex", "Slot1_2-Function.hex", "Slot1_2-Interleave.hex", "Static-Static.hex", "Static-Static.bit", "Slot1-DirectOut.bit", "Slot1-Graycode.bit", "Slot2-LeftShift.bit", "Slot2-RightShift.bit", "Slot3-Crossover.bit", "Slot3-StraightThrough.bit", "Slot1_2-Combine.bit", "Slot1_2-Function.bit", "Slot1_2-Interleave.bit"]:
                upload_time_overhead = calculate_overhead_share(bitstream["column_headers"], bitstream["frames"], static_rel_pos=StaticRelPos.BELOW if ("Slot3" in bitstream_name or "Slot1_2" in bitstream_name) else StaticRelPos.NEITHER)*1e-9
                upload_time_share = upload_time_overhead/data_table6_9[listing+bitstream_name][3]
                dprr_bitstreams[listing+bitstream_name] = [bitstream["frames"], bitstream["column_headers"], "---" if bitstream["column_headers"] == 0 else (bitstream["column_headers"]*4)/bitstream["size"], upload_time_overhead, upload_time_share]

        with Path("results/table6.11.tex").open("w", encoding="utf-8", newline="\n") as file:
            file.write(r"% Generated by scripts/recreate_result_values.py --tables; do not edit."+f"\n"+
                        r"\def\framesDirectOut{"+           f"{dprr_bitstreams["4.5 Slot1-DirectOut.bit"][0]}"+r"}"+f"\n"+
                        r"\def\framesGraycode{"+            f"{dprr_bitstreams["4.5 Slot1-Graycode.bit"][0]}"+r"}"+f"\n"+
                        r"\def\framesLeftShift{"+           f"{dprr_bitstreams["4.5 Slot2-LeftShift.bit"][0]}"+r"}"+f"\n"+
                        r"\def\framesRightShift{"+          f"{dprr_bitstreams["4.5 Slot2-RightShift.bit"][0]}"+r"}"+f"\n"+
                        r"\def\framesCrossover{"+           f"{dprr_bitstreams["4.5 Slot3-Crossover.bit"][0]}"+r"}"+f"\n"+
                        r"\def\framesStraightThrough{"+     f"{dprr_bitstreams["4.5 Slot3-StraightThrough.bit"][0]}"+r"}"+f"\n"+
                        r"\def\framesCombineA{"+            f"{dprr_bitstreams["4.7 Slot1_2-Combine.bit"][0]}"+r"}"+f"\n"+
                        r"\def\framesFunctionA{"+           f"{dprr_bitstreams["4.7 Slot1_2-Function.bit"][0]}"+r"}"+f"\n"+
                        r"\def\framesInterleaveA{"+         f"{dprr_bitstreams["4.7 Slot1_2-Interleave.bit"][0]}"+r"}"+f"\n"+
                        r"\def\framesCombineB{"+            f"{dprr_bitstreams["6.3 Slot1_2-Combine.hex"][0]}"+r"}"+f"\n"+
                        r"\def\framesFunctionB{"+           f"{dprr_bitstreams["6.3 Slot1_2-Function.hex"][0]}"+r"}"+f"\n"+
                        r"\def\framesInterleaveB{"+         f"{dprr_bitstreams["6.3 Slot1_2-Interleave.hex"][0]}"+r"}"+f"\n"+
                        r"\def\colHeadDirectOut{"+          f"{dprr_bitstreams["4.5 Slot1-DirectOut.bit"][1]}"+r"}"+f"\n"+
                        r"\def\colHeadGraycode{"+           f"{dprr_bitstreams["4.5 Slot1-Graycode.bit"][1]}"+r"}"+f"\n"+
                        r"\def\colHeadLeftShift{"+          f"{dprr_bitstreams["4.5 Slot2-LeftShift.bit"][1]}"+r"}"+f"\n"+
                        r"\def\colHeadRightShift{"+         f"{dprr_bitstreams["4.5 Slot2-RightShift.bit"][1]}"+r"}"+f"\n"+
                        r"\def\colHeadCrossover{"+          f"{dprr_bitstreams["4.5 Slot3-Crossover.bit"][1]}"+r"}"+f"\n"+
                        r"\def\colHeadStraightThrough{"+    f"{dprr_bitstreams["4.5 Slot3-StraightThrough.bit"][1]}"+r"}"+f"\n"+
                        r"\def\colHeadCombineA{"+           f"{dprr_bitstreams["4.7 Slot1_2-Combine.bit"][1]}"+r"}"+f"\n"+
                        r"\def\colHeadFunctionA{"+          f"{dprr_bitstreams["4.7 Slot1_2-Function.bit"][1]}"+r"}"+f"\n"+
                        r"\def\colHeadInterleaveA{"+        f"{dprr_bitstreams["4.7 Slot1_2-Interleave.bit"][1]}"+r"}"+f"\n"+
                        r"\def\colHeadCombineB{"+           f"{dprr_bitstreams["6.3 Slot1_2-Combine.hex"][1]}"+r"}"+f"\n"+
                        r"\def\colHeadFunctionB{"+          f"{dprr_bitstreams["6.3 Slot1_2-Function.hex"][1]}"+r"}"+f"\n"+
                        r"\def\colHeadInterleaveB{"+        f"{dprr_bitstreams["6.3 Slot1_2-Interleave.hex"][1]}"+r"}"+f"\n"+
                        r"\def\sizeRatioDirectOut{"+        f"{dprr_bitstreams["4.5 Slot1-DirectOut.bit"][2]}"+r"}"+f"\n"+
                        r"\def\sizeRatioGraycode{"+         f"{dprr_bitstreams["4.5 Slot1-Graycode.bit"][2]}"+r"}"+f"\n"+
                        r"\def\sizeRatioLeftShift{"+        f"{dprr_bitstreams["4.5 Slot2-LeftShift.bit"][2]}"+r"}"+f"\n"+
                        r"\def\sizeRatioRightShift{"+       f"{dprr_bitstreams["4.5 Slot2-RightShift.bit"][2]}"+r"}"+f"\n"+
                        r"\def\sizeRatioCrossover{"+        f"{dprr_bitstreams["4.5 Slot3-Crossover.bit"][2]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\sizeRatioStraightThrough{"+  f"{dprr_bitstreams["4.5 Slot3-StraightThrough.bit"][2]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\sizeRatioCombineA{"+         f"{dprr_bitstreams["4.7 Slot1_2-Combine.bit"][2]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\sizeRatioFunctionA{"+        f"{dprr_bitstreams["4.7 Slot1_2-Function.bit"][2]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\sizeRatioInterleaveA{"+      f"{dprr_bitstreams["4.7 Slot1_2-Interleave.bit"][2]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\sizeRatioCombineB{"+         f"{dprr_bitstreams["6.3 Slot1_2-Combine.hex"][2]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\sizeRatioFunctionB{"+        f"{dprr_bitstreams["6.3 Slot1_2-Function.hex"][2]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\sizeRatioInterleaveB{"+      f"{dprr_bitstreams["6.3 Slot1_2-Interleave.hex"][2]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\upOverTookDirectOut{"+       f"{dprr_bitstreams["4.5 Slot1-DirectOut.bit"][3]*1e6:.2f}"+r"}"+f"\n"+
                        r"\def\upOverTookGraycode{"+        f"{dprr_bitstreams["4.5 Slot1-Graycode.bit"][3]*1e6:.2f}"+r"}"+f"\n"+
                        r"\def\upOverTookLeftShift{"+       f"{dprr_bitstreams["4.5 Slot2-LeftShift.bit"][3]*1e6:.2f}"+r"}"+f"\n"+
                        r"\def\upOverTookRightShift{"+      f"{dprr_bitstreams["4.5 Slot2-RightShift.bit"][3]*1e6:.2f}"+r"}"+f"\n"+
                        r"\def\upOverTookCrossover{"+       f"{dprr_bitstreams["4.5 Slot3-Crossover.bit"][3]*1e6:.2f}"+r"}"+f"\n"+
                        r"\def\upOverTookStraightThrough{"+ f"{dprr_bitstreams["4.5 Slot3-StraightThrough.bit"][3]*1e6:.2f}"+r"}"+f"\n"+
                        r"\def\upOverTookCombineA{"+        f"{dprr_bitstreams["4.7 Slot1_2-Combine.bit"][3]*1e6:.2f}"+r"}"+f"\n"+
                        r"\def\upOverTookFunctionA{"+       f"{dprr_bitstreams["4.7 Slot1_2-Function.bit"][3]*1e6:.2f}"+r"}"+f"\n"+
                        r"\def\upOverTookInterleaveA{"+     f"{dprr_bitstreams["4.7 Slot1_2-Interleave.bit"][3]*1e6:.2f}"+r"}"+f"\n"+
                        r"\def\upOverTookCombineB{"+        f"{dprr_bitstreams["6.3 Slot1_2-Combine.hex"][3]*1e6:.2f}"+r"}"+f"\n"+
                        r"\def\upOverTookFunctionB{"+       f"{dprr_bitstreams["6.3 Slot1_2-Function.hex"][3]*1e6:.2f}"+r"}"+f"\n"+
                        r"\def\upOverTookInterleaveB{"+     f"{dprr_bitstreams["6.3 Slot1_2-Interleave.hex"][3]*1e6:.2f}"+r"}"+f"\n"+
                        r"\def\upOverRatioDirectOut{"+      f"{dprr_bitstreams["4.5 Slot1-DirectOut.bit"][4]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\upOverRatioGraycode{"+       f"{dprr_bitstreams["4.5 Slot1-Graycode.bit"][4]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\upOverRatioLeftShift{"+      f"{dprr_bitstreams["4.5 Slot2-LeftShift.bit"][4]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\upOverRatioRightShift{"+     f"{dprr_bitstreams["4.5 Slot2-RightShift.bit"][4]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\upOverRatioCrossover{"+      f"{dprr_bitstreams["4.5 Slot3-Crossover.bit"][4]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\upOverRatioStraightThrough{"+f"{dprr_bitstreams["4.5 Slot3-StraightThrough.bit"][4]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\upOverRatioCombineA{"+       f"{dprr_bitstreams["4.7 Slot1_2-Combine.bit"][4]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\upOverRatioFunctionA{"+      f"{dprr_bitstreams["4.7 Slot1_2-Function.bit"][4]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\upOverRatioInterleaveA{"+    f"{dprr_bitstreams["4.7 Slot1_2-Interleave.bit"][4]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\upOverRatioCombineB{"+       f"{dprr_bitstreams["6.3 Slot1_2-Combine.hex"][4]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\upOverRatioFunctionB{"+      f"{dprr_bitstreams["6.3 Slot1_2-Function.hex"][4]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\upOverRatioInterleaveB{"+    f"{dprr_bitstreams["6.3 Slot1_2-Interleave.hex"][4]*1e2:.2f}"+r"}"+f"\n")
        return dprr_bitstreams

    data_table6_11 = create_table6_11()

    def create_table6_13():
        wave_names = {"busy": "FMD_QNC_greyhound_ihp_partial_tb.FMD_QNC_greyhound_ihp.i_greyhound_ihp.fabric_spi_controller.busy_o",
                      "instr_addr": "FMD_QNC_greyhound_ihp_partial_tb.FMD_QNC_greyhound_ihp.i_greyhound_ihp.i_greyhound_soc.instr_addr_o [31:0]"}
        flash_image_labels = ["4.5 Static-Full.bit", "4.5 Slot1-DirectOut.bit", "4.5 Slot3-StraightThrough.bit", "4.5 Slot2-LeftShift.bit", "4.5 Slot3-Crossover.bit", "4.5 Slot2-RightShift.bit", "4.5 Slot2-LeftShift.bit", "4.5 Slot1-Graycode.bit", "4.7 Static-Static.bit", "4.7 Slot1_2-Combine.bit", "4.7 Slot1_2-Interleave.bit", "4.7 Slot1_2-Function.bit", "all-zeros"]
        busy_wave = None
        instr_wave = None

        for waveform in data["flash_image"]:
            if waveform["name"] == wave_names["busy"]:
                busy_wave = waveform["values"]
            elif waveform["name"] == wave_names["instr_addr"]:
                instr_wave = waveform["values"]

        exception_start = 0
        trigger_reconf = 0
        exception_mret = 0
        label = "IGNORE"
        select = {}

        def get_busy_timestamp(exception_timestamp):
            previous_value = -1
            upload_index = 0
            for timestamp, value_bit in busy_wave:
                current_value = int(value_bit)

                if current_value == 1 and previous_value == 0:
                    if timestamp > exception_timestamp:
                        return (timestamp, flash_image_labels[upload_index])

                    upload_index += 1

                previous_value = current_value
            
            return (-1, "IGNORE")

        for timestamp, value_bit in instr_wave:        
            value = int(value_bit, 2)
            if value == 0: # Software exception
                exception_start = timestamp
                (trigger_reconf, label) = get_busy_timestamp(timestamp)
                exception_mret = 0

            if value == 0x120b0:
                exception_mret = timestamp

            if exception_mret > trigger_reconf and exception_start > 0 and trigger_reconf > 0 and label != "IGNORE" and "Static" not in label:
                if label in select.keys():
                    select[label].append({"substitude time": timestamp-exception_start, "reconfiguration overhead":trigger_reconf-exception_start})
                else:
                    select[label] = [{"substitude time": timestamp-exception_start, "reconfiguration overhead":trigger_reconf-exception_start}]

                # hit next orig instr
                exception_start = 0
                trigger_reconf = 0
                exception_mret = 0
                label = "IGNORE"

        software_times = {}
        for label, times in select.items():
            subst_time = 0
            reconf_over_time = 0
            
            for time in times:
                subst_time += time["substitude time"]
                reconf_over_time += time["reconfiguration overhead"]

            software_times[label] = {"substitude time": subst_time/len(times), "reconfiguration overhead": reconf_over_time/len(times)}

        software_substitution_metric = {}
        for label, entry in software_times.items():
            software_substitution_metric[label] = [entry["substitude time"], entry["substitude time"]/60e3, (entry["reconfiguration overhead"]*1e-12)/data_table6_9[label][3]]

        with Path("results/table6.13.tex").open("w", encoding="utf-8", newline="\n") as file:
            file.write(r"% Generated by scripts/recreate_result_values.py --tables; do not edit."+f"\n"+
                        r"\def\timeLeftShift{"+     f"{software_substitution_metric["4.5 Slot2-LeftShift.bit"][0]*1e-6:.2f}"+r"}"+f"\n"+
                        r"\def\timeRightShift{"+    f"{software_substitution_metric["4.5 Slot2-RightShift.bit"][0]*1e-6:.2f}"+r"}"+f"\n"+
                        r"\def\timeCombine{"+       f"{software_substitution_metric["4.7 Slot1_2-Combine.bit"][0]*1e-6:.2f}"+r"}"+f"\n"+
                        r"\def\timeFunction{"+      f"{software_substitution_metric["4.7 Slot1_2-Function.bit"][0]*1e-6:.2f}"+r"}"+f"\n"+
                        r"\def\timeInterleave{"+    f"{software_substitution_metric["4.7 Slot1_2-Interleave.bit"][0]*1e-6:.2f}"+r"}"+f"\n"+
                        r"\def\substLeftShift{"+    f"{software_substitution_metric["4.5 Slot2-LeftShift.bit"][1]:.0f}"+r"}"+f"\n"+
                        r"\def\substRightShift{"+   f"{software_substitution_metric["4.5 Slot2-RightShift.bit"][1]:.0f}"+r"}"+f"\n"+
                        r"\def\substCombine{"+      f"{software_substitution_metric["4.7 Slot1_2-Combine.bit"][1]:.0f}"+r"}"+f"\n"+
                        r"\def\substFunction{"+     f"{software_substitution_metric["4.7 Slot1_2-Function.bit"][1]:.0f}"+r"}"+f"\n"+
                        r"\def\substInterleave{"+   f"{software_substitution_metric["4.7 Slot1_2-Interleave.bit"][1]:.0f}"+r"}"+f"\n"+
                        r"\def\upRatioLeftShift{"+  f"{software_substitution_metric["4.5 Slot2-LeftShift.bit"][2]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\upRatioRightShift{"+ f"{software_substitution_metric["4.5 Slot2-RightShift.bit"][2]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\upRatioCombine{"+    f"{software_substitution_metric["4.7 Slot1_2-Combine.bit"][2]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\upRatioFunction{"+   f"{software_substitution_metric["4.7 Slot1_2-Function.bit"][2]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\upRatioInterleave{"+ f"{software_substitution_metric["4.7 Slot1_2-Interleave.bit"][2]*1e2:.2f}"+r"}"+f"\n")

        return software_substitution_metric

    data_table6_13 = create_table6_13()

    synthesis_final = {}
    for name, filename, synthesis_dir in [("final_metric_base", "metrics.json", "greyhound_v2_base/synthesis"), 
                                          ("final_metric_coprocessor", "metrics.json", "greyhound_v2_coprocessor/synthesis")]:
        synthesis_final[name] = []

        for directory in ("results", "reference"):
            path = (Path.cwd() / directory / synthesis_dir / filename).resolve()

            if not path.is_file():
                continue

            with path.open("r", encoding="utf-8") as file:
                json_data = json.load(file)

            synthesis_final[name] = json_data
            break


    def create_table6_14():
        def get_final_timing_frq(setup_slack):
            return 1/((20-setup_slack)*1e-3)

        synth_corners = {}
        for corner in ["slow", "typ", "fast"]:
            synth_corners[corner] = [get_final_timing_frq(synthesis_final["final_metric_base"]["timing"][corner+"_corner"]["setup_slack"]), get_final_timing_frq(synthesis_final["final_metric_coprocessor"]["timing"][corner+"_corner"]["setup_slack"])]

        with Path("results/table6.14.tex").open("w", encoding="utf-8", newline="\n") as file:
            file.write(r"% Generated by scripts/recreate_result_values.py --tables; do not edit."+f"\n"+
                        r"\def\jtagSlow{"   +f"{synth_corners["slow"][0]:.2f}"+r"}"+f"\n"+
                        r"\def\jtagTyp{"    +f"{synth_corners["typ"][0]:.2f}"+r"}"+f"\n"+
                        r"\def\jtagFast{"   +f"{synth_corners["fast"][0]:.2f}"+r"}"+f"\n"+
                        r"\def\modSlow{"    +f"{synth_corners["slow"][1]:.2f}"+r"}"+f"\n"+
                        r"\def\modTyp{"     +f"{synth_corners["typ"][1]:.2f}"+r"}"+f"\n"+
                        r"\def\modFast{"    +f"{synth_corners["fast"][1]:.2f}"+r"}"+f"\n")

    create_table6_14()

    synthesis = {}
    for name, filename, synthesis_dir in [("yosys_stat_base", "yosys_stat.json", "greyhound_v2_base/synthesis"), 
                                          ("yosys_stat_coprocessor", "yosys_stat.json", "greyhound_v2_coprocessor/synthesis")]:
        synthesis[name] = []

        for directory in ("results", "reference"):
            path = (Path.cwd() / directory / synthesis_dir / filename).resolve()

            if not path.is_file():
                continue

            with path.open("r", encoding="utf-8") as file:
                json_data = json.load(file)

            synthesis[name] = json_data
            break

    def create_table6_15():
        synth_cells = {}

        base_soc = synthesis["yosys_stat_base"]["soc"]
        coprocessor_soc = synthesis["yosys_stat_coprocessor"]["soc"]
        base_spi_controller = synthesis["yosys_stat_base"]["spi_controller"]
        coprocessor_spi_controller = synthesis["yosys_stat_coprocessor"]["spi_controller"]

        sym_pm = lambda x: r"$+$" if round(x,2) > 0 else (r"$-$" if round(x,2) < 0 else r"$\pm$")

        for cell in ["sg13g2_a21o", "sg13g2_a21oi", "sg13g2_a221oi", "sg13g2_a22oi", "sg13g2_and2", "sg13g2_and3", "sg13g2_and4", "sg13g2_dfrbpq", "sg13g2_inv", "sg13g2_lgcp", "sg13g2_mux2", "sg13g2_mux4", "sg13g2_nand2", "sg13g2_nand2b", "sg13g2_nand3", "sg13g2_nand3b", "sg13g2_nand4", "sg13g2_nor2", "sg13g2_nor2b", "sg13g2_nor3", "sg13g2_nor4", "sg13g2_o21ai", "sg13g2_or2", "sg13g2_or3", "sg13g2_or4", "sg13g2_xnor2", "sg13g2_xor2"]:
            cell_count = lambda x: x[cell+"_1"]["count"] if cell+"_1" in x.keys() else "---"

            def cell_change(base, coprocessor):
                base_count = cell_count(base)
                coprocessor_count = cell_count(coprocessor)

                if base_count != "---" and coprocessor_count != "---":
                    change = (coprocessor_count/base_count)-1
                    return [sym_pm(change*1e2), abs(change)]
                else:
                    return ["", "---"]

            synth_cells[cell] = [cell_count(base_soc), cell_count(coprocessor_soc), cell_change(base_soc, coprocessor_soc), cell_count(base_spi_controller), cell_count(coprocessor_spi_controller), cell_change(base_spi_controller, coprocessor_spi_controller)]

        with Path("results/table6.15.tex").open("w", encoding="utf-8", newline="\n") as file:
            file.write(r"% Generated by scripts/recreate_result_values.py --tables; do not edit."+f"\n"+
                        r"\def\baseCapaBAo{"+           f"{synth_cells["sg13g2_a21o"][0]}"+r"}"+f"\n"+
                        r"\def\baseCapaBAoi{"+          f"{synth_cells["sg13g2_a21oi"][0]}"+r"}"+f"\n"+
                        r"\def\baseCapaBBAoi{"+         f"{synth_cells["sg13g2_a221oi"][0]}"+r"}"+f"\n"+
                        r"\def\baseCapaBBoi{"+          f"{synth_cells["sg13g2_a22oi"][0]}"+r"}"+f"\n"+
                        r"\def\baseCapandB{"+           f"{synth_cells["sg13g2_and2"][0]}"+r"}"+f"\n"+
                        r"\def\baseCapandC{"+           f"{synth_cells["sg13g2_and3"][0]}"+r"}"+f"\n"+
                        r"\def\baseCapandD{"+           f"{synth_cells["sg13g2_and4"][0]}"+r"}"+f"\n"+
                        r"\def\baseCapdfrbpq{"+         f"{synth_cells["sg13g2_dfrbpq"][0]}"+r"}"+f"\n"+
                        r"\def\baseCapinv{"+            f"{synth_cells["sg13g2_inv"][0]}"+r"}"+f"\n"+
                        r"\def\baseCaplgcp{"+           f"{synth_cells["sg13g2_lgcp"][0]}"+r"}"+f"\n"+
                        r"\def\baseCapmuxB{"+           f"{synth_cells["sg13g2_mux2"][0]}"+r"}"+f"\n"+
                        r"\def\baseCapmuxD{"+           f"{synth_cells["sg13g2_mux4"][0]}"+r"}"+f"\n"+
                        r"\def\baseCapnandB{"+          f"{synth_cells["sg13g2_nand2"][0]}"+r"}"+f"\n"+
                        r"\def\baseCapnandBb{"+         f"{synth_cells["sg13g2_nand2b"][0]}"+r"}"+f"\n"+
                        r"\def\baseCapnandC{"+          f"{synth_cells["sg13g2_nand3"][0]}"+r"}"+f"\n"+
                        r"\def\baseCapnandCb{"+         f"{synth_cells["sg13g2_nand3b"][0]}"+r"}"+f"\n"+
                        r"\def\baseCapnandD{"+          f"{synth_cells["sg13g2_nand4"][0]}"+r"}"+f"\n"+
                        r"\def\baseCapnorB{"+           f"{synth_cells["sg13g2_nor2"][0]}"+r"}"+f"\n"+
                        r"\def\baseCapnorBb{"+          f"{synth_cells["sg13g2_nor2b"][0]}"+r"}"+f"\n"+
                        r"\def\baseCapnorC{"+           f"{synth_cells["sg13g2_nor3"][0]}"+r"}"+f"\n"+
                        r"\def\baseCapnorD{"+           f"{synth_cells["sg13g2_nor4"][0]}"+r"}"+f"\n"+
                        r"\def\baseCapoBAai{"+          f"{synth_cells["sg13g2_o21ai"][0]}"+r"}"+f"\n"+
                        r"\def\baseCaporB{"+            f"{synth_cells["sg13g2_or2"][0]}"+r"}"+f"\n"+
                        r"\def\baseCaporC{"+            f"{synth_cells["sg13g2_or3"][0]}"+r"}"+f"\n"+
                        r"\def\baseCaporD{"+            f"{synth_cells["sg13g2_or4"][0]}"+r"}"+f"\n"+
                        r"\def\baseCapxnorB{"+          f"{synth_cells["sg13g2_xnor2"][0]}"+r"}"+f"\n"+
                        r"\def\baseCapxorB{"+           f"{synth_cells["sg13g2_xor2"][0]}"+r"}"+f"\n"+
                        r"\def\baseModaBAo{"+           f"{synth_cells["sg13g2_a21o"][1]}"+r"}"+f"\n"+
                        r"\def\baseModaBAoi{"+          f"{synth_cells["sg13g2_a21oi"][1]}"+r"}"+f"\n"+
                        r"\def\baseModaBBAoi{"+         f"{synth_cells["sg13g2_a221oi"][1]}"+r"}"+f"\n"+
                        r"\def\baseModaBBoi{"+          f"{synth_cells["sg13g2_a22oi"][1]}"+r"}"+f"\n"+
                        r"\def\baseModandB{"+           f"{synth_cells["sg13g2_and2"][1]}"+r"}"+f"\n"+
                        r"\def\baseModandC{"+           f"{synth_cells["sg13g2_and3"][1]}"+r"}"+f"\n"+
                        r"\def\baseModandD{"+           f"{synth_cells["sg13g2_and4"][1]}"+r"}"+f"\n"+
                        r"\def\baseModdfrbpq{"+         f"{synth_cells["sg13g2_dfrbpq"][1]}"+r"}"+f"\n"+
                        r"\def\baseModinv{"+            f"{synth_cells["sg13g2_inv"][1]}"+r"}"+f"\n"+
                        r"\def\baseModlgcp{"+           f"{synth_cells["sg13g2_lgcp"][1]}"+r"}"+f"\n"+
                        r"\def\baseModmuxB{"+           f"{synth_cells["sg13g2_mux2"][1]}"+r"}"+f"\n"+
                        r"\def\baseModmuxD{"+           f"{synth_cells["sg13g2_mux4"][1]}"+r"}"+f"\n"+
                        r"\def\baseModnandB{"+          f"{synth_cells["sg13g2_nand2"][1]}"+r"}"+f"\n"+
                        r"\def\baseModnandBb{"+         f"{synth_cells["sg13g2_nand2b"][1]}"+r"}"+f"\n"+
                        r"\def\baseModnandC{"+          f"{synth_cells["sg13g2_nand3"][1]}"+r"}"+f"\n"+
                        r"\def\baseModnandCb{"+         f"{synth_cells["sg13g2_nand3b"][1]}"+r"}"+f"\n"+
                        r"\def\baseModnandD{"+          f"{synth_cells["sg13g2_nand4"][1]}"+r"}"+f"\n"+
                        r"\def\baseModnorB{"+           f"{synth_cells["sg13g2_nor2"][1]}"+r"}"+f"\n"+
                        r"\def\baseModnorBb{"+          f"{synth_cells["sg13g2_nor2b"][1]}"+r"}"+f"\n"+
                        r"\def\baseModnorC{"+           f"{synth_cells["sg13g2_nor3"][1]}"+r"}"+f"\n"+
                        r"\def\baseModnorD{"+           f"{synth_cells["sg13g2_nor4"][1]}"+r"}"+f"\n"+
                        r"\def\baseModoBAai{"+          f"{synth_cells["sg13g2_o21ai"][1]}"+r"}"+f"\n"+
                        r"\def\baseModorB{"+            f"{synth_cells["sg13g2_or2"][1]}"+r"}"+f"\n"+
                        r"\def\baseModorC{"+            f"{synth_cells["sg13g2_or3"][1]}"+r"}"+f"\n"+
                        r"\def\baseModorD{"+            f"{synth_cells["sg13g2_or4"][1]}"+r"}"+f"\n"+
                        r"\def\baseModxnorB{"+          f"{synth_cells["sg13g2_xnor2"][1]}"+r"}"+f"\n"+
                        r"\def\baseModxorB{"+           f"{synth_cells["sg13g2_xor2"][1]}"+r"}"+f"\n"+
                        r"\def\baseChangePMCapaBAo{"+   f"{synth_cells["sg13g2_a21o"][2][0]}"+r"}"+f"\n"+
                        r"\def\baseChangePMCapaBAoi{"+  f"{synth_cells["sg13g2_a21oi"][2][0]}"+r"}"+f"\n"+
                        r"\def\baseChangePMCapaBBAoi{"+ f"{synth_cells["sg13g2_a221oi"][2][0]}"+r"}"+f"\n"+
                        r"\def\baseChangePMCapaBBoi{"+  f"{synth_cells["sg13g2_a22oi"][2][0]}"+r"}"+f"\n"+
                        r"\def\baseChangePMCapandB{"+   f"{synth_cells["sg13g2_and2"][2][0]}"+r"}"+f"\n"+
                        r"\def\baseChangePMCapandC{"+   f"{synth_cells["sg13g2_and3"][2][0]}"+r"}"+f"\n"+
                        r"\def\baseChangePMCapandD{"+   f"{synth_cells["sg13g2_and4"][2][0]}"+r"}"+f"\n"+
                        r"\def\baseChangePMCapdfrbpq{"+ f"{synth_cells["sg13g2_dfrbpq"][2][0]}"+r"}"+f"\n"+
                        r"\def\baseChangePMCapinv{"+    f"{synth_cells["sg13g2_inv"][2][0]}"+r"}"+f"\n"+
                        r"\def\baseChangePMCaplgcp{"+   f"{synth_cells["sg13g2_lgcp"][2][0]}"+r"}"+f"\n"+
                        r"\def\baseChangePMCapmuxB{"+   f"{synth_cells["sg13g2_mux2"][2][0]}"+r"}"+f"\n"+
                        r"\def\baseChangePMCapmuxD{"+   f"{synth_cells["sg13g2_mux4"][2][0]}"+r"}"+f"\n"+
                        r"\def\baseChangePMCapnandB{"+  f"{synth_cells["sg13g2_nand2"][2][0]}"+r"}"+f"\n"+
                        r"\def\baseChangePMCapnandBb{"+ f"{synth_cells["sg13g2_nand2b"][2][0]}"+r"}"+f"\n"+
                        r"\def\baseChangePMCapnandC{"+  f"{synth_cells["sg13g2_nand3"][2][0]}"+r"}"+f"\n"+
                        r"\def\baseChangePMCapnandCb{"+ f"{synth_cells["sg13g2_nand3b"][2][0]}"+r"}"+f"\n"+
                        r"\def\baseChangePMCapnandD{"+  f"{synth_cells["sg13g2_nand4"][2][0]}"+r"}"+f"\n"+
                        r"\def\baseChangePMCapnorB{"+   f"{synth_cells["sg13g2_nor2"][2][0]}"+r"}"+f"\n"+
                        r"\def\baseChangePMCapnorBb{"+  f"{synth_cells["sg13g2_nor2b"][2][0]}"+r"}"+f"\n"+
                        r"\def\baseChangePMCapnorC{"+   f"{synth_cells["sg13g2_nor3"][2][0]}"+r"}"+f"\n"+
                        r"\def\baseChangePMCapnorD{"+   f"{synth_cells["sg13g2_nor4"][2][0]}"+r"}"+f"\n"+
                        r"\def\baseChangePMCapoBAai{"+  f"{synth_cells["sg13g2_o21ai"][2][0]}"+r"}"+f"\n"+
                        r"\def\baseChangePMCaporB{"+    f"{synth_cells["sg13g2_or2"][2][0]}"+r"}"+f"\n"+
                        r"\def\baseChangePMCaporC{"+    f"{synth_cells["sg13g2_or3"][2][0]}"+r"}"+f"\n"+
                        r"\def\baseChangePMCaporD{"+    f"{synth_cells["sg13g2_or4"][2][0]}"+r"}"+f"\n"+
                        r"\def\baseChangePMCapxnorB{"+  f"{synth_cells["sg13g2_xnor2"][2][0]}"+r"}"+f"\n"+
                        r"\def\baseChangePMCapxorB{"+   f"{synth_cells["sg13g2_xor2"][2][0]}"+r"}"+f"\n"+
                        r"\def\baseChangeCapaBAo{"+     f"{synth_cells["sg13g2_a21o"][2][1]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\baseChangeCapaBAoi{"+    f"{synth_cells["sg13g2_a21oi"][2][1]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\baseChangeCapaBBAoi{"+   f"{synth_cells["sg13g2_a221oi"][2][1]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\baseChangeCapaBBoi{"+    f"{synth_cells["sg13g2_a22oi"][2][1]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\baseChangeCapandB{"+     f"{synth_cells["sg13g2_and2"][2][1]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\baseChangeCapandC{"+     f"{synth_cells["sg13g2_and3"][2][1]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\baseChangeCapandD{"+     f"{synth_cells["sg13g2_and4"][2][1]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\baseChangeCapdfrbpq{"+   f"{synth_cells["sg13g2_dfrbpq"][2][1]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\baseChangeCapinv{"+      f"{synth_cells["sg13g2_inv"][2][1]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\baseChangeCaplgcp{"+     f"{synth_cells["sg13g2_lgcp"][2][1]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\baseChangeCapmuxB{"+     f"{synth_cells["sg13g2_mux2"][2][1]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\baseChangeCapmuxD{"+     f"{synth_cells["sg13g2_mux4"][2][1]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\baseChangeCapnandB{"+    f"{synth_cells["sg13g2_nand2"][2][1]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\baseChangeCapnandBb{"+   f"{synth_cells["sg13g2_nand2b"][2][1]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\baseChangeCapnandC{"+    f"{synth_cells["sg13g2_nand3"][2][1]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\baseChangeCapnandCb{"+   f"{synth_cells["sg13g2_nand3b"][2][1]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\baseChangeCapnandD{"+    f"{synth_cells["sg13g2_nand4"][2][1]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\baseChangeCapnorB{"+     f"{synth_cells["sg13g2_nor2"][2][1]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\baseChangeCapnorBb{"+    f"{synth_cells["sg13g2_nor2b"][2][1]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\baseChangeCapnorC{"+     f"{synth_cells["sg13g2_nor3"][2][1]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\baseChangeCapnorD{"+     f"{synth_cells["sg13g2_nor4"][2][1]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\baseChangeCapoBAai{"+    f"{synth_cells["sg13g2_o21ai"][2][1]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\baseChangeCaporB{"+      f"{synth_cells["sg13g2_or2"][2][1]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\baseChangeCaporC{"+      f"{synth_cells["sg13g2_or3"][2][1]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\baseChangeCaporD{"+      f"{synth_cells["sg13g2_or4"][2][1]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\baseChangeCapxnorB{"+    f"{synth_cells["sg13g2_xnor2"][2][1]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\baseChangeCapxorB{"+     f"{synth_cells["sg13g2_xor2"][2][1]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\spiCapaBAo{"+            f"{synth_cells["sg13g2_a21o"][3]}"+r"}"+f"\n"+
                        r"\def\spiCapaBAoi{"+           f"{synth_cells["sg13g2_a21oi"][3]}"+r"}"+f"\n"+
                        r"\def\spiCapaBBAoi{"+          f"{synth_cells["sg13g2_a221oi"][3]}"+r"}"+f"\n"+
                        r"\def\spiCapaBBoi{"+           f"{synth_cells["sg13g2_a22oi"][3]}"+r"}"+f"\n"+
                        r"\def\spiCapandB{"+            f"{synth_cells["sg13g2_and2"][3]}"+r"}"+f"\n"+
                        r"\def\spiCapandC{"+            f"{synth_cells["sg13g2_and3"][3]}"+r"}"+f"\n"+
                        r"\def\spiCapandD{"+            f"{synth_cells["sg13g2_and4"][3]}"+r"}"+f"\n"+
                        r"\def\spiCapdfrbpq{"+          f"{synth_cells["sg13g2_dfrbpq"][3]}"+r"}"+f"\n"+
                        r"\def\spiCapinv{"+             f"{synth_cells["sg13g2_inv"][3]}"+r"}"+f"\n"+
                        r"\def\spiCaplgcp{"+            f"{synth_cells["sg13g2_lgcp"][3]}"+r"}"+f"\n"+
                        r"\def\spiCapmuxB{"+            f"{synth_cells["sg13g2_mux2"][3]}"+r"}"+f"\n"+
                        r"\def\spiCapmuxD{"+            f"{synth_cells["sg13g2_mux4"][3]}"+r"}"+f"\n"+
                        r"\def\spiCapnandB{"+           f"{synth_cells["sg13g2_nand2"][3]}"+r"}"+f"\n"+
                        r"\def\spiCapnandBb{"+          f"{synth_cells["sg13g2_nand2b"][3]}"+r"}"+f"\n"+
                        r"\def\spiCapnandC{"+           f"{synth_cells["sg13g2_nand3"][3]}"+r"}"+f"\n"+
                        r"\def\spiCapnandCb{"+          f"{synth_cells["sg13g2_nand3b"][3]}"+r"}"+f"\n"+
                        r"\def\spiCapnandD{"+           f"{synth_cells["sg13g2_nand4"][3]}"+r"}"+f"\n"+
                        r"\def\spiCapnorB{"+            f"{synth_cells["sg13g2_nor2"][3]}"+r"}"+f"\n"+
                        r"\def\spiCapnorBb{"+           f"{synth_cells["sg13g2_nor2b"][3]}"+r"}"+f"\n"+
                        r"\def\spiCapnorC{"+            f"{synth_cells["sg13g2_nor3"][3]}"+r"}"+f"\n"+
                        r"\def\spiCapnorD{"+            f"{synth_cells["sg13g2_nor4"][3]}"+r"}"+f"\n"+
                        r"\def\spiCapoBAai{"+           f"{synth_cells["sg13g2_o21ai"][3]}"+r"}"+f"\n"+
                        r"\def\spiCaporB{"+             f"{synth_cells["sg13g2_or2"][3]}"+r"}"+f"\n"+
                        r"\def\spiCaporC{"+             f"{synth_cells["sg13g2_or3"][3]}"+r"}"+f"\n"+
                        r"\def\spiCaporD{"+             f"{synth_cells["sg13g2_or4"][3]}"+r"}"+f"\n"+
                        r"\def\spiCapxnorB{"+           f"{synth_cells["sg13g2_xnor2"][3]}"+r"}"+f"\n"+
                        r"\def\spiCapxorB{"+            f"{synth_cells["sg13g2_xor2"][3]}"+r"}"+f"\n"+   
                        r"\def\spiModaBAo{"+            f"{synth_cells["sg13g2_a21o"][4]}"+r"}"+f"\n"+
                        r"\def\spiModaBAoi{"+           f"{synth_cells["sg13g2_a21oi"][4]}"+r"}"+f"\n"+
                        r"\def\spiModaBBAoi{"+          f"{synth_cells["sg13g2_a221oi"][4]}"+r"}"+f"\n"+
                        r"\def\spiModaBBoi{"+           f"{synth_cells["sg13g2_a22oi"][4]}"+r"}"+f"\n"+ 
                        r"\def\spiModandB{"+            f"{synth_cells["sg13g2_and2"][4]}"+r"}"+f"\n"+ 
                        r"\def\spiModandC{"+            f"{synth_cells["sg13g2_and3"][4]}"+r"}"+f"\n"+
                        r"\def\spiModandD{"+            f"{synth_cells["sg13g2_and4"][4]}"+r"}"+f"\n"+ 
                        r"\def\spiModdfrbpq{"+          f"{synth_cells["sg13g2_dfrbpq"][4]}"+r"}"+f"\n"+
                        r"\def\spiModinv{"+             f"{synth_cells["sg13g2_inv"][4]}"+r"}"+f"\n"+ 
                        r"\def\spiModlgcp{"+            f"{synth_cells["sg13g2_lgcp"][4]}"+r"}"+f"\n"+   
                        r"\def\spiModmuxB{"+            f"{synth_cells["sg13g2_mux2"][4]}"+r"}"+f"\n"+ 
                        r"\def\spiModmuxD{"+            f"{synth_cells["sg13g2_mux4"][4]}"+r"}"+f"\n"+   
                        r"\def\spiModnandB{"+           f"{synth_cells["sg13g2_nand2"][4]}"+r"}"+f"\n"+ 
                        r"\def\spiModnandBb{"+          f"{synth_cells["sg13g2_nand2b"][4]}"+r"}"+f"\n"+
                        r"\def\spiModnandC{"+           f"{synth_cells["sg13g2_nand3"][4]}"+r"}"+f"\n"+
                        r"\def\spiModnandCb{"+          f"{synth_cells["sg13g2_nand3b"][4]}"+r"}"+f"\n"
                        r"\def\spiModnandD{"+           f"{synth_cells["sg13g2_nand4"][4]}"+r"}"+f"\n"+
                        r"\def\spiModnorB{"+            f"{synth_cells["sg13g2_nor2"][4]}"+r"}"+f"\n"+ 
                        r"\def\spiModnorBb{"+           f"{synth_cells["sg13g2_nor2b"][4]}"+r"}"+f"\n"+
                        r"\def\spiModnorC{"+            f"{synth_cells["sg13g2_nor3"][4]}"+r"}"+f"\n"+
                        r"\def\spiModnorD{"+            f"{synth_cells["sg13g2_nor4"][4]}"+r"}"+f"\n"+
                        r"\def\spiModoBAai{"+           f"{synth_cells["sg13g2_o21ai"][4]}"+r"}"+f"\n"+
                        r"\def\spiModorB{"+             f"{synth_cells["sg13g2_or2"][4]}"+r"}"+f"\n"+
                        r"\def\spiModorC{"+             f"{synth_cells["sg13g2_or3"][4]}"+r"}"+f"\n"+
                        r"\def\spiModorD{"+             f"{synth_cells["sg13g2_or4"][4]}"+r"}"+f"\n"+
                        r"\def\spiModxnorB{"+           f"{synth_cells["sg13g2_xnor2"][4]}"+r"}"+f"\n"+
                        r"\def\spiModxorB{"+            f"{synth_cells["sg13g2_xor2"][4]}"+r"}"+f"\n"+
                        r"\def\spiChangePMCapaBAo{"+    f"{synth_cells["sg13g2_a21o"][5][0]}"+r"}"+f"\n"+
                        r"\def\spiChangePMCapaBAoi{"+   f"{synth_cells["sg13g2_a21oi"][5][0]}"+r"}"+f"\n"+
                        r"\def\spiChangePMCapaBBAoi{"+  f"{synth_cells["sg13g2_a221oi"][5][0]}"+r"}"+f"\n"+
                        r"\def\spiChangePMCapaBBoi{"+   f"{synth_cells["sg13g2_a22oi"][5][0]}"+r"}"+f"\n"+
                        r"\def\spiChangePMCapandB{"+    f"{synth_cells["sg13g2_and2"][5][0]}"+r"}"+f"\n"+
                        r"\def\spiChangePMCapandC{"+    f"{synth_cells["sg13g2_and3"][5][0]}"+r"}"+f"\n"+
                        r"\def\spiChangePMCapandD{"+    f"{synth_cells["sg13g2_and4"][5][0]}"+r"}"+f"\n"+
                        r"\def\spiChangePMCapdfrbpq{"+  f"{synth_cells["sg13g2_dfrbpq"][5][0]}"+r"}"+f"\n"+
                        r"\def\spiChangePMCapinv{"+     f"{synth_cells["sg13g2_inv"][5][0]}"+r"}"+f"\n"+
                        r"\def\spiChangePMCaplgcp{"+    f"{synth_cells["sg13g2_lgcp"][5][0]}"+r"}"+f"\n"+
                        r"\def\spiChangePMCapmuxB{"+    f"{synth_cells["sg13g2_mux2"][5][0]}"+r"}"+f"\n"+
                        r"\def\spiChangePMCapmuxD{"+    f"{synth_cells["sg13g2_mux4"][5][0]}"+r"}"+f"\n"+
                        r"\def\spiChangePMCapnandB{"+   f"{synth_cells["sg13g2_nand2"][5][0]}"+r"}"+f"\n"+
                        r"\def\spiChangePMCapnandBb{"+  f"{synth_cells["sg13g2_nand2b"][5][0]}"+r"}"+f"\n"+
                        r"\def\spiChangePMCapnandC{"+   f"{synth_cells["sg13g2_nand3"][5][0]}"+r"}"+f"\n"+
                        r"\def\spiChangePMCapnandCb{"+  f"{synth_cells["sg13g2_nand3b"][5][0]}"+r"}"+f"\n"+
                        r"\def\spiChangePMCapnandD{"+   f"{synth_cells["sg13g2_nand4"][5][0]}"+r"}"+f"\n"+
                        r"\def\spiChangePMCapnorB{"+    f"{synth_cells["sg13g2_nor2"][5][0]}"+r"}"+f"\n"+
                        r"\def\spiChangePMCapnorBb{"+   f"{synth_cells["sg13g2_nor2b"][5][0]}"+r"}"+f"\n"+
                        r"\def\spiChangePMCapnorC{"+    f"{synth_cells["sg13g2_nor3"][5][0]}"+r"}"+f"\n"+
                        r"\def\spiChangePMCapnorD{"+    f"{synth_cells["sg13g2_nor4"][5][0]}"+r"}"+f"\n"+
                        r"\def\spiChangePMCapoBAai{"+   f"{synth_cells["sg13g2_o21ai"][5][0]}"+r"}"+f"\n"+
                        r"\def\spiChangePMCaporB{"+     f"{synth_cells["sg13g2_or2"][5][0]}"+r"}"+f"\n"+
                        r"\def\spiChangePMCaporC{"+     f"{synth_cells["sg13g2_or3"][5][0]}"+r"}"+f"\n"+
                        r"\def\spiChangePMCaporD{"+     f"{synth_cells["sg13g2_or4"][5][0]}"+r"}"+f"\n"+ 
                        r"\def\spiChangePMCapxnorB{"+   f"{synth_cells["sg13g2_xnor2"][5][0]}"+r"}"+f"\n"+
                        r"\def\spiChangePMCapxorB{"+    f"{synth_cells["sg13g2_xor2"][5][0]}"+r"}"+f"\n"+
                        r"\def\spiChangeCapaBAo{"+      f"{synth_cells["sg13g2_a21o"][5][1]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\spiChangeCapaBAoi{"+     f"{synth_cells["sg13g2_a21oi"][5][1]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\spiChangeCapaBBAoi{"+    f"{synth_cells["sg13g2_a221oi"][5][1]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\spiChangeCapaBBoi{"+     f"{synth_cells["sg13g2_a22oi"][5][1]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\spiChangeCapandB{"+      f"{synth_cells["sg13g2_and2"][5][1]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\spiChangeCapandC{"+      f"{synth_cells["sg13g2_and3"][5][1]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\spiChangeCapandD{"+      f"{synth_cells["sg13g2_and4"][5][1]}"+r"}"+f"\n"+
                        r"\def\spiChangeCapdfrbpq{"+    f"{synth_cells["sg13g2_dfrbpq"][5][1]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\spiChangeCapinv{"+       f"{synth_cells["sg13g2_inv"][5][1]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\spiChangeCaplgcp{"+      f"{synth_cells["sg13g2_lgcp"][5][1]}"+r"}"+f"\n"+
                        r"\def\spiChangeCapmuxB{"+      f"{synth_cells["sg13g2_mux2"][5][1]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\spiChangeCapmuxD{"+      f"{synth_cells["sg13g2_mux4"][5][1]}"+r"}"+f"\n"+
                        r"\def\spiChangeCapnandB{"+     f"{synth_cells["sg13g2_nand2"][5][1]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\spiChangeCapnandBb{"+    f"{synth_cells["sg13g2_nand2b"][5][1]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\spiChangeCapnandC{"+     f"{synth_cells["sg13g2_nand3"][5][1]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\spiChangeCapnandCb{"+    f"{synth_cells["sg13g2_nand3b"][5][1]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\spiChangeCapnandD{"+     f"{synth_cells["sg13g2_nand4"][5][1]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\spiChangeCapnorB{"+      f"{synth_cells["sg13g2_nor2"][5][1]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\spiChangeCapnorBb{"+     f"{synth_cells["sg13g2_nor2b"][5][1]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\spiChangeCapnorC{"+      f"{synth_cells["sg13g2_nor3"][5][1]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\spiChangeCapnorD{"+      f"{synth_cells["sg13g2_nor4"][5][1]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\spiChangeCapoBAai{"+     f"{synth_cells["sg13g2_o21ai"][5][1]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\spiChangeCaporB{"+       f"{synth_cells["sg13g2_or2"][5][1]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\spiChangeCaporC{"+       f"{synth_cells["sg13g2_or3"][5][1]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\spiChangeCaporD{"+       f"{synth_cells["sg13g2_or4"][5][1]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\spiChangeCapxnorB{"+     f"{synth_cells["sg13g2_xnor2"][5][1]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\spiChangeCapxorB{"+      f"{synth_cells["sg13g2_xor2"][5][1]}"+r"}"+f"\n")

    create_table6_15()

    def create_table6_16():
        synth_area = {}

        def get_final_synth_area(final_synth_area):
            return final_synth_area["inv"] + final_synth_area["clk_gates"] + final_synth_area["sequential"] + final_synth_area["combinational"]

        def get_final_synth_clk_area(final_synth_clk_area):
            return final_synth_clk_area["repair_buffer"] + final_synth_clk_area["clock_buffer"] + final_synth_clk_area["clock_inverter"]

        def get_area(cell_dict):
            area = 0
            for cell_name, cell_attributes in cell_dict.items():
                area += cell_attributes["count"]*float(cell_attributes["area_per"])

            return area

        def area_change(base, coprocessor):
            sym_pm = lambda x: r"$+$" if round(x,2) > 0 else (r"$-$" if round(x,2) < 0 else r"$\pm$")
            change = (coprocessor/base)-1
            return [sym_pm(change*1e2), abs(change)]


        spi_base = get_area(synthesis["yosys_stat_base"]["spi_controller"])
        spi_coprocessor = get_area(synthesis["yosys_stat_coprocessor"]["spi_controller"])
        synth_area["controller"] = [spi_base, spi_coprocessor, area_change(spi_base, spi_coprocessor)]

        soc_base = get_area(synthesis["yosys_stat_base"]["soc"])
        soc_coprocessor = get_area(synthesis["yosys_stat_coprocessor"]["soc"])
        synth_area["overall"] = [soc_base, soc_coprocessor, area_change(soc_base, soc_coprocessor)]

        timing_base = get_final_synth_area(synthesis_final["final_metric_base"]["area"]["logic"])
        timing_coprocessor = get_final_synth_area(synthesis_final["final_metric_coprocessor"]["area"]["logic"])
        synth_area["timing closure"] = [timing_base, timing_coprocessor, area_change(timing_base, timing_coprocessor)]

        clock_base = get_final_synth_clk_area(synthesis_final["final_metric_base"]["area"]["cts"])
        clock_coprocessor = get_final_synth_clk_area(synthesis_final["final_metric_coprocessor"]["area"]["cts"])
        synth_area["clock tree"] = [clock_base, clock_coprocessor, area_change(clock_base, clock_coprocessor)]
        
        with Path("results/table6.16.tex").open("w", encoding="utf-8", newline="\n") as file:
            file.write(r"% Generated by scripts/recreate_result_values.py --tables; do not edit."+f"\n"+
                        r"\def\controllerBase{"+    f"{synth_area["controller"][0]:.0f}"+r"}"+f"\n"+
                        r"\def\controllerMod{"+     f"{synth_area["controller"][1]:.0f}"+r"}"+f"\n"+
                        r"\def\controllerPMChange{"+f"{synth_area["controller"][2][0]}"+r"}"+f"\n"+
                        r"\def\controllerChange{"+  f"{synth_area["controller"][2][1]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\overallBase{"+       f"{synth_area["overall"][0]:.0f}"+r"}"+f"\n"+
                        r"\def\overallMod{"+        f"{synth_area["overall"][1]:.0f}"+r"}"+f"\n"+
                        r"\def\overallPMChange{"+   f"{synth_area["overall"][2][0]}"+r"}"+f"\n"+
                        r"\def\overallChange{"+     f"{synth_area["overall"][2][1]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\timingBase{"+        f"{synth_area["timing closure"][0]:.0f}"+r"}"+f"\n"+
                        r"\def\timingMod{"+         f"{synth_area["timing closure"][1]:.0f}"+r"}"+f"\n"+
                        r"\def\timingPMChange{"+    f"{synth_area["timing closure"][2][0]}"+r"}"+f"\n"+
                        r"\def\timingChange{"+      f"{synth_area["timing closure"][2][1]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\clockBase{"+         f"{synth_area["clock tree"][0]:.0f}"+r"}"+f"\n"+
                        r"\def\clockMod{"+          f"{synth_area["clock tree"][1]:.0f}"+r"}"+f"\n"+
                        r"\def\clockPMChange{"+     f"{synth_area["clock tree"][2][0]}"+r"}"+f"\n"+
                        r"\def\clockChange{"+       f"{synth_area["clock tree"][2][1]*1e2:.2f}"+r"}"+f"\n")

        return synth_area

    data_table6_16 = create_table6_16()

    def create_figure6_8():
        wave_names = {"busy": "FMD_QNC_greyhound_ihp_partial_tb.FMD_QNC_greyhound_ihp.i_greyhound_ihp.fabric_spi_controller.busy_o",
                      "instr_addr": "FMD_QNC_greyhound_ihp_partial_tb.FMD_QNC_greyhound_ihp.i_greyhound_ihp.i_greyhound_soc.instr_addr_o [31:0]",
                      "obi_start": "FMD_QNC_greyhound_ihp_partial_tb.FMD_QNC_greyhound_ihp.i_greyhound_ihp.fabric_wrapper.fabric_obi_req_i",
                      "obi_stop": "FMD_QNC_greyhound_ihp_partial_tb.FMD_QNC_greyhound_ihp.i_greyhound_ihp.fabric_wrapper.fabric_obi_rvalid_o",
                      "xif_start": "FMD_QNC_greyhound_ihp_partial_tb.FMD_QNC_greyhound_ihp.i_greyhound_ihp.fabric_wrapper.fabric_issue_valid_i",
                      "xif_accept": "FMD_QNC_greyhound_ihp_partial_tb.FMD_QNC_greyhound_ihp.i_greyhound_ihp.fabric_wrapper.fabric_issue_accept_o"}
        flash_image_labels = ["4.5 Static-Full", "4.5 Slot1-DirectOut", "4.5 Slot3-StraightThrough", "4.5 Slot2-LeftShift1", "4.5 Slot3-Crossover", "4.5 Slot2-RightShift", "4.5 Slot2-LeftShift2", "4.5 Slot1-Graycode", "4.7 Static-Static", "4.7 Slot1_2-Combine", "4.7 Slot1_2-Interleave", "4.7 Slot1_2-Function", "all-zeros"]
        soft_subst_labels = ["right-shift1", "left-shift1", "interleave1", "left_shift2", "combine1", "interleave2", "function1", "right-shift2"]
        busy_wave = None
        instr_wave = None
        obi_wave_start = None
        obi_wave_stop = None
        xif_wave_start = None
        xif_wave_stop = None

        for waveform in data["flash_image"]:
            if waveform["name"] == wave_names["busy"]:
                busy_wave = waveform["values"]
            elif waveform["name"] == wave_names["instr_addr"]:
                instr_wave = waveform["values"]
            elif waveform["name"] == wave_names["obi_start"]:
                obi_wave_start = waveform["values"]
            elif waveform["name"] == wave_names["obi_stop"]:
                obi_wave_stop = waveform["values"]
            elif waveform["name"] == wave_names["xif_start"]:
                xif_wave_start = waveform["values"]
            elif waveform["name"] == wave_names["xif_accept"]:
                xif_wave_accept = waveform["values"]

        exception_start = 0
        trigger_reconf = 0
        exception_mret = 0
        subst_index = -1
        label = "IGNORE"
        software_times = {}

        def get_busy_timestamp(exception_timestamp, reconf_timestamp):
            previous_value = -1
            upload_index = 0
            for timestamp, value_bit in busy_wave:
                current_value = int(value_bit)

                if current_value == 1 and previous_value == 0:
                    if timestamp > exception_timestamp and timestamp < reconf_timestamp:
                        return (timestamp, flash_image_labels[upload_index])

                    upload_index += 1

                previous_value = current_value
            
            return (-1, "IGNORE")

        for timestamp, value_bit in instr_wave:        
            value = int(value_bit, 2)
            if value == 0: # Software exception
                exception_start = timestamp
                exception_mret = 0
                subst_index += 1

            if value == 0x120b0:
                (trigger_reconf, label) = get_busy_timestamp(exception_start, timestamp)

                if label != "IGNORE":
                    software_times[soft_subst_labels[subst_index]] = [exception_start*1e-9, (trigger_reconf-exception_start)*1e-6, (timestamp-trigger_reconf)*1e-6]
                else:
                    software_times[soft_subst_labels[subst_index]] = [exception_start*1e-9, 0, (timestamp-exception_start)*1e-6]

        upload_index = 0
        end_time = 0
        start_time = None
        previous_start_value = -1
        obi_labels = ["io1", "io2", "io3"]
        obi_vals = {}
        for timestamp_start, value_start_bit in obi_wave_start:
            if timestamp_start < end_time:
                continue

            current_start_value = int(value_start_bit)

            if current_start_value == 1:
                start_time = timestamp_start

            elif current_start_value == 0:
                if previous_start_value == 1 and start_time is not None:
                    stop_pulse = 0
                    previous_stop_value = -1

                    for timestamp_stop, value_stop_bit in obi_wave_stop:
                        if value_stop_bit == 'x':
                            continue

                        current_stop_value = int(value_stop_bit)

                        if current_stop_value == 0 and previous_stop_value == 1 and timestamp_stop > start_time:
                            stop_pulse += 1
                            end_time = timestamp_stop

                        if stop_pulse == 9:
                            break
                        
                        previous_stop_value = current_stop_value

                    obi_vals[obi_labels[upload_index]] = [start_time*1e-9, (end_time - start_time)*1e-6]
                    upload_index += 1
                    start_time = None

            previous_start_value = current_start_value

        upload_index = 0
        end_time = 0
        start_time = None
        previous_start_value = -1
        xif_labels = ["left-shift1", "left-shift2", "right-shift1", "right-shift2", "set-provided1", "set-provided2", "combine1", "set-provided3", "combine2", "interleave1", "interleave2", "set-provided4", "function1", "function2", "function3", "function4", "interleave3"]
        xif_vals = {}
        for timestamp_start, value_start_bit in xif_wave_start:
            current_start_value = int(value_start_bit)

            if current_start_value == 1:
                for timestamp_accept, value_accept_bit in xif_wave_accept:
                    if value_accept_bit == 'x':
                        continue
                    
                    if timestamp_accept > (timestamp_start+30e3):
                        break

                    if int(value_accept_bit) == 1 and timestamp_accept > timestamp_start and timestamp_accept < (timestamp_start+30e3):
                        start_time = timestamp_start
                        break

            elif current_start_value == 0:
                if previous_start_value == 1 and start_time is not None:
                    xif_vals[xif_labels[upload_index]] = start_time*1e-9
                    upload_index += 1
                    start_time = None

            previous_start_value = current_start_value

        left_shift1_offset = xif_vals["left-shift1"]*1e3 - data_figure6_7["flash_image crossover"][0][0]*1e-6

        with Path("results/sim_flash_image_val.tex").open("w", encoding="utf-8", newline="\n") as file:
            file.write(r"% Generated by scripts/recreate_result_values.py --tables; do not edit."+f"\n"+
                        r"\def\busyTA{"+    f"{data_figure6_7["flash_image static-full"][0][0]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\busyTB{"+    f"{data_figure6_7["flash_image static-full"][0][1]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\busyTC{"+    f"{data_figure6_7["flash_image direct-out"][0][0]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\busyTD{"+    f"{data_figure6_7["flash_image direct-out"][0][1]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\busyTE{"+    f"{data_figure6_7["flash_image straight-through"][0][0]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\busyTF{"+    f"{data_figure6_7["flash_image straight-through"][0][1]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\busyTG{"+    f"{data_figure6_7["flash_image left-shift1"][0][0]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\busyTH{"+    f"{data_figure6_7["flash_image left-shift1"][0][1]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\busyTI{"+    f"{data_figure6_7["flash_image crossover"][0][0]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\busyTJ{"+    f"{data_figure6_7["flash_image crossover"][0][1]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\busyTK{"+    f"{data_figure6_7["flash_image right-shift"][0][0]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\busyTL{"+    f"{data_figure6_7["flash_image right-shift"][0][1]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\busyTM{"+    f"{data_figure6_7["flash_image left-shift2"][0][0]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\busyTN{"+    f"{data_figure6_7["flash_image left-shift2"][0][1]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\busyTO{"+    f"{data_figure6_7["flash_image graycode"][0][0]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\busyTP{"+    f"{data_figure6_7["flash_image graycode"][0][1]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\busyTQ{"+    f"{data_figure6_7["flash_image static"][0][0]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\busyTR{"+    f"{data_figure6_7["flash_image static"][0][1]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\busyTS{"+    f"{data_figure6_7["flash_image combine-slot2"][0][0]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\busyTT{"+    f"{data_figure6_7["flash_image combine-slot2"][0][1]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\busyTU{"+    f"{data_figure6_7["flash_image interleave-slot1"][0][0]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\busyTV{"+    f"{data_figure6_7["flash_image interleave-slot1"][0][1]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\busyTW{"+    f"{data_figure6_7["flash_image function-slot2"][0][0]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\busyTX{"+    f"{data_figure6_7["flash_image function-slot2"][0][1]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\busyTY{"+    f"{data_figure6_7["flash_image all-zeros"][0][0]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\busyTZ{"+    f"{data_figure6_7["flash_image all-zeros"][0][1]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\xifTA{"+     f"{left_shift1_offset:.2f}"+r"}"+f"\n"+
                        r"\def\xifTB{"+     f"{xif_vals["left-shift2"]:.2f}"+r"}"+f"\n"+
                        r"\def\xifTC{"+     f"{xif_vals["right-shift1"]:.2f}"+r"}"+f"\n"+
                        r"\def\xifTD{"+     f"{xif_vals["right-shift2"]:.2f}"+r"}"+f"\n"+
                        r"\def\xifTE{"+     f"{xif_vals["set-provided1"]:.2f}"+r"}"+f"\n"+
                        r"\def\xifTF{"+     f"{xif_vals["set-provided2"]:.2f}"+r"}"+f"\n"+
                        r"\def\xifTG{"+     f"{xif_vals["combine1"]:.2f}"+r"}"+f"\n"+
                        r"\def\xifTH{"+     f"{xif_vals["set-provided3"]:.2f}"+r"}"+f"\n"+
                        r"\def\xifTI{"+     f"{xif_vals["combine2"]:.2f}"+r"}"+f"\n"+
                        r"\def\xifTJ{"+     f"{xif_vals["interleave1"]:.2f}"+r"}"+f"\n"+
                        r"\def\xifTK{"+     f"{xif_vals["interleave2"]:.2f}"+r"}"+f"\n"+
                        r"\def\xifTL{"+     f"{xif_vals["set-provided4"]:.2f}"+r"}"+f"\n"+
                        r"\def\xifTM{"+     f"{xif_vals["function1"]:.2f}"+r"}"+f"\n"+
                        r"\def\xifTN{"+     f"{xif_vals["function2"]:.2f}"+r"}"+f"\n"+
                        r"\def\xifTO{"+     f"{xif_vals["function3"]:.2f}"+r"}"+f"\n"+
                        r"\def\xifTP{"+     f"{xif_vals["function4"]:.2f}"+r"}"+f"\n"+
                        r"\def\xifTQ{"+     f"{xif_vals["interleave3"]:.2f}"+r"}"+f"\n"+
                        r"\def\xifDA{"+     f"{60}"+r"}"+f"\n"+
                        r"\def\xifDB{"+     f"{60}"+r"}"+f"\n"+
                        r"\def\xifDC{"+     f"{60}"+r"}"+f"\n"+
                        r"\def\xifDD{"+     f"{60}"+r"}"+f"\n"+
                        r"\def\xifDE{"+     f"{60}"+r"}"+f"\n"+
                        r"\def\xifDF{"+     f"{60}"+r"}"+f"\n"+
                        r"\def\xifDG{"+     f"{60}"+r"}"+f"\n"+
                        r"\def\xifDH{"+     f"{60}"+r"}"+f"\n"+
                        r"\def\xifDI{"+     f"{60}"+r"}"+f"\n"+
                        r"\def\xifDJ{"+     f"{60}"+r"}"+f"\n"+
                        r"\def\xifDK{"+     f"{60}"+r"}"+f"\n"+
                        r"\def\xifDL{"+     f"{60}"+r"}"+f"\n"+
                        r"\def\xifDM{"+     f"{60}"+r"}"+f"\n"+
                        r"\def\xifDN{"+     f"{60}"+r"}"+f"\n"+
                        r"\def\xifDO{"+     f"{60}"+r"}"+f"\n"+
                        r"\def\xifDP{"+     f"{60}"+r"}"+f"\n"+
                        r"\def\xifDQ{"+     f"{60}"+r"}"+f"\n"+
                        r"\def\obiTA{"+     f"{obi_vals["io1"][0]:.2f}"+r"}"+f"\n"+
                        r"\def\obiTB{"+     f"{obi_vals["io2"][0]:.2f}"+r"}"+f"\n"+
                        r"\def\obiTC{"+     f"{obi_vals["io3"][0]:.2f}"+r"}"+f"\n"+
                        r"\def\obiDA{"+     f"{obi_vals["io1"][1]:.0f}"+r"}"+f"\n"+
                        r"\def\obiDB{"+     f"{obi_vals["io2"][1]:.0f}"+r"}"+f"\n"+
                        r"\def\obiDC{"+     f"{obi_vals["io3"][1]:.0f}"+r"}"+f"\n"+
                        r"\def\substTA{"+   f"{software_times["left_shift2"][0]:.2f}"+r"}"+f"\n"+
                        r"\def\substTB{"+   f"{software_times["right-shift2"][0]:.2f}"+r"}"+f"\n"+
                        r"\def\substDA{"+   f"{software_times["right-shift1"][1]:.2f}"+r"}"+f"\n"+
                        r"\def\substDB{"+   f"{software_times["right-shift1"][2]:.2f}"+r"}"+f"\n"+
                        r"\def\substDC{"+   f"{software_times["left-shift1"][1]:.2f}"+r"}"+f"\n"+
                        r"\def\substDD{"+   f"{software_times["left-shift1"][2]:.2f}"+r"}"+f"\n"+
                        r"\def\substDE{"+   f"{software_times["interleave1"][1]:.2f}"+r"}"+f"\n"+
                        r"\def\substDF{"+   f"{software_times["interleave1"][2]:.2f}"+r"}"+f"\n"+
                        r"\def\substDG{"+   f"{software_times["left_shift2"][2]:.2f}"+r"}"+f"\n"+
                        r"\def\substDH{"+   f"{software_times["combine1"][1]:.2f}"+r"}"+f"\n"+
                        r"\def\substDI{"+   f"{software_times["combine1"][2]:.2f}"+r"}"+f"\n"+
                        r"\def\substDJ{"+   f"{software_times["interleave2"][1]:.2f}"+r"}"+f"\n"+
                        r"\def\substDK{"+   f"{software_times["interleave2"][2]:.2f}"+r"}"+f"\n"+
                        r"\def\substDL{"+   f"{software_times["function1"][1]:.2f}"+r"}"+f"\n"+
                        r"\def\substDM{"+   f"{software_times["function1"][2]:.2f}"+r"}"+f"\n"+
                        r"\def\substDN{"+   f"{software_times["right-shift2"][2]:.2f}"+r"}"+f"\n")

        return {"xif": xif_vals, "obi": obi_vals, "software": software_times}

    data_figure6_8 = create_figure6_8()

    def create_text_values():
        dedup_fazy_red = abs(data_table6_8["fazyrv"][1]-1)*1e2
        dedup_fazy_timesave = (data_table6_5["upload_time"]["controller"]*1e-6)-(data_table6_8["fazyrv"][2]*1e6)
        orig_upload_time = data_table6_5["upload_time"]["controller"]*1e-9
        static_absolute_size_reduction = [data_table6_9["4.5 Static-Static.bit"][1]-data_table6_9["4.5 Static-Static.bit"][0], data_table6_9["4.7 Static-Static.bit"][1]-data_table6_9["4.7 Static-Static.bit"][0], data_table6_9["6.3 Static-Static.hex"][1]-data_table6_9["6.3 Static-Static.hex"][0]]

        deduplication_savings = {}
        max_dedup_safe = None
        max_dedup_dyn_safe = None
        for key, val in data_table6_9.items():
            if val[0] == "---" or val[1] == "---":
                continue
            
            deduplication_savings[key] = val[0]-val[1]

            if key in ["4.5 Static-Full.bit", "4.5 Slot1-DirectOut.bit", "4.5 Slot3-StraightThrough.bit", "4.5 Slot2-LeftShift.bit", "4.5 Slot3-Crossover.bit", "4.5 Slot2-RightShift.bit", "4.5 Slot2-LeftShift.bit", "4.5 Slot1-Graycode.bit", "4.7 Static-Static.bit", "4.7 Slot1_2-Combine.bit", "4.7 Slot1_2-Interleave.bit", "4.7 Slot1_2-Function.bit"]:
                if max_dedup_safe == None or deduplication_savings[key] > max_dedup_safe:
                    max_dedup_safe = deduplication_savings[key]

            if key in ["4.5 Slot1-DirectOut.bit", "4.5 Slot3-StraightThrough.bit", "4.5 Slot2-LeftShift.bit", "4.5 Slot3-Crossover.bit", "4.5 Slot2-RightShift.bit", "4.5 Slot2-LeftShift.bit", "4.5 Slot1-Graycode.bit", "4.7 Slot1_2-Combine.bit", "4.7 Slot1_2-Interleave.bit", "4.7 Slot1_2-Function.bit"]:
                if max_dedup_dyn_safe == None or deduplication_savings[key] > max_dedup_dyn_safe:
                    max_dedup_dyn_safe = deduplication_savings[key]

        overall_dedup_safe = 0
        for key, val in deduplication_savings.items():
            overall_dedup_safe += val

        deduplication_savings_chunk = {}
        max_dedup_safe_chunk = None
        max_dedup_dyn_safe_chunk = None
        for key, val in data_table6_10.items():
            if val[0] == "---" or val[1] == "---":
                continue
            
            deduplication_savings_chunk[key] = val[0]-val[1]

            if key in ["4.5 Static-Full.bit", "4.5 Slot1-DirectOut.bit", "4.5 Slot3-StraightThrough.bit", "4.5 Slot2-LeftShift.bit", "4.5 Slot3-Crossover.bit", "4.5 Slot2-RightShift.bit", "4.5 Slot2-LeftShift.bit", "4.5 Slot1-Graycode.bit", "4.7 Static-Static.bit", "4.7 Slot1_2-Combine.bit", "4.7 Slot1_2-Interleave.bit", "4.7 Slot1_2-Function.bit"]:
                if max_dedup_safe_chunk == None or deduplication_savings_chunk[key] > max_dedup_safe_chunk:
                    max_dedup_safe_chunk = deduplication_savings_chunk[key]

            if key in ["4.5 Slot1-DirectOut.bit", "4.5 Slot3-StraightThrough.bit", "4.5 Slot2-LeftShift.bit", "4.5 Slot3-Crossover.bit", "4.5 Slot2-RightShift.bit", "4.5 Slot2-LeftShift.bit", "4.5 Slot1-Graycode.bit", "4.7 Slot1_2-Combine.bit", "4.7 Slot1_2-Interleave.bit", "4.7 Slot1_2-Function.bit"]:
                if max_dedup_dyn_safe_chunk == None or deduplication_savings_chunk[key] > max_dedup_dyn_safe_chunk:
                    max_dedup_dyn_safe_chunk = deduplication_savings_chunk[key]

        overall_dedup_safe_chunk = 0
        for key, val in deduplication_savings_chunk.items():
            overall_dedup_safe_chunk += val

        overall_reloc_add = 18256*2 # Full image without legacy 8 byte zeros
        overall_reloc_add_chunk = math.ceil(overall_reloc_add/2048)

        min_reloc_over = None
        min_dyn_reloc_over = None
        max_reloc_over = None
        for bitstream in ["4.5 Slot1-DirectOut.bit", "4.5 Slot1-Graycode.bit", "4.5 Slot2-LeftShift.bit", "4.5 Slot2-RightShift.bit", "4.5 Slot3-Crossover.bit", "4.5 Slot3-StraightThrough.bit", "4.7 Slot1_2-Combine.bit", "4.7 Slot1_2-Function.bit", "4.7 Slot1_2-Interleave.bit", "6.3 Slot1_2-Combine.hex", "6.3 Slot1_2-Function.hex", "6.3 Slot1_2-Interleave.hex"]:
            if max_reloc_over == None or data_table6_11[bitstream][4] > max_reloc_over:
                max_reloc_over = data_table6_11[bitstream][4]

            if min_reloc_over == None or data_table6_11[bitstream][4] < min_reloc_over:
                min_reloc_over = data_table6_11[bitstream][4]

            if bitstream in ["4.5 Slot3-Crossover.bit", "4.5 Slot3-StraightThrough.bit", "4.7 Slot1_2-Combine.bit", "4.7 Slot1_2-Function.bit", "4.7 Slot1_2-Interleave.bit", "6.3 Slot1_2-Combine.hex", "6.3 Slot1_2-Function.hex", "6.3 Slot1_2-Interleave.hex"]:
                if min_dyn_reloc_over == None or data_table6_11[bitstream][4] < min_dyn_reloc_over:
                    min_dyn_reloc_over = data_table6_11[bitstream][4]

        N_bitstreams = []
        d_avg_byte = 0
        d_avg_chunk = 0
        d_avg_byte_sel = []
        d_avg_chunk_sel = []
        for bitstream in ["4.7 Slot1_2-Combine.bit", "4.7 Slot1_2-Function.bit", "4.7 Slot1_2-Interleave.bit"]:
            d_avg_byte_sel.append(data_table6_9[bitstream][1])
            d_avg_chunk_sel.append(data_table6_10[bitstream][1])
        
        d_avg_byte = sum(d_avg_byte_sel)/len(d_avg_byte_sel)
        d_avg_chunk = sum(d_avg_chunk_sel)/len(d_avg_chunk_sel)

        N_bitstreams.append(calculate_relocation_bitstreams(18256, data_table6_9["4.7 Static-Static.bit"][1], d_avg_byte, 2))
        N_bitstreams.append(calculate_relocation_bitstreams(9, data_table6_10["4.7 Static-Static.bit"][1], d_avg_chunk, 2))

        d_avg_stand_byte = 0
        d_avg_stand_byte_sel = []
        for bitstream in ["6.3 Slot1_2-Combine.hex", "6.3 Slot1_2-Function.hex", "6.3 Slot1_2-Interleave.hex"]:
            d_avg_stand_byte_sel.append(data_table6_9[bitstream][1])

        d_avg_stand_byte = sum(d_avg_stand_byte_sel)/len(d_avg_stand_byte_sel)
        N_bitstreams.append(calculate_relocation_bitstreams(18256, data_table6_9["6.3 Static-Static.hex"][1], d_avg_stand_byte, 2))

        for key, val in data_table6_9.items():
            if val[0] == "---" or val[1] == "---":
                continue
            
            deduplication_savings[key] = val[0]-val[1]

            if key in ["4.5 Static-Full.bit", "4.5 Slot1-DirectOut.bit", "4.5 Slot3-StraightThrough.bit", "4.5 Slot2-LeftShift.bit", "4.5 Slot3-Crossover.bit", "4.5 Slot2-RightShift.bit", "4.5 Slot2-LeftShift.bit", "4.5 Slot1-Graycode.bit", "4.7 Static-Static.bit", "4.7 Slot1_2-Combine.bit", "4.7 Slot1_2-Interleave.bit", "4.7 Slot1_2-Function.bit"]:
                if max_dedup_safe == None or deduplication_savings[key] > max_dedup_safe:
                    max_dedup_safe = deduplication_savings[key]

            if key in ["4.5 Slot1-DirectOut.bit", "4.5 Slot3-StraightThrough.bit", "4.5 Slot2-LeftShift.bit", "4.5 Slot3-Crossover.bit", "4.5 Slot2-RightShift.bit", "4.5 Slot2-LeftShift.bit", "4.5 Slot1-Graycode.bit", "4.7 Slot1_2-Combine.bit", "4.7 Slot1_2-Interleave.bit", "4.7 Slot1_2-Function.bit"]:
                if max_dedup_dyn_safe == None or deduplication_savings[key] > max_dedup_dyn_safe:
                    max_dedup_dyn_safe = deduplication_savings[key]

        reconf_lower_bound = None
        subst_upper_bound = None
        subst_slowdown_min = None
        subst_slowdown_max = None
        for bitstream in ["4.5 Slot2-LeftShift.bit", "4.5 Slot2-RightShift.bit", "4.7 Slot1_2-Combine.bit", "4.7 Slot1_2-Function.bit", "4.7 Slot1_2-Interleave.bit"]:
            if reconf_lower_bound == None or data_table6_9[bitstream][3] < reconf_lower_bound:
                reconf_lower_bound = data_table6_9[bitstream][3]

            if subst_upper_bound == None or data_table6_13[bitstream][0] > subst_upper_bound:
                subst_upper_bound = data_table6_13[bitstream][0]

            if subst_slowdown_max == None or data_table6_13[bitstream][1] > subst_slowdown_max:
                subst_slowdown_max = data_table6_13[bitstream][1]

            if subst_slowdown_min == None or data_table6_13[bitstream][1] < subst_slowdown_min:
                subst_slowdown_min = data_table6_13[bitstream][1]

        with Path("results/text_vals.tex").open("w", encoding="utf-8", newline="\n") as file:
            file.write(r"% Generated by scripts/recreate_result_values.py --tables; do not edit."+f"\n"+
                        r"\def\valDedupRedComplex{"+            f"{dedup_fazy_red:.2f}"+r"}"+f"\n"+
                        r"\def\valDedupRedComplexTimeSave{"+    f"{dedup_fazy_timesave:.0f}"+r"}"+f"\n"
                        r"\def\valOrigUpTime{"+                 f"{orig_upload_time:.2f}"+r"}"+f"\n"+
                        r"\def\valRedStaticA{"+                 f"{static_absolute_size_reduction[0]:.0f}"+r"}"+f"\n"+
                        r"\def\valRedStaticB{"+                 f"{static_absolute_size_reduction[1]:.0f}"+r"}"+f"\n"+
                        r"\def\valRedStaticC{"+                 f"{static_absolute_size_reduction[2]:.0f}"+r"}"+f"\n"+
                        r"\def\valMaxDedupSave{"+               f"{max_dedup_safe:.0f}"+r"}"+f"\n"+
                        r"\def\valMaxDedupSaveDyn{"+            f"{max_dedup_dyn_safe:.0f}"+r"}"+f"\n"+
                        r"\def\valMaxDedupSaveChunks{"+         f"{max_dedup_safe_chunk:.0f}"+r"}"+f"\n"+
                        r"\def\valMaxDedupSaveChunksByte{"+     f"{max_dedup_safe_chunk*2048:.0f}"+r"}"+f"\n"+
                        r"\def\valMaxDedupSaveDynChunks{"+      f"{max_dedup_dyn_safe_chunk:.0f}"+r"}"+f"\n"+
                        r"\def\valMaxDedupSaveDynChunksByte{"+  f"{max_dedup_dyn_safe_chunk*2048:.0f}"+r"}"+f"\n"+
                        r"\def\valOverallDedupSave{"+           f"{overall_dedup_safe:.0f}"+r"}"+f"\n"+
                        r"\def\valOverallDedupSaveChunks{"+     f"{overall_dedup_safe_chunk:.0f}"+r"}"+f"\n"+
                        r"\def\valOverallRelocAdd{"+            f"{overall_reloc_add:.0f}"+r"}"+f"\n"+
                        r"\def\valOverallRelocAddChunks{"+      f"{overall_reloc_add_chunk:.0f}"+r"}"+f"\n"+
                        r"\def\valRelocOverMin{"+               f"{min_reloc_over*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\valRelocOverMinDyn{"+            f"{min_dyn_reloc_over*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\valRelocOverMax{"+               f"{max_reloc_over*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\valRelocBreakEven{"+             f"{N_bitstreams[0]:.0f}"+r"}"+f"\n"+
                        r"\def\valRelocBreakEvenStandalone{"+   f"{N_bitstreams[2]:.0f}"+r"}"+f"\n"+
                        r"\def\valRelocBreakEvenChunk{"+        f"{N_bitstreams[1]:.0f}"+r"}"+f"\n"+
                        r"\def\valFlashLeftAlone{"+             f"{data_figure6_8["software"]["left_shift2"][0]:.2f}"+r"}"+f"\n"+
                        r"\def\valFlashRightAlone{"+            f"{data_figure6_8["software"]["right-shift2"][0]:.2f}"+r"}"+f"\n"+
                        r"\def\valFlashFinalUp{"+               f"{data_figure6_7["flash_image all-zeros"][0][0]*1e-9:.2f}"+r"}"+f"\n"+
                        r"\def\valSubstUpperBound{"+            f"{subst_upper_bound*1e-6:.2f}"+r"}"+f"\n"+
                        r"\def\valReconfDynLowerBound{"+        f"{reconf_lower_bound*1e6:.0f}"+r"}"+f"\n"+
                        r"\def\valSubstMinSlow{"+               f"{subst_slowdown_min:.0f}"+r"}"+f"\n"+
                        r"\def\valSubstMaxSlow{"+               f"{subst_slowdown_max:.0f}"+r"}"+f"\n"+
                        r"\def\valSynthOverallAreaBase{"+       f"{data_table6_16["overall"][0]:.0f}"+r"}"+f"\n"+
                        r"\def\valSynthOverallAreaCo{"+         f"{data_table6_16["overall"][1]:.0f}"+r"}"+f"\n"+
                        r"\def\valSynthOverallAreaIncrease{"+   f"{data_table6_16["overall"][2][1]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\valSynthSPIAreaBase{"+           f"{data_table6_16["controller"][0]:.0f}"+r"}"+f"\n"+
                        r"\def\valSynthSPIAreaCo{"+             f"{data_table6_16["controller"][1]:.0f}"+r"}"+f"\n"+
                        r"\def\valSynthSPIAreaIncrease{"+       f"{data_table6_16["controller"][2][1]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\valSynthClosureAreaBase{"+       f"{data_table6_16["timing closure"][0]:.0f}"+r"}"+f"\n"+
                        r"\def\valSynthClosureAreaCo{"+         f"{data_table6_16["timing closure"][1]:.0f}"+r"}"+f"\n"+
                        r"\def\valSynthClosureAreaIncrease{"+   f"{data_table6_16["timing closure"][2][1]*1e2:.2f}"+r"}"+f"\n"+
                        r"\def\valSynthClkAreaCo{"+             f"{data_table6_16["clock tree"][1]:.0f}"+r"}"+f"\n"
                        )

    create_text_values()


















    # # Create text values
    # text_values = []
    # reconf_overhead = []
    # slowdown = []
    # reloc_overhead = []

    # for name, entry in software_times.items():
    #     reconf_overhead.append((entry["reconf_over"]/upload_times[name]) * 1e2)
    #     slowdown.append(entry["subst"]/60e3)

    # for group in table3["rows"]:
    #     for row in group:
    #         if row[5] != "---" and float(row[5]) > 0.5:
    #             reloc_overhead.append(float(row[5]))

    # text_values.append(r"\section{Referenced Values}"+f"\n")
    # text_values.append({"Average Relocation Overhead": f"{(sum(reloc_overhead)/len(reloc_overhead)):.2f} \\%\n"})
    # text_values.append({"Average Upload Overhead": f"{(sum(reconf_overhead)/len(reconf_overhead)):.2f} \\%\n"})
    # text_values.append({"Average Slowdown": f"{round(sum(slowdown)/len(slowdown)):,}\n".replace(",", "~")})

    # synthesis = {}
    # for name, filename, synthesis_dir in [("yosys_stat_base", "yosys_stat.json", "greyhound_v2_base/synthesis"), 
    #                                       ("yosys_stat_coprocessor", "yosys_stat.json", "greyhound_v2_coprocessor/synthesis")]:
    #     synthesis[name] = []

    #     for directory in ("results", "reference"):
    #         path = (Path.cwd() / directory / synthesis_dir / filename).resolve()

    #         if not path.is_file():
    #             continue

    #         with path.open("r", encoding="utf-8") as file:
    #             data = json.load(file)

    #         synthesis[name] = data
    #         break

    # def get_area(cell_dict):
    #     area = 0
    #     for cell_name, cell_attributes in cell_dict.items():
    #         area += cell_attributes["count"]*float(cell_attributes["area_per"])

    #     return area

    # base_spi_controller_area = get_area(synthesis["yosys_stat_base"]["spi_controller"])
    # coprocessor_spi_controller_area = get_area(synthesis["yosys_stat_coprocessor"]["spi_controller"])
    # base_soc_area = get_area(synthesis["yosys_stat_base"]["soc"])
    # coprocessor_soc_area = get_area(synthesis["yosys_stat_coprocessor"]["soc"])

    # text_values.append(f"\n"+r"\subsection{Yosys Synthesis}"+f"\n")
    # text_values.append({"Base SPI controller area": f"{base_spi_controller_area:.0f} \\micro\\meter\\squared\n"})
    # text_values.append({"Coprocessor SPI controller area": f"{coprocessor_spi_controller_area:.0f} \\micro\\meter\\squared\n"})
    # text_values.append({"SPI controller times": f"{coprocessor_spi_controller_area/base_spi_controller_area:.2f} \\times\n"})

    # text_values.append({"Base SoC area": f"{base_soc_area:.0f} \\micro\\meter\\squared\n"})
    # text_values.append({"Coprocessor SoC area": f"{coprocessor_soc_area:.0f} \\micro\\meter\\squared\n"})
    # text_values.append({"SoC area increase": f"{((coprocessor_soc_area/base_soc_area)-1)*1e2:.2f} \\%\n"})

    # s_real_soft = int(table3["rows"][1][0][1].replace("~", ""))
    # s_real_stand = int(table3["rows"][2][0][1].replace("~", ""))

    # d_avg_soft = 0
    # d_avg_stand = 0

    # for i in range(3):
    #     d_avg_soft += int(table3["rows"][1][1+i][1].replace("~", ""))
    #     d_avg_stand += int(table3["rows"][2][1+i][1].replace("~", ""))

    # text_values.append(f"\n"+r"\subsection{Relocation}"+f"\n")
    # text_values.append({"Relocation bitstreams software substitution": f"{calculate_relocation_bitstreams(18240, s_real_soft, d_avg_soft/3, 2)} \n"})
    # text_values.append({"Relocation bitstreams standalone": f"{calculate_relocation_bitstreams(18240, s_real_stand, d_avg_stand/3, 2)} \n"})

    # synthesis_final = {}
    # for name, filename, synthesis_dir in [("final_metric_base", "metrics.json", "greyhound_v2_base/synthesis"), 
    #                                       ("final_metric_coprocessor", "metrics.json", "greyhound_v2_coprocessor/synthesis")]:
    #     synthesis_final[name] = []

    #     for directory in ("results", "reference"):
    #         path = (Path.cwd() / directory / synthesis_dir / filename).resolve()

    #         if not path.is_file():
    #             continue

    #         with path.open("r", encoding="utf-8") as file:
    #             data = json.load(file)

    #         synthesis_final[name] = data
    #         break

    # def get_final_synth_area(final_synth_area):
    #     return final_synth_area["inv"] + final_synth_area["clk_gates"] + final_synth_area["sequential"] + final_synth_area["combinational"]

    # final_synth_area_base = get_final_synth_area(synthesis_final["final_metric_base"]["area"]["logic"])
    # final_synth_area_coprocessor = get_final_synth_area(synthesis_final["final_metric_coprocessor"]["area"]["logic"])

    # text_values.append(f"\n"+r"\subsection{Final Synthesis Area}"+f"\n")
    # text_values.append({"Final \"logic\" area base": f"{final_synth_area_base:.0f} \\micro\\meter\\squared\n"})
    # text_values.append({"Final \"logic\" area coprocessor": f"{final_synth_area_coprocessor:.0f} \\micro\\meter\\squared\n"})
    # text_values.append({"Final \"logic\" area increase": f"{((final_synth_area_coprocessor/final_synth_area_base)-1)*1e2:.2f} \\%\n"})

    # def get_final_synth_clk_area(final_synth_clk_area):
    #     return final_synth_clk_area["repair_buffer"] + final_synth_clk_area["clock_buffer"] + final_synth_clk_area["clock_inverter"]

    # final_synth_area_clk_base = get_final_synth_clk_area(synthesis_final["final_metric_base"]["area"]["cts"])
    # final_synth_area_clk_coprocessor = get_final_synth_clk_area(synthesis_final["final_metric_coprocessor"]["area"]["cts"])
    # final_synth_area_clk_base_as_logic = final_synth_area_clk_base / final_synth_area_base
    # final_synth_area_clk_coprocessor_as_logic = final_synth_area_clk_coprocessor / final_synth_area_coprocessor

    # text_values.append(f"\n"+r"\subsection{Final Synthesis Clock Tree Area}"+f"\n")
    # text_values.append({"Final \"clock tree\" area base": f"{final_synth_area_clk_base:.0f} \\micro\\meter\\squared\n"})
    # text_values.append({"Final \"clock tree\" area coprocessor": f"{final_synth_area_clk_coprocessor:.0f} \\micro\\meter\\squared\n"})
    # text_values.append({"Final \"clock tree\" area base in relation to logic area": f"{final_synth_area_clk_base_as_logic:.2f} \\times\n"})
    # text_values.append({"Final \"clock tree\" area coprocessor in relation to logic area": f"{final_synth_area_clk_coprocessor_as_logic:.2f} \\times\n"})

























    # def get_final_timing_frq(setup_slack):
    #     return 1/((20-setup_slack)*1e-3)

    # text_values.append(f"\n"+r"\subsection{Post STA Analysis}"+f"\n")
    # text_values.append({"Slow corner worst setup slack base": f"{synthesis_final["final_metric_base"]["timing"]["slow_corner"]["setup_slack"]:.2f} \\nano\\second\n"})
    # text_values.append({"Slow corner worst hold slack base": f"{synthesis_final["final_metric_base"]["timing"]["slow_corner"]["hold_slack"]*1e3:.2f} \\pico\\second\n"})
    # text_values.append({"Slow corner maximum operating frequency base": f"{get_final_timing_frq(synthesis_final["final_metric_base"]["timing"]["slow_corner"]["setup_slack"]):.2f} \\mega\\hertz\n"})
    # text_values.append({"Slow corner worst setup slack coprocessor": f"{synthesis_final["final_metric_coprocessor"]["timing"]["slow_corner"]["setup_slack"]:.2f} \\nano\\second\n"})
    # text_values.append({"Slow corner worst hold slack coprocessor": f"{synthesis_final["final_metric_coprocessor"]["timing"]["slow_corner"]["hold_slack"]*1e3:.2f} \\pico\\second\n"})
    # text_values.append({"Slow corner maximum operating frequency coprocessor": f"{get_final_timing_frq(synthesis_final["final_metric_coprocessor"]["timing"]["slow_corner"]["setup_slack"]):.2f} \\mega\\hertz\n"})
    # text_values.append(f"\n")
    # text_values.append({"Typical corner worst setup slack base": f"{synthesis_final["final_metric_base"]["timing"]["typ_corner"]["setup_slack"]:.2f} \\nano\\second\n"})
    # text_values.append({"Typical corner worst hold slack base": f"{synthesis_final["final_metric_base"]["timing"]["typ_corner"]["hold_slack"]*1e3:.2f} \\pico\\second\n"})
    # text_values.append({"Typical corner maximum operating frequency base": f"{get_final_timing_frq(synthesis_final["final_metric_base"]["timing"]["typ_corner"]["setup_slack"]):.2f} \\mega\\hertz\n"})
    # text_values.append({"Typical corner worst setup slack coprocessor": f"{synthesis_final["final_metric_coprocessor"]["timing"]["typ_corner"]["setup_slack"]:.2f} \\nano\\second\n"})
    # text_values.append({"Typical corner worst hold slack coprocessor": f"{synthesis_final["final_metric_coprocessor"]["timing"]["typ_corner"]["hold_slack"]*1e3:.2f} \\pico\\second\n"})
    # text_values.append({"Typical corner maximum operating frequency coprocessor": f"{get_final_timing_frq(synthesis_final["final_metric_coprocessor"]["timing"]["typ_corner"]["setup_slack"]):.2f} \\mega\\hertz\n"})
    # text_values.append(f"\n")
    # text_values.append({"Fast corner worst setup slack base": f"{synthesis_final["final_metric_base"]["timing"]["fast_corner"]["setup_slack"]:.2f} \\nano\\second\n"})
    # text_values.append({"Fast corner worst hold slack base": f"{synthesis_final["final_metric_base"]["timing"]["fast_corner"]["hold_slack"]*1e3:.2f} \\pico\\second\n"})
    # text_values.append({"Fast corner maximum operating frequency base": f"{get_final_timing_frq(synthesis_final["final_metric_base"]["timing"]["fast_corner"]["setup_slack"]):.2f} \\mega\\hertz\n"})
    # text_values.append({"Fast corner worst setup slack coprocessor": f"{synthesis_final["final_metric_coprocessor"]["timing"]["fast_corner"]["setup_slack"]:.2f} \\nano\\second\n"})
    # text_values.append({"Fast corner worst hold slack coprocessor": f"{synthesis_final["final_metric_coprocessor"]["timing"]["fast_corner"]["hold_slack"]*1e3:.2f} \\pico\\second\n"})
    # text_values.append({"Fast corner maximum operating frequency coprocessor": f"{get_final_timing_frq(synthesis_final["final_metric_coprocessor"]["timing"]["fast_corner"]["setup_slack"]):.2f} \\mega\\hertz\n"})

    # with Path("results/text_values.tex").open("w", encoding="utf-8", newline="\n") as file:
    #     file.write(r"% Generated by scripts/recreate_result_values.py --tables; do not edit."+f"\n")
    #     for text_line in text_values:
    #         if isinstance(text_line, dict):
    #             for text_var, text_value in text_line.items():
    #                 file.write(f"{text_var} = {text_value}")
    #         else:
    #             file.write(text_line)


def recreate_manifest(file_paths: list[str]):
    with open("MANIFEST.sha256", "w", encoding="utf-8") as manifest:
        for file_path in sorted(file_paths):
            path = Path(file_path)

            if path.resolve() == Path("MANIFEST.sha256").resolve():
                continue

            digest = hashlib.sha256()
            with path.open("rb") as f:
                for chunk in iter(lambda: f.read(8196), b""):
                    digest.update(chunk)

            manifest.write(f"{digest.hexdigest()}  {path.as_posix()}\n")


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
    arg_parser = argparse.ArgumentParser(description="Recreate values and tables from paper.")
    arg_parser.add_argument("--manifest", action="store_true", help="Recreate manifest with current files.")
    arg_parser.add_argument("--tables", action="store_true", help="Recreate LaTeX tables only.")
    arg_parser.add_argument("files", nargs="*", help="Git tracket files.")

    args = arg_parser.parse_args()

    if args.manifest and args.files:
        recreate_manifest(args.files)

    if args.tables:
        recreate_figures()
