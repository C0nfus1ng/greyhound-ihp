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

    def get_table_label(index, standalone, table_labels):
        if standalone:
            bitstream = standalone_order[index]
            candidates = table_labels[2]
            suffix = " standalone"
        else:
            bitstream = flash_image_order[index]

            if bitstream == "static-full":
                return "Static-Full"
            if bitstream == "static":
                return "Static"

            candidates = table_labels[0] + table_labels[1] if len(table_labels) > 1 else table_labels[0]
            suffix = ""

        prefix = bitstream.split("-")[0].casefold()

        for row in candidates:
            if prefix in row[0].casefold():
                return row[0] + suffix

        return "IGNORE"

    def get_upload_times(waveforms, busy_wave, table_labels):
        upload_durations = {}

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
                        label = get_table_label(upload_index, standalone, table_labels)
                        duration = end_time - start_time

                        if label != "IGNORE":
                            upload_durations.setdefault(label, []).append(duration)

                        upload_index += 1
                        start_time = None

                previous_value = current_value

        return {label: sum(durations) / len(durations) for label, durations in upload_durations.items()}

    def find_matching_row(rows, bitstream_name):
        for row in rows:
            prefix = row[0].split()[0].casefold()

            if prefix in bitstream_name.casefold():
                return row

        return None

    def append_data_table3(row, bitstream, upload_times, standalone):
        label = row[0]
        is_static = "Static" in label

        size = f"{int(bitstream['size']):,}".replace(",", "~")
        frames = "---" if is_static else str(bitstream["frames"])
        columns = "---" if is_static else str(bitstream["column_headers"])

        upload_label = label + " standalone" if standalone else label
        upload_time = upload_times[upload_label]

        upload_seconds = f"{upload_time / 1e9:.3f}"

        if is_static:
            overhead_percentage = "---"
        else:
            overhead = calculate_overhead_share(int(bitstream["column_headers"]), int(bitstream["frames"]))
            overhead_percentage = f"{overhead / (upload_time / 1e3) * 1e2:.2f}"

        row.extend([size, frames, columns, upload_seconds, overhead_percentage])

    def populate_table3(bitstreams, upload_times):
        groups = (("custom_instr/", table3["rows"][0], False), ("custom_instr_2slot/", table3["rows"][1], False), ("standalone/", table3["rows"][2], True))

        for bitstream in bitstreams:
            name = bitstream["name"]

            for directory, rows, standalone in groups:
                if directory in name:
                    row = find_matching_row(rows, name)

                    if row is not None:
                        append_data_table3(row, bitstream, upload_times, standalone)

                    break

    def write_table3():
        with Path("results/table3.tex").open("w", encoding="utf-8", newline="\n") as file:
            file.write(r"% Generated by scripts/recreate_result_values.py --tables; do not edit."+f"\n"+
                       r"\begin{table}[tb]"+f"\n"+
                       r"  \caption{Utilized bitstream sizes and relocation overhead.}"+f"\n"+
                       r"  \label{tab:upload_bitstream}"+f"\n"+
                       r"  \centering"+f"\n"+
                       r"  \begin{tabular}{lrrrrr}"+f"\n"+
                       r"    \toprule  \shortstack{Bitstream \ac{HDL}\\\phantom{()}} & \shortstack{Size\\(Bytes)} & \shortstack{Frames\\\phantom{()}} & \shortstack{Relocation\\column headers} & \shortstack{Upload time\\(ms)} & \shortstack{Overhead share of\\total upload time (\%)}\\"+f"\n")

            for group in table3["rows"]:
                file.write(r"    \midrule"+f"\n")
                for row in group:
                    file.write(r"    "+r" & ".join(row)+r" \\"+f"\n")

            file.write(r"    \bottomrule"+f"\n"+r"  \end{tabular}"+f"\n"+r"\end{table}"+f"\n")

    # Load the simulation data
    data = load_json_results()

    # Get upload time
    waveforms = [(waveform, standalone) for key, standalone in (("trigger_slots", True),("flash_image", False)) for waveform in data[key]]
    upload_times = get_upload_times(waveforms, table3["waveform_names"]["busy"], table3["rows"])

    # Build Table3
    populate_table3(data["bitstream_info"], upload_times)

    # Write Table3
    write_table3()

    def get_software_times(waveforms, extract_wave, table_labels):
        busy_wave = None
        instr_wave = None

        for waveform in waveforms:
            if waveform["name"] == extract_wave["busy"]:
                busy_wave = waveform["values"]
            elif waveform["name"] == extract_wave["instr_addr"]:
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
                        return (timestamp, get_table_label(upload_index, False, table_labels))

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
                    select[label].append({"subst": timestamp-exception_start, "reconf_over":trigger_reconf-exception_start})
                else:
                    select[label] = [{"subst": timestamp-exception_start, "reconf_over":trigger_reconf-exception_start}]

                # hit next orig instr
                exception_start = 0
                trigger_reconf = 0
                exception_mret = 0
                label = "IGNORE"

        select_return = {}
        for label, times in select.items():
            subst_time = 0
            reconf_over_time = 0
            
            for time in times:
                subst_time += time["subst"]
                reconf_over_time += time["reconf_over"]

            select_return[label] = {"subst": subst_time/len(times), "reconf_over": reconf_over_time/len(times)}

        return select_return

    def populate_table4(software_times, upload_times):
        for name, entry in software_times.items():
            soft_fallback_time = f"{entry["subst"]/1e6:.2f}"
            slowdown = f"{round(entry["subst"]/60e3):,}".replace(",", "~")
            upload_overhead = f"{(entry["reconf_over"]/upload_times[name]) * 1e2:.2f}"

            row = find_matching_row(table4["rows"][0], name)
            row.extend([soft_fallback_time, slowdown, upload_overhead])

    def write_table4():
        with Path("results/table4.tex").open("w", encoding="utf-8", newline="\n") as file:
            file.write(r"% Generated by scripts/recreate_result_values.py --tables; do not edit."+f"\n"+
                       r"\begin{table}[tb]"+f"\n"+
                       r"\caption{Software substitution overhead.}"+f"\n"+
                       r"\label{tab:soft_subst}"+f"\n"+
                       r"\centering"+f"\n"+
                       r"\begin{tabular}{lrrr}"+f"\n"+
                       r"    \toprule \shortstack{Bitstream \ac{HDL}\\\phantom{()}} & \shortstack{Software fallback\\time ($\mu$s)} & \shortstack{Slowdown\\($\times$)} & \shortstack{Exception-triggered\\upload overhead (\%)} \\"+f"\n")
            
            for group in table4["rows"]:
                file.write(r"    \midrule"+f"\n")
                for row in group:
                    file.write(r"    "+r" & ".join(row)+r" \\"+f"\n")
            
            file.write(r"    \bottomrule"+f"\n"+r"  \end{tabular}"+f"\n"+r"\end{table}"+f"\n")

    # Get software substitution times
    software_times = get_software_times(data["flash_image"], table4["waveform_names"], table4["rows"])

    # Build Table4
    populate_table4(software_times, upload_times)

    # Write Table4
    write_table4()

    # Create text values
    text_values = []
    reconf_overhead = []
    slowdown = []
    reloc_overhead = []

    for name, entry in software_times.items():
        reconf_overhead.append((entry["reconf_over"]/upload_times[name]) * 1e2)
        slowdown.append(entry["subst"]/60e3)

    for group in table3["rows"]:
        for row in group:
            if row[5] != "---" and float(row[5]) > 0.5:
                reloc_overhead.append(float(row[5]))

    text_values.append(r"\section{Referenced Values}"+f"\n")
    text_values.append({"Average Relocation Overhead": f"{(sum(reloc_overhead)/len(reloc_overhead)):.2f} \\%\n"})
    text_values.append({"Average Upload Overhead": f"{(sum(reconf_overhead)/len(reconf_overhead)):.2f} \\%\n"})
    text_values.append({"Average Slowdown": f"{round(sum(slowdown)/len(slowdown)):,}\n".replace(",", "~")})

    synthesis = {}
    for name, filename, synthesis_dir in [("yosys_stat_base", "yosys_stat.json", "greyhound_v2_base/synthesis"), 
                                          ("yosys_stat_coprocessor", "yosys_stat.json", "greyhound_v2_coprocessor/synthesis")]:
        synthesis[name] = []

        for directory in ("results", "reference"):
            path = (Path.cwd() / directory / synthesis_dir / filename).resolve()

            if not path.is_file():
                continue

            with path.open("r", encoding="utf-8") as file:
                data = json.load(file)

            synthesis[name] = data
            break

    def get_area(cell_dict):
        area = 0
        for cell_name, cell_attributes in cell_dict.items():
            area += cell_attributes["count"]*float(cell_attributes["area_per"])

        return area

    base_spi_controller_area = get_area(synthesis["yosys_stat_base"]["spi_controller"])
    coprocessor_spi_controller_area = get_area(synthesis["yosys_stat_coprocessor"]["spi_controller"])
    base_soc_area = get_area(synthesis["yosys_stat_base"]["soc"])
    coprocessor_soc_area = get_area(synthesis["yosys_stat_coprocessor"]["soc"])

    text_values.append(f"\n"+r"\subsection{Yosys Synthesis}"+f"\n")
    text_values.append({"Base SPI controller area": f"{base_spi_controller_area:.0f} \\micro\\meter\\squared\n"})
    text_values.append({"Coprocessor SPI controller area": f"{coprocessor_spi_controller_area:.0f} \\micro\\meter\\squared\n"})
    text_values.append({"SPI controller times": f"{coprocessor_spi_controller_area/base_spi_controller_area:.2f} \\times\n"})

    text_values.append({"Base SoC area": f"{base_soc_area:.0f} \\micro\\meter\\squared\n"})
    text_values.append({"Coprocessor SoC area": f"{coprocessor_soc_area:.0f} \\micro\\meter\\squared\n"})
    text_values.append({"SoC area increase": f"{((coprocessor_soc_area/base_soc_area)-1)*1e2:.2f} \\%\n"})

    s_real_soft = int(table3["rows"][1][0][1].replace("~", ""))
    s_real_stand = int(table3["rows"][2][0][1].replace("~", ""))

    d_avg_soft = 0
    d_avg_stand = 0

    for i in range(3):
        d_avg_soft += int(table3["rows"][1][1+i][1].replace("~", ""))
        d_avg_stand += int(table3["rows"][2][1+i][1].replace("~", ""))

    text_values.append(f"\n"+r"\subsection{Relocation}"+f"\n")
    text_values.append({"Relocation bitstreams software substitution": f"{calculate_relocation_bitstreams(18240, s_real_soft, d_avg_soft/3, 2)} \n"})
    text_values.append({"Relocation bitstreams standalone": f"{calculate_relocation_bitstreams(18240, s_real_stand, d_avg_stand/3, 2)} \n"})

    synthesis_final = {}
    for name, filename, synthesis_dir in [("final_metric_base", "metrics.json", "greyhound_v2_base/synthesis"), 
                                          ("final_metric_coprocessor", "metrics.json", "greyhound_v2_coprocessor/synthesis")]:
        synthesis_final[name] = []

        for directory in ("results", "reference"):
            path = (Path.cwd() / directory / synthesis_dir / filename).resolve()

            if not path.is_file():
                continue

            with path.open("r", encoding="utf-8") as file:
                data = json.load(file)

            synthesis_final[name] = data
            break

    def get_final_synth_area(final_synth_area):
        return final_synth_area["inv"] + final_synth_area["clk_gates"] + final_synth_area["sequential"] + final_synth_area["combinational"]

    final_synth_area_base = get_final_synth_area(synthesis_final["final_metric_base"]["area"]["logic"])
    final_synth_area_coprocessor = get_final_synth_area(synthesis_final["final_metric_coprocessor"]["area"]["logic"])

    text_values.append(f"\n"+r"\subsection{Final Synthesis Area}"+f"\n")
    text_values.append({"Final \"logic\" area base": f"{final_synth_area_base:.0f} \\micro\\meter\\squared\n"})
    text_values.append({"Final \"logic\" area coprocessor": f"{final_synth_area_coprocessor:.0f} \\micro\\meter\\squared\n"})
    text_values.append({"Final \"logic\" area increase": f"{((final_synth_area_coprocessor/final_synth_area_base)-1)*1e2:.2f} \\%\n"})

    def get_final_synth_clk_area(final_synth_clk_area):
        return final_synth_clk_area["repair_buffer"] + final_synth_clk_area["clock_buffer"] + final_synth_clk_area["clock_inverter"]

    final_synth_area_clk_base = get_final_synth_clk_area(synthesis_final["final_metric_base"]["area"]["cts"])
    final_synth_area_clk_coprocessor = get_final_synth_clk_area(synthesis_final["final_metric_coprocessor"]["area"]["cts"])
    final_synth_area_clk_base_as_logic = final_synth_area_clk_base / final_synth_area_base
    final_synth_area_clk_coprocessor_as_logic = final_synth_area_clk_coprocessor / final_synth_area_coprocessor

    text_values.append(f"\n"+r"\subsection{Final Synthesis Clock Tree Area}"+f"\n")
    text_values.append({"Final \"clock tree\" area base": f"{final_synth_area_clk_base:.0f} \\micro\\meter\\squared\n"})
    text_values.append({"Final \"clock tree\" area coprocessor": f"{final_synth_area_clk_coprocessor:.0f} \\micro\\meter\\squared\n"})
    text_values.append({"Final \"clock tree\" area base in relation to logic area": f"{final_synth_area_clk_base_as_logic:.2f} \\times\n"})
    text_values.append({"Final \"clock tree\" area coprocessor in relation to logic area": f"{final_synth_area_clk_coprocessor_as_logic:.2f} \\times\n"})

    def get_final_timing_frq(setup_slack):
        return 1/((20-setup_slack)*1e-3)

    text_values.append(f"\n"+r"\subsection{Post STA Analysis}"+f"\n")
    text_values.append({"Slow corner worst setup slack base": f"{synthesis_final["final_metric_base"]["timing"]["slow_corner"]["setup_slack"]:.2f} \\nano\\second\n"})
    text_values.append({"Slow corner worst hold slack base": f"{synthesis_final["final_metric_base"]["timing"]["slow_corner"]["hold_slack"]*1e3:.2f} \\pico\\second\n"})
    text_values.append({"Slow corner maximum operating frequency base": f"{get_final_timing_frq(synthesis_final["final_metric_base"]["timing"]["slow_corner"]["setup_slack"]):.2f} \\mega\\hertz\n"})
    text_values.append({"Slow corner worst setup slack coprocessor": f"{synthesis_final["final_metric_coprocessor"]["timing"]["slow_corner"]["setup_slack"]:.2f} \\nano\\second\n"})
    text_values.append({"Slow corner worst hold slack coprocessor": f"{synthesis_final["final_metric_coprocessor"]["timing"]["slow_corner"]["hold_slack"]*1e3:.2f} \\pico\\second\n"})
    text_values.append({"Slow corner maximum operating frequency coprocessor": f"{get_final_timing_frq(synthesis_final["final_metric_coprocessor"]["timing"]["slow_corner"]["setup_slack"]):.2f} \\mega\\hertz\n"})
    text_values.append(f"\n")
    text_values.append({"Typical corner worst setup slack base": f"{synthesis_final["final_metric_base"]["timing"]["typ_corner"]["setup_slack"]:.2f} \\nano\\second\n"})
    text_values.append({"Typical corner worst hold slack base": f"{synthesis_final["final_metric_base"]["timing"]["typ_corner"]["hold_slack"]*1e3:.2f} \\pico\\second\n"})
    text_values.append({"Typical corner maximum operating frequency base": f"{get_final_timing_frq(synthesis_final["final_metric_base"]["timing"]["typ_corner"]["setup_slack"]):.2f} \\mega\\hertz\n"})
    text_values.append({"Typical corner worst setup slack coprocessor": f"{synthesis_final["final_metric_coprocessor"]["timing"]["typ_corner"]["setup_slack"]:.2f} \\nano\\second\n"})
    text_values.append({"Typical corner worst hold slack coprocessor": f"{synthesis_final["final_metric_coprocessor"]["timing"]["typ_corner"]["hold_slack"]*1e3:.2f} \\pico\\second\n"})
    text_values.append({"Typical corner maximum operating frequency coprocessor": f"{get_final_timing_frq(synthesis_final["final_metric_coprocessor"]["timing"]["typ_corner"]["setup_slack"]):.2f} \\mega\\hertz\n"})
    text_values.append(f"\n")
    text_values.append({"Fast corner worst setup slack base": f"{synthesis_final["final_metric_base"]["timing"]["fast_corner"]["setup_slack"]:.2f} \\nano\\second\n"})
    text_values.append({"Fast corner worst hold slack base": f"{synthesis_final["final_metric_base"]["timing"]["fast_corner"]["hold_slack"]*1e3:.2f} \\pico\\second\n"})
    text_values.append({"Fast corner maximum operating frequency base": f"{get_final_timing_frq(synthesis_final["final_metric_base"]["timing"]["fast_corner"]["setup_slack"]):.2f} \\mega\\hertz\n"})
    text_values.append({"Fast corner worst setup slack coprocessor": f"{synthesis_final["final_metric_coprocessor"]["timing"]["fast_corner"]["setup_slack"]:.2f} \\nano\\second\n"})
    text_values.append({"Fast corner worst hold slack coprocessor": f"{synthesis_final["final_metric_coprocessor"]["timing"]["fast_corner"]["hold_slack"]*1e3:.2f} \\pico\\second\n"})
    text_values.append({"Fast corner maximum operating frequency coprocessor": f"{get_final_timing_frq(synthesis_final["final_metric_coprocessor"]["timing"]["fast_corner"]["setup_slack"]):.2f} \\mega\\hertz\n"})

    with Path("results/text_values.tex").open("w", encoding="utf-8", newline="\n") as file:
        file.write(r"% Generated by scripts/recreate_result_values.py --tables; do not edit."+f"\n")
        for text_line in text_values:
            if isinstance(text_line, dict):
                for text_var, text_value in text_line.items():
                    file.write(f"{text_var} = {text_value}")
            else:
                file.write(text_line)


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
