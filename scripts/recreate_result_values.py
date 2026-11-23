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


def recreate_figures():
    config_path = Path("reference/recreate_result_values_config.json")

    with config_path.open("r", encoding="utf-8") as file:
        config = json.load(file)

    json_files = config["json_files"]
    standalone_order = config["standalone_order"]
    flash_image_order = config["flash_image_order"]
    table3 = config["table3"]
    table4 = config["table4"]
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

        return full_throughput["controller"]

    controller_throughput = create_table6_5()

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

    create_figure6_7()

    def create_table6_8():
        orig_bitstreams = {}
        for bitstream in data["bitstream_info"]:
            bitstream_name = Path(bitstream["name"]).name.split("-")[0]
            if bitstream_name in ["all_zeros", "all_ones", "counter", "passthrough", "sram", "peripheral", "peripheral_sram", "custom_instruction", "custom_instruction_and_peripheral", "trigger_irq", "trigger_slot0", "trigger_slot1", "serv", "fazyrv"]:
                orig_bitstreams[bitstream_name] = [bitstream["size"], bitstream["size"]/bitstream["full_size"], calculate_upload_time(bitstream["size"], controller_throughput)]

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
                        r"\def\upTimeAllZeros{"+f"{orig_bitstreams["all_zeros"][2]*1e6:.2f}"+r"}"+f"\n"+
                        r"\def\upTimeAllOnes{"+f"{orig_bitstreams["all_ones"][2]*1e6:.2f}"+r"}"+f"\n"+
                        r"\def\upTimeCounter{"+f"{orig_bitstreams["counter"][2]*1e6:.2f}"+r"}"+f"\n"+
                        r"\def\upTimePassthrough{"+f"{orig_bitstreams["passthrough"][2]*1e6:.2f}"+r"}"+f"\n"+
                        r"\def\upTimeSRAM{"+f"{orig_bitstreams["sram"][2]*1e6:.2f}"+r"}"+f"\n"+
                        r"\def\upTimePeripheral{"+f"{orig_bitstreams["peripheral"][2]*1e6:.2f}"+r"}"+f"\n"+
                        r"\def\upTimePeripheralSRAM{"+f"{orig_bitstreams["peripheral_sram"][2]*1e6:.2f}"+r"}"+f"\n"+
                        r"\def\upTimeXIF{"+f"{orig_bitstreams["custom_instruction"][2]*1e6:.2f}"+r"}"+f"\n"+
                        r"\def\upTimeXIFPeriph{"+f"{orig_bitstreams["custom_instruction_and_peripheral"][2]*1e6:.2f}"+r"}"+f"\n"+
                        r"\def\upTimeTriggerIRQ{"+f"{orig_bitstreams["trigger_irq"][2]*1e6:.2f}"+r"}"+f"\n"+
                        r"\def\upTimeTriggerSlotA{"+f"{orig_bitstreams["trigger_slot0"][2]*1e6:.2f}"+r"}"+f"\n"+
                        r"\def\upTimeTriggerSlotB{"+f"{orig_bitstreams["trigger_slot1"][2]*1e6:.2f}"+r"}"+f"\n"+
                        r"\def\upTimeSERV{"+f"{orig_bitstreams["serv"][2]*1e6:.2f}"+r"}"+f"\n"
                        r"\def\upTimeFazyRV{"+f"{orig_bitstreams["fazyrv"][2]*1e6:.2f}"+r"}"+f"\n")

    create_table6_8()

    def create_table6_9():        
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
                dprr_bitstreams[listing+bitstream_name] = [bitstream["full_size"], bitstream["size"], bitstream["size"]/bitstream["full_size"], calculate_upload_time(bitstream["size"], controller_throughput, bitstream["column_headers"], bitstream["frames"], static_rel_pos=StaticRelPos.BELOW if ("Slot3" in bitstream_name or "Slot1_2" in bitstream_name) else StaticRelPos.NEITHER)]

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
                        r"\def\upTimeStaticA{"              + f"{dprr_bitstreams["4.5 Static-Static.bit"][3]*1e6:.2f}"+r"}"+f"\n"+
                        r"\def\upTimeDirectOut{"            + f"{dprr_bitstreams["4.5 Slot1-DirectOut.bit"][3]*1e6:.2f}"+r"}"+f"\n"+
                        r"\def\upTimeGraycode{"             + f"{dprr_bitstreams["4.5 Slot1-Graycode.bit"][3]*1e6:.2f}"+r"}"+f"\n"+
                        r"\def\upTimeLeftShift{"            + f"{dprr_bitstreams["4.5 Slot2-LeftShift.bit"][3]*1e6:.2f}"+r"}"+f"\n"+
                        r"\def\upTimeRightShift{"           + f"{dprr_bitstreams["4.5 Slot2-RightShift.bit"][3]*1e6:.2f}"+r"}"+f"\n"+
                        r"\def\upTimeCrossover{"            + f"{dprr_bitstreams["4.5 Slot3-Crossover.bit"][3]*1e6:.2f}"+r"}"+f"\n"+
                        r"\def\upTimeStraightThrough{"      + f"{dprr_bitstreams["4.5 Slot3-StraightThrough.bit"][3]*1e6:.2f}"+r"}"+f"\n"+
                        r"\def\upTimeStaticB{"              + f"{dprr_bitstreams["4.7 Static-Static.bit"][3]*1e6:.2f}"+r"}"+f"\n"+
                        r"\def\upTimeCombineA{"             + f"{dprr_bitstreams["4.7 Slot1_2-Combine.bit"][3]*1e6:.2f}"+r"}"+f"\n"+
                        r"\def\upTimeFunctionA{"            + f"{dprr_bitstreams["4.7 Slot1_2-Function.bit"][3]*1e6:.2f}"+r"}"+f"\n"+
                        r"\def\upTimeInterleaveA{"          + f"{dprr_bitstreams["4.7 Slot1_2-Interleave.bit"][3]*1e6:.2f}"+r"}"+f"\n"+
                        r"\def\upTimeStaticC{"              + f"{dprr_bitstreams["6.3 Static-Static.hex"][3]*1e6:.2f}"+r"}"+f"\n"+
                        r"\def\upTimeCombineB{"             + f"{dprr_bitstreams["6.3 Slot1_2-Combine.hex"][3]*1e6:.2f}"+r"}"+f"\n"+
                        r"\def\upTimeFunctionB{"            + f"{dprr_bitstreams["6.3 Slot1_2-Function.hex"][3]*1e6:.2f}"+r"}"+f"\n"+
                        r"\def\upTimeInterleaveB{"          + f"{dprr_bitstreams["6.3 Slot1_2-Interleave.hex"][3]*1e6:.2f}"+r"}"+f"\n")

    create_table6_9()

    def create_table6_10():
        return

    create_table6_10()

    # def get_table_label(index, standalone, table_labels):
    #     if standalone:
    #         bitstream = standalone_order[index]
    #         candidates = table_labels[2]
    #         suffix = " standalone"
    #     else:
    #         bitstream = flash_image_order[index]

    #         if bitstream == "static-full":
    #             return "Static-Full"
    #         if bitstream == "static":
    #             return "Static"

    #         candidates = table_labels[0] + table_labels[1] if len(table_labels) > 1 else table_labels[0]
    #         suffix = ""

    #     prefix = bitstream.split("-")[0].casefold()

    #     for row in candidates:
    #         if prefix in row[0].casefold():
    #             return row[0] + suffix

    #     return "IGNORE"

    # def find_matching_row(rows, bitstream_name):
    #     for row in rows:
    #         prefix = row[0].split()[0].casefold()

    #         if prefix in bitstream_name.casefold():
    #             return row

    #     return None

    # def append_data_table3(row, bitstream, upload_times, standalone):
    #     label = row[0]
    #     is_static = "Static" in label

    #     size = f"{int(bitstream['size']):,}".replace(",", "~")
    #     frames = "---" if is_static else str(bitstream["frames"])
    #     columns = "---" if is_static else str(bitstream["column_headers"])

    #     upload_label = label + " standalone" if standalone else label
    #     upload_time = upload_times[upload_label]

    #     upload_seconds = f"{upload_time / 1e9:.3f}"

    #     if is_static:
    #         overhead_percentage = "---"
    #     else:
    #         overhead = calculate_overhead_share(int(bitstream["column_headers"]), int(bitstream["frames"]))
    #         overhead_percentage = f"{overhead / (upload_time / 1e3) * 1e2:.2f}"

    #     row.extend([size, frames, columns, upload_seconds, overhead_percentage])

    # def populate_table3(bitstreams, upload_times):
    #     groups = (("custom_instr/", table3["rows"][0], False), ("custom_instr_2slot/", table3["rows"][1], False), ("standalone/", table3["rows"][2], True))

    #     for bitstream in bitstreams:
    #         name = bitstream["name"]

    #         for directory, rows, standalone in groups:
    #             if directory in name:
    #                 row = find_matching_row(rows, name)

    #                 if row is not None:
    #                     append_data_table3(row, bitstream, upload_times, standalone)

    #                 break

    # def write_table3():
    #     with Path("results/table3.tex").open("w", encoding="utf-8", newline="\n") as file:
    #         file.write(r"% Generated by scripts/recreate_result_values.py --tables; do not edit."+f"\n"+
    #                    r"\begin{table}[tb]"+f"\n"+
    #                    r"  \caption{Utilized bitstream sizes and relocation overhead.}"+f"\n"+
    #                    r"  \label{tab:upload_bitstream}"+f"\n"+
    #                    r"  \centering"+f"\n"+
    #                    r"  \begin{tabular}{lrrrrr}"+f"\n"+
    #                    r"    \toprule  \shortstack{Bitstream \ac{HDL}\\\phantom{()}} & \shortstack{Size\\(Bytes)} & \shortstack{Frames\\\phantom{()}} & \shortstack{Relocation\\column headers} & \shortstack{Upload time\\(ms)} & \shortstack{Overhead share of\\total upload time (\%)}\\"+f"\n")

    #         for group in table3["rows"]:
    #             file.write(r"    \midrule"+f"\n")
    #             for row in group:
    #                 file.write(r"    "+r" & ".join(row)+r" \\"+f"\n")

    #         file.write(r"    \bottomrule"+f"\n"+r"  \end{tabular}"+f"\n"+r"\end{table}"+f"\n")


    # # Get upload time
    # waveforms = [(waveform, standalone) for key, standalone in (("trigger_slots", True),("flash_image", False)) for waveform in data[key]]
    # _, upload_times = get_upload_times(waveforms, table3["waveform_names"]["busy"], table3["rows"], get_table_label)























    # # Build Table3
    # populate_table3(data["bitstream_info"], upload_times)

    # # Write Table3
    # write_table3()

    # def get_software_times(waveforms, extract_wave, table_labels):
    #     busy_wave = None
    #     instr_wave = None

    #     for waveform in waveforms:
    #         if waveform["name"] == extract_wave["busy"]:
    #             busy_wave = waveform["values"]
    #         elif waveform["name"] == extract_wave["instr_addr"]:
    #             instr_wave = waveform["values"]

    #     exception_start = 0
    #     trigger_reconf = 0
    #     exception_mret = 0
    #     label = "IGNORE"
    #     select = {}

    #     def get_busy_timestamp(exception_timestamp):
    #         previous_value = -1
    #         upload_index = 0
    #         for timestamp, value_bit in busy_wave:
    #             current_value = int(value_bit)

    #             if current_value == 1 and previous_value == 0:
    #                 if timestamp > exception_timestamp:
    #                     return (timestamp, get_table_label(upload_index, False, table_labels))

    #                 upload_index += 1

    #             previous_value = current_value
            
    #         return (-1, "IGNORE")

    #     for timestamp, value_bit in instr_wave:        
    #         value = int(value_bit, 2)
    #         if value == 0: # Software exception
    #             exception_start = timestamp
    #             (trigger_reconf, label) = get_busy_timestamp(timestamp)
    #             exception_mret = 0

    #         if value == 0x120b0:
    #             exception_mret = timestamp

    #         if exception_mret > trigger_reconf and exception_start > 0 and trigger_reconf > 0 and label != "IGNORE" and "Static" not in label:
    #             if label in select.keys():
    #                 select[label].append({"subst": timestamp-exception_start, "reconf_over":trigger_reconf-exception_start})
    #             else:
    #                 select[label] = [{"subst": timestamp-exception_start, "reconf_over":trigger_reconf-exception_start}]

    #             # hit next orig instr
    #             exception_start = 0
    #             trigger_reconf = 0
    #             exception_mret = 0
    #             label = "IGNORE"

    #     select_return = {}
    #     for label, times in select.items():
    #         subst_time = 0
    #         reconf_over_time = 0
            
    #         for time in times:
    #             subst_time += time["subst"]
    #             reconf_over_time += time["reconf_over"]

    #         select_return[label] = {"subst": subst_time/len(times), "reconf_over": reconf_over_time/len(times)}

    #     return select_return

    # def populate_table4(software_times, upload_times):
    #     for name, entry in software_times.items():
    #         soft_fallback_time = f"{entry["subst"]/1e6:.2f}"
    #         slowdown = f"{round(entry["subst"]/60e3):,}".replace(",", "~")
    #         upload_overhead = f"{(entry["reconf_over"]/upload_times[name]) * 1e2:.2f}"

    #         row = find_matching_row(table4["rows"][0], name)
    #         row.extend([soft_fallback_time, slowdown, upload_overhead])

    # def write_table4():
    #     with Path("results/table4.tex").open("w", encoding="utf-8", newline="\n") as file:
    #         file.write(r"% Generated by scripts/recreate_result_values.py --tables; do not edit."+f"\n"+
    #                    r"\begin{table}[tb]"+f"\n"+
    #                    r"\caption{Software substitution overhead.}"+f"\n"+
    #                    r"\label{tab:soft_subst}"+f"\n"+
    #                    r"\centering"+f"\n"+
    #                    r"\begin{tabular}{lrrr}"+f"\n"+
    #                    r"    \toprule \shortstack{Bitstream \ac{HDL}\\\phantom{()}} & \shortstack{Software fallback\\time ($\mu$s)} & \shortstack{Slowdown\\($\times$)} & \shortstack{Exception-triggered\\upload overhead (\%)} \\"+f"\n")
            
    #         for group in table4["rows"]:
    #             file.write(r"    \midrule"+f"\n")
    #             for row in group:
    #                 file.write(r"    "+r" & ".join(row)+r" \\"+f"\n")
            
    #         file.write(r"    \bottomrule"+f"\n"+r"  \end{tabular}"+f"\n"+r"\end{table}"+f"\n")

    # # Get software substitution times
    # software_times = get_software_times(data["flash_image"], table4["waveform_names"], table4["rows"])

    # # Build Table4
    # populate_table4(software_times, upload_times)

    # # Write Table4
    # write_table4()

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
