#!/usr/bin/env bash
# Build the sources (Greyhound simulation/synthesis, Firmware/Fabric Bitstreams) for testcase evaluation.
#
#   bash scripts/build_sources.sh                     # Default create supporting resources (Firmware/Fabric Bitstreams,compiled simulation sources)
#   bash scripts/build_sources.sh --sim               # Run simulation to update and reverify general results (RTL only) ~1h, > 8GB RAM
#   bash scripts/build_sources.sh --sim-full          # Run simulation to update and reverify all result (includes software substitution and running GL sims) results ~2d, > 8GB RAM
#   bash scripts/build_sources.sh --synth             # Run synthesis to update and reverify results ~2h
#   bash scripts/build_sources.sh --verify            # Verify results against build sources (Only if sources were created, otherwise only check hash for integrity)
#   bash scripts/build_sources.sh --verify-only       # Verify results integrity against hash
#   bash scripts/build_sources.sh --verify-integrity  # Verify file integrity against hashes
#   bash scripts/build_sources.sh --extract-only      # Extract results only
#   bash scripts/build_sources.sh --manifest          # Create MANIFEST.sha256 from the tracked files
#   bash scripts/build_sources.sh --rebuild           # Rebuild simulation source from scratch (May lead to small sim difference)
#
# Requires toolchain as setup in setup toolchain.
set -euo pipefail

GREYHOUND_V1_FIRMWARE="bsp partial partial_2slots"
GREYHOUND_V1_BITSTREAM="custom_instr custom_instr_2slots"
GREYHOUND_V1_ORIGINAL_BITSTREAM="trigger_slot0 trigger_slot1"
GREYHOUND_V1_TESTBENCH="greyhound_ihp_top_tb"
GREYHOUND_V1_TESTS="fpga_blinky partial_2slots"
GREYHOUND_V1_FULL_TESTS="partial"

GREYHOUND_V2_BASE_FIRMWARE="bsp hello_world "
GREYHOUND_V2_BASE_ORIGINAL_BITSTREAM="trigger_slot0 trigger_slot1"
GREYHOUND_V2_BASE_TESTBENCH="FMD_QNC_greyhound_ihp_tb"
GREYHOUND_V2_BASE_TESTS="hello_world fpga_blinky"

GREYHOUND_V2_COPROCESSOR_FIRMWARE="bsp flash_image partial partial_jtag partial_2slots write_fpga"
GREYHOUND_V2_COPROCESSOR_ORIGINAL_BITSTREAM="all_zeros all_ones counter passthrough sram peripheral peripheral_sram custom_instruction custom_instruction_and_peripheral trigger_irq trigger_slot0 trigger_slot1 serv fazyrv"
GREYHOUND_V2_COPROCESSOR_BITSTREAM="custom_instr custom_instr_2slot standalone"
GREYHOUND_V2_COPROCESSOR_TESTBENCH="FMD_QNC_greyhound_ihp_partial_tb"
GREYHOUND_V2_COPROCESSOR_BASE_TESTS="hello_world fpga_all_zeros fpga_all_ones jtag_cpu jtag_upload"
GREYHOUND_V2_COPROCESSOR_TESTS="partial_extension_jtag partial_2slots_jtag trigger_slots"
GREYHOUND_V2_COPROCESSOR_FULL_TESTS="partial_extension_cpu flash_image"
GREYHOUND_V2_COPROCESSOR_GL_TESTS="partial_extension_jtag trigger_slots"

TRACKET_FILES=$(git ls-files | grep -vE '^(src/|results/)' | sed 's/.*/"&"/' | tr '\n' ' ')
GREYHOUND_V1_TESTS_PARSE=${GREYHOUND_V1_TESTS// /,}
GREYHOUND_V1_FULL_TESTS_PARSE=${GREYHOUND_V1_FULL_TESTS// /,}
GREYHOUND_V2_BASE_TESTS_PARSE=${GREYHOUND_V2_BASE_TESTS// /,}
GREYHOUND_V2_COPROCESSOR_BASE_TESTS_PARSE=${GREYHOUND_V2_COPROCESSOR_BASE_TESTS// /,}
GREYHOUND_V2_COPROCESSOR_TESTS_PARSE=${GREYHOUND_V2_COPROCESSOR_TESTS// /,}
GREYHOUND_V2_COPROCESSOR_FULL_TESTS_PARSE=${GREYHOUND_V2_COPROCESSOR_FULL_TESTS// /,}
GREYHOUND_V2_COPROCESSOR_GL_TESTS_PARSE=${GREYHOUND_V2_COPROCESSOR_GL_TESTS// /,}

extract_results() {
  local src_dir=( "src/greyhound_v1" "src/greyhound_v2_base" "src/greyhound_v2_coprocessor" )
  local dest_dir=( "results/greyhound_v1" "results/greyhound_v2_base" "results/greyhound_v2_coprocessor" )

  for i in "${!src_dir[@]}"; do
    local latest_result;
    local latest_result_gl;
    if [[ -d "${src_dir[i]}/tb/sim_build" ]]; then
      latest_result=$(find "${src_dir[i]}/tb/sim_build" -maxdepth 1 -type d -name 'results_*' ! -name 'results_GL_*' -printf '%T@ %p\n' 2>/dev/null | sort -nr | head -n 1 | cut -d' ' -f2-);
      if [[ -f "$latest_result/results.log" ]]; then
        mkdir -p "${dest_dir[i]}/simulation"
        nix develop --accept-flake-config --command bash -c  "python3 scripts/extract_results.py --log $latest_result/results.log";
      fi

      latest_result_gl=$(find "${src_dir[i]}/tb/sim_build" -maxdepth 1 -type d -name 'results_GL_*' -printf '%T@ %p\n' 2>/dev/null | sort -nr | head -n 1 | cut -d' ' -f2-);
      if [[ -f "$latest_result_gl/results.log" ]]; then
        mkdir -p "${dest_dir[i]}/simulation"
        nix develop --accept-flake-config --command bash -c  "python3 scripts/extract_results.py --log $latest_result_gl/results.log";
      fi
    fi

    local soc_name;
    soc_name=$(basename "${src_dir[i]}");
    local bitstream_var="${soc_name^^}_BITSTREAM";
    if [[ -v "$bitstream_var" ]]; then
      for dir in ${!bitstream_var}; do
        local partitioning=${src_dir[i]}/ip/fabric/user_designs/partial/${dir}/show_config.log;

        if [[ -f "$partitioning" ]]; then
          mkdir -p "${dest_dir[i]}/partitioning/${dir}";
          cp "$partitioning" "${dest_dir[i]}/partitioning/${dir}/show_config.log";
        fi
      done
    fi

    local firmware_var="${soc_name^^}_FIRMWARE";
    if [[ -v "$firmware_var" ]]; then
      for dir in ${!firmware_var}; do
        [[ "$dir" == "bsp" ]] && continue
        local firmware=${src_dir[i]}/firmware/${dir}/${dir}.hex;

        if [[ -f "$firmware" ]]; then
          mkdir -p "${dest_dir[i]}/bitstreams/firmware";
          cp "$firmware" "${dest_dir[i]}/bitstreams/firmware/${dir}.hex";
        fi
      done
    fi

    local original_bitstream_var="${soc_name^^}_ORIGINAL_BITSTREAM";
    if [[ -v "$original_bitstream_var" ]]; then
      for dir in ${!original_bitstream_var}; do
        local original_bitstream="${src_dir[i]}/ip/fabric/user_designs/${dir}/${dir}.hex";

        if [[ "$original_bitstream_var" == *"GREYHOUND_V1"* ]]; then
          original_bitstream=${src_dir[i]}/ip/fabulous_fabric/fabric_ihp/user_designs/${dir}/${dir}.hex;
        fi

        if [[ -f "$original_bitstream" ]]; then
          mkdir -p "${dest_dir[i]}/bitstreams/${dir}";
          cp "$original_bitstream" "${dest_dir[i]}/bitstreams/${dir}/${dir}.hex";
        fi
      done
    fi

    if [[ "${src_dir[i]}" == *"greyhound_v1"* ]]; then
      local custom_instr_partition="Counter Crossover DirectOut Graycode Peripheral Stage Static-full Static XifLeftRoll XifRightRoll"
      local custom_instr_2slots_partiton="Interleave Reverse Static-full Static"
      local custom_instr_2slots_standalone_partiton="Interleave Reverse Static-full Static"

      for partition in $custom_instr_partition; do
        local partition_file="${src_dir[i]}/ip/fabric/user_designs/partial/custom_instr/board/bitstreams/${partition}.bit";

        if [[ -f "$partition_file" ]]; then
          mkdir -p "${dest_dir[i]}/bitstreams/custom_instr/board/bitstreams";
          cp "$partition_file" "${dest_dir[i]}/bitstreams/custom_instr/board/bitstreams/${partition}.bit";
        fi
      done

      for partition in $custom_instr_2slots_partiton; do
        local partition_file="${src_dir[i]}/ip/fabric/user_designs/partial/custom_instr_2slots/board/bitstreams/${partition}.bit";

        if [[ -f "$partition_file" ]]; then
          mkdir -p "${dest_dir[i]}/bitstreams/custom_instr_2slots/board/bitstreams";
          cp "$partition_file" "${dest_dir[i]}/bitstreams/custom_instr_2slots/board/bitstreams/${partition}.bit";
        fi
      done

      for partition in $custom_instr_2slots_standalone_partiton; do
        local partition_file="${src_dir[i]}/ip/fabric/user_designs/partial/custom_instr_2slots/board_static_counter/bitstreams/${partition}.bit";

        if [[ -f "$partition_file" ]]; then
          mkdir -p "${dest_dir[i]}/bitstreams/custom_instr_2slots/board_static_counter/bitstreams";
          cp "$partition_file" "${dest_dir[i]}/bitstreams/custom_instr_2slots/board_static_counter/bitstreams/${partition}.bit";
        fi
      done

    elif [[ "${src_dir[i]}" == *"greyhound_v2_base"* ]]; then
      if [[ -d "${src_dir[$i]}/runs" ]]; then
        local latest_synth
        latest_synth=$(find "${src_dir[i]}/runs" -maxdepth 1 -type d -name 'RUN_*' -printf '%T@ %p\n' 2>/dev/null | sort -nr | head -n 1 | cut -d' ' -f2-);
        mkdir -p "${dest_dir[i]}/synthesis";
        local librelane_synth="${latest_synth}/06-yosys-synthesis";
        nix develop --accept-flake-config --command bash -c  "python3 scripts/extract_results.py --synth $librelane_synth/reports/stat.json $librelane_synth/FMD_QNC_greyhound_ihp.nl.v.json ${latest_synth}/final/metrics.json;";
      fi

    elif [[ "${src_dir[i]}" == *"greyhound_v2_coprocessor"* ]]; then
      local latest_synth
      
      if [[ -d "${src_dir[$i]}/runs" ]]; then
        latest_synth=$(find "${src_dir[i]}/runs" -maxdepth 1 -type d -name 'RUN_*' -printf '%T@ %p\n' 2>/dev/null | sort -nr | head -n 1 | cut -d' ' -f2-);
      fi

      local trigger_slots_partitions="Slot1_2-Combine Slot1_2-Function Slot1_2-Interleave Static-Static";
      local custom_instr_partitions="Slot1-DirectOut Slot1-Graycode Slot2-LeftShift Slot2-RightShift Slot3-Crossover Slot3-StraightThrough Static-Full Static-Static";
      local custom_instr_2slot_partitions="Slot1_2-Combine Slot1_2-Function Slot1_2-Interleave Static-Static Static-Full";
      local flash_image_file="${src_dir[i]}/ip/fabric/user_designs/partial/flash_image.hex";
      local gl_verilog_file="${src_dir[i]}/final/nl/FMD_QNC_greyhound_ihp.nl.v";
      local bitstream_file_paths="";
      local all_ones_bit_file="${src_dir[i]}/ip/fabric/user_designs/all_ones/all_ones.bit"
      
      for orig_bit in $GREYHOUND_V2_COPROCESSOR_ORIGINAL_BITSTREAM; do
        local orig_bit_file="${src_dir[i]}/ip/fabric/user_designs/${orig_bit}/${orig_bit}-dedup.hex";
        bitstream_file_paths+=" \"$orig_bit_file\"";
      done

      for partition in $trigger_slots_partitions; do
        local partition_file="${src_dir[i]}/ip/fabric/user_designs/partial/standalone/.board/bitstreams_hex/${partition}.hex";
        bitstream_file_paths+=" \"$partition_file\""

        if [[ -f "$partition_file" ]]; then
          mkdir -p "${dest_dir[i]}/bitstreams/standalone/board/bitstreams";
          cp "$partition_file" "${dest_dir[i]}/bitstreams/standalone/board/bitstreams/${partition}.hex";
        fi

        local partition_static_full="${src_dir[i]}/ip/fabric/user_designs/partial/standalone/.board/bitstreams/Static-Full.bit";
        if [[ -f "$partition_file" ]]; then
          cp "$partition_file" "${dest_dir[i]}/bitstreams/standalone/board/bitstreams/Static-Full.bit";
        fi
      done

      for partition in $custom_instr_partitions; do
        local partition_file="${src_dir[i]}/ip/fabric/user_designs/partial/custom_instr/.board/bitstreams/${partition}.bit";
        bitstream_file_paths+=" \"$partition_file\""

        if [[ -f "$partition_file" ]]; then
          mkdir -p "${dest_dir[i]}/bitstreams/custom_instruction/board/bitstreams";
          cp "$partition_file" "${dest_dir[i]}/bitstreams/custom_instruction/board/bitstreams/${partition}.bit";
        fi
      done

      for partition in $custom_instr_2slot_partitions; do
        local partition_file="${src_dir[i]}/ip/fabric/user_designs/partial/custom_instr_2slot/.board/bitstreams/${partition}.bit";
        bitstream_file_paths+=" \"$partition_file\""

        if [[ -f "$partition_file" ]]; then
          mkdir -p "${dest_dir[i]}/bitstreams/custom_instruction_2slot/board/bitstreams";
          cp "$partition_file" "${dest_dir[i]}/bitstreams/custom_instruction_2slot/board/bitstreams/${partition}.bit";
        fi
      done

      if [[ -f "$flash_image_file" ]]; then
        mkdir -p "${dest_dir[i]}/bitstreams/flash_image/board";
        cp "$flash_image_file" "${dest_dir[i]}/bitstreams/flash_image/board/flash_image.hex";
      fi


      if [[ -f "$all_ones_bit_file" ]]; then
        mkdir -p "${dest_dir[i]}/bitstreams/all_ones";
        cp "$all_ones_bit_file" "${dest_dir[i]}/bitstreams/all_ones/all_ones.bit";
      fi

      mkdir -p "${dest_dir[i]}/synthesis";

      if [[ -f "$gl_verilog_file" ]]; then
        cp "$gl_verilog_file" "${dest_dir[i]}/synthesis/FMD_QNC_greyhound_ihp.nl.v";
      fi

      if [[ -d "${src_dir[i]}/tb/sim_build" ]]; then
        local flash_image_fst="${latest_result}/FMD_QNC_greyhound_ihp_partial_tb/flash_image/sim_waves.fst";
        local standalone_fst="${latest_result}/FMD_QNC_greyhound_ihp_partial_tb/trigger_slots/sim_waves.fst";
        local partial_extension_cpu_fst="${latest_result}/FMD_QNC_greyhound_ihp_partial_tb/partial_extension_cpu/sim_waves.fst";
        local partial_extension_jtag_fst="${latest_result}/FMD_QNC_greyhound_ihp_partial_tb/partial_extension_jtag/sim_waves.fst";
        local partial_2slots_jtag_fst="${latest_result}/FMD_QNC_greyhound_ihp_partial_tb/partial_2slots_jtag/sim_waves.fst";
        local fpga_all_ones_fst="${latest_result}/FMD_QNC_greyhound_ihp_tb/fpga_all_ones/sim_waves.fst";
        local fpga_all_zeros_fst="${latest_result}/FMD_QNC_greyhound_ihp_tb/fpga_all_zeros/sim_waves.fst";
        local jtag_cpu_fst="${latest_result}/FMD_QNC_greyhound_ihp_tb/jtag_cpu/sim_waves.fst";
        local jtag_upload_fst="${latest_result}/FMD_QNC_greyhound_ihp_tb/jtag_upload/sim_waves.fst";
        if [[ -d "${src_dir[$i]}/runs" ]]; then
          local librelane_synth="${latest_synth}/06-yosys-synthesis";
          nix develop --accept-flake-config --command bash -c  "python3 scripts/extract_results.py --fst $flash_image_fst \"FMD_QNC_greyhound_ihp_partial_tb.FMD_QNC_greyhound_ihp.i_greyhound_ihp.fabric_spi_controller.busy_o\" \"FMD_QNC_greyhound_ihp_partial_tb.FMD_QNC_greyhound_ihp.i_greyhound_ihp.i_greyhound_soc.instr_addr_o [31:0]\" \"FMD_QNC_greyhound_ihp_partial_tb.FMD_QNC_greyhound_ihp.i_greyhound_ihp.fabric_wrapper.fabric_obi_req_i\" \"FMD_QNC_greyhound_ihp_partial_tb.FMD_QNC_greyhound_ihp.i_greyhound_ihp.fabric_wrapper.fabric_obi_rvalid_o\" \"FMD_QNC_greyhound_ihp_partial_tb.FMD_QNC_greyhound_ihp.i_greyhound_ihp.fabric_wrapper.fabric_issue_valid_i\" \"FMD_QNC_greyhound_ihp_partial_tb.FMD_QNC_greyhound_ihp.i_greyhound_ihp.fabric_wrapper.fabric_issue_accept_o\";
                                                                python3 scripts/extract_results.py --fst $standalone_fst \"FMD_QNC_greyhound_ihp_partial_tb.FMD_QNC_greyhound_ihp.i_greyhound_ihp.fabric_spi_controller.busy_o\";
                                                                python3 scripts/extract_results.py --fst $partial_extension_cpu_fst \"FMD_QNC_greyhound_ihp_partial_tb.FMD_QNC_greyhound_ihp.i_greyhound_ihp.fabric_config_busy\";
                                                                python3 scripts/extract_results.py --fst $partial_extension_jtag_fst \"FMD_QNC_greyhound_ihp_partial_tb.FMD_QNC_greyhound_ihp.i_greyhound_ihp.fabric_config_busy\";
                                                                python3 scripts/extract_results.py --fst $partial_2slots_jtag_fst \"FMD_QNC_greyhound_ihp_partial_tb.FMD_QNC_greyhound_ihp.i_greyhound_ihp.fabric_config_busy\";
                                                                python3 scripts/extract_results.py --fst $fpga_all_ones_fst \"FMD_QNC_greyhound_ihp_tb.FMD_QNC_greyhound_ihp.i_greyhound_ihp.fabric_config_busy\";
                                                                python3 scripts/extract_results.py --fst $fpga_all_zeros_fst \"FMD_QNC_greyhound_ihp_tb.FMD_QNC_greyhound_ihp.i_greyhound_ihp.fabric_config_busy\";
                                                                python3 scripts/extract_results.py --fst $jtag_cpu_fst \"FMD_QNC_greyhound_ihp_tb.FMD_QNC_greyhound_ihp.i_greyhound_ihp.fabric_config_busy\";
                                                                python3 scripts/extract_results.py --fst $jtag_upload_fst \"FMD_QNC_greyhound_ihp_tb.FMD_QNC_greyhound_ihp.i_greyhound_ihp.fabric_config_busy\";
                                                                python3 scripts/extract_results.py --synth $librelane_synth/reports/stat.json $librelane_synth/FMD_QNC_greyhound_ihp.nl.v.json ${latest_synth}/final/metrics.json;
                                                                python3 scripts/extract_results.py --bit $bitstream_file_paths";
        else
          nix develop --accept-flake-config --command bash -c  "python3 scripts/extract_results.py --fst $flash_image_fst \"FMD_QNC_greyhound_ihp_partial_tb.FMD_QNC_greyhound_ihp.i_greyhound_ihp.fabric_spi_controller.busy_o\" \"FMD_QNC_greyhound_ihp_partial_tb.FMD_QNC_greyhound_ihp.i_greyhound_ihp.i_greyhound_soc.instr_addr_o [31:0]\" \"FMD_QNC_greyhound_ihp_partial_tb.FMD_QNC_greyhound_ihp.i_greyhound_ihp.fabric_wrapper.fabric_obi_req_i\" \"FMD_QNC_greyhound_ihp_partial_tb.FMD_QNC_greyhound_ihp.i_greyhound_ihp.fabric_wrapper.fabric_obi_rvalid_o\" \"FMD_QNC_greyhound_ihp_partial_tb.FMD_QNC_greyhound_ihp.i_greyhound_ihp.fabric_wrapper.fabric_issue_valid_i\" \"FMD_QNC_greyhound_ihp_partial_tb.FMD_QNC_greyhound_ihp.i_greyhound_ihp.fabric_wrapper.fabric_issue_accept_o\";
                                                                python3 scripts/extract_results.py --fst $standalone_fst \"FMD_QNC_greyhound_ihp_partial_tb.FMD_QNC_greyhound_ihp.i_greyhound_ihp.fabric_spi_controller.busy_o\";
                                                                python3 scripts/extract_results.py --fst $partial_extension_cpu_fst \"FMD_QNC_greyhound_ihp_partial_tb.FMD_QNC_greyhound_ihp.i_greyhound_ihp.fabric_config_busy\";
                                                                python3 scripts/extract_results.py --fst $partial_extension_jtag_fst \"FMD_QNC_greyhound_ihp_partial_tb.FMD_QNC_greyhound_ihp.i_greyhound_ihp.fabric_config_busy\";
                                                                python3 scripts/extract_results.py --fst $partial_2slots_jtag_fst \"FMD_QNC_greyhound_ihp_partial_tb.FMD_QNC_greyhound_ihp.i_greyhound_ihp.fabric_config_busy\";
                                                                python3 scripts/extract_results.py --fst $fpga_all_ones_fst \"FMD_QNC_greyhound_ihp_tb.FMD_QNC_greyhound_ihp.i_greyhound_ihp.fabric_config_busy\";
                                                                python3 scripts/extract_results.py --fst $fpga_all_zeros_fst \"FMD_QNC_greyhound_ihp_tb.FMD_QNC_greyhound_ihp.i_greyhound_ihp.fabric_config_busy\";
                                                                python3 scripts/extract_results.py --fst $jtag_cpu_fst \"FMD_QNC_greyhound_ihp_tb.FMD_QNC_greyhound_ihp.i_greyhound_ihp.fabric_config_busy\";
                                                                python3 scripts/extract_results.py --fst $jtag_upload_fst \"FMD_QNC_greyhound_ihp_tb.FMD_QNC_greyhound_ihp.i_greyhound_ihp.fabric_config_busy\";
                                                                python3 scripts/extract_results.py --bit $bitstream_file_paths";
        fi
      elif [[ -d "${src_dir[$i]}/runs" ]]; then
        local librelane_synth="${latest_synth}/06-yosys-synthesis";
        nix develop --accept-flake-config --command bash -c  "python3 scripts/extract_results.py --synth $librelane_synth/reports/stat.json $librelane_synth/FMD_QNC_greyhound_ihp.nl.v.json ${latest_synth}/final/metrics.json";
      fi
    fi
  done
}

copy_input () {
  local src_dir=("reference/greyhound_v1" "reference/greyhound_v2_base" "reference/greyhound_v2_coprocessor")
  local dest_dir=("src/greyhound_v1" "src/greyhound_v2_base" "src/greyhound_v2_coprocessor")

  for i in "${!src_dir[@]}"; do
    local soc_name;
    soc_name=$(basename "${src_dir[i]}");

    local firmware_var="${soc_name^^}_FIRMWARE";
    if [[ -v "$firmware_var" ]]; then
      for dir in ${!firmware_var}; do
        [[ "$dir" == "bsp" ]] && continue
        local firmware=${src_dir[i]}/bitstreams/firmware/${dir}.hex;
        mkdir -p "${dest_dir[i]}/firmware/${dir}";
        cp "$firmware" "${dest_dir[i]}/firmware/${dir}/${dir}.hex";
      done
    fi

    local original_bitstream_var="${soc_name^^}_ORIGINAL_BITSTREAM";
    if [[ -v "$original_bitstream_var" ]]; then
      for dir in ${!original_bitstream_var}; do
        local original_bitstream=${dest_dir[i]}/ip/fabric/user_designs/${dir}/${dir}.hex;

        if [[ "$original_bitstream_var" == *"GREYHOUND_V1"* ]]; then
          original_bitstream=${dest_dir[i]}/ip/fabulous_fabric/fabric_ihp/user_designs/${dir}/${dir}.hex;
        fi
        
        mkdir -p $(dirname "$original_bitstream");
        cp "${src_dir[i]}/bitstreams/${dir}/${dir}.hex" "$original_bitstream";
      done
    fi

    if [[ "${src_dir[i]}" == *"greyhound_v1"* ]]; then
      local custom_instr_partition="Counter Crossover DirectOut Graycode Peripheral Stage Static-full Static XifLeftRoll XifRightRoll"
      local custom_instr_2slots_partiton="Interleave Reverse Static-full Static"
      local custom_instr_2slots_standalone_partiton="Interleave Reverse Static-full Static"

      for partition in $custom_instr_partition; do
        mkdir -p "${dest_dir[i]}/ip/fabric/user_designs/partial/custom_instr/board/bitstreams";
        cp "${src_dir[i]}/bitstreams/custom_instr/board/bitstreams/${partition}.bit" "${dest_dir[i]}/ip/fabric/user_designs/partial/custom_instr/board/bitstreams/${partition}.bit";
      done

      for partition in $custom_instr_2slots_partiton; do
        mkdir -p "${dest_dir[i]}/ip/fabric/user_designs/partial/custom_instr_2slots/board/bitstreams";
        cp "${src_dir[i]}/bitstreams/custom_instr_2slots/board/bitstreams/${partition}.bit" "${dest_dir[i]}/ip/fabric/user_designs/partial/custom_instr_2slots/board/bitstreams/${partition}.bit";
      done

      for partition in $custom_instr_2slots_standalone_partiton; do
        mkdir -p "${dest_dir[i]}/ip/fabric/user_designs/partial/custom_instr_2slots/board_static_counter/bitstreams";
        cp "${src_dir[i]}/bitstreams/custom_instr_2slots/board_static_counter/bitstreams/${partition}.bit" "${dest_dir[i]}/ip/fabric/user_designs/partial/custom_instr_2slots/board_static_counter/bitstreams/${partition}.bit";
      done

    elif [[ "${src_dir[i]}" == *"greyhound_v2_coprocessor"* ]]; then
      local custom_instr_partition="Slot1-DirectOut Slot1-Graycode Slot2-LeftShift Slot2-RightShift Slot3-Crossover Slot3-StraightThrough Static-Full Static-Static"
      local custom_instr_2slots_partiton="Slot1_2-Combine Slot1_2-Function Slot1_2-Interleave Static-Static Static-Full"
      local trigger_slots_partitions="Slot1_2-Combine Slot1_2-Function Slot1_2-Interleave Static-Static"

      for partition in $custom_instr_partition; do
        mkdir -p "${dest_dir[i]}/ip/fabric/user_designs/partial/custom_instr/.board/bitstreams";
        cp "${src_dir[i]}/bitstreams/custom_instruction/board/bitstreams/${partition}.bit" "${dest_dir[i]}/ip/fabric/user_designs/partial/custom_instr/.board/bitstreams/${partition}.bit";
      done

      for partition in $custom_instr_2slots_partiton; do
        mkdir -p "${dest_dir[i]}/ip/fabric/user_designs/partial/custom_instr_2slot/.board/bitstreams";
        cp "${src_dir[i]}/bitstreams/custom_instruction_2slot/board/bitstreams/${partition}.bit" "${dest_dir[i]}/ip/fabric/user_designs/partial/custom_instr_2slot/.board/bitstreams/${partition}.bit";
      done

      for partition in $trigger_slots_partitions; do
        mkdir -p "${dest_dir[i]}/ip/fabric/user_designs/partial/standalone/.board/bitstreams_hex";
        cp "${src_dir[i]}/bitstreams/standalone/board/bitstreams/${partition}.hex" "${dest_dir[i]}/ip/fabric/user_designs/partial/standalone/.board/bitstreams_hex/${partition}.hex";
      done

      mkdir -p "${dest_dir[i]}/ip/fabric/user_designs/all_ones";
      cp "${src_dir[i]}/bitstreams/all_ones/all_ones.bit" "${dest_dir[i]}/ip/fabric/user_designs/all_ones/all_ones.bit";
      mkdir -p "${dest_dir[i]}/ip/fabric/user_designs/partial/standalone/.board/bitstreams";
      cp "${src_dir[i]}/bitstreams/standalone/board/bitstreams/Static-Full.bit" "${dest_dir[i]}/ip/fabric/user_designs/partial/standalone/.board/bitstreams/Static-Full.bit";
      mkdir -p "${dest_dir[i]}/ip/fabric/user_designs/partial";
      cp "${src_dir[i]}/bitstreams/flash_image/board/flash_image.hex" "${dest_dir[i]}/ip/fabric/user_designs/partial/flash_image.hex";

      mkdir -p "${dest_dir[i]}/final/nl";
      cp "${src_dir[i]}/synthesis/FMD_QNC_greyhound_ihp.nl.v" "${dest_dir[i]}/final/nl/FMD_QNC_greyhound_ihp.nl.v";
    fi
  done;
}

if test "${1:-}" = "--sim"; then
  nix develop --accept-flake-config --command bash -c  "pushd src/greyhound_v1/tb;
                                                        make -e ALL_TESTS=\"$GREYHOUND_V1_TESTBENCH=$GREYHOUND_V1_TESTS_PARSE\" test-all;
                                                        popd;
                                                        pushd src/greyhound_v2_base/tb;
                                                        make -e ALL_TESTS=\"$GREYHOUND_V2_BASE_TESTBENCH=$GREYHOUND_V2_BASE_TESTS_PARSE\" test-all;
                                                        popd;
                                                        pushd src/greyhound_v2_coprocessor/tb;
                                                        make -e ALL_TESTS=\"$GREYHOUND_V2_BASE_TESTBENCH=$GREYHOUND_V2_COPROCESSOR_BASE_TESTS_PARSE $GREYHOUND_V2_COPROCESSOR_TESTBENCH=$GREYHOUND_V2_COPROCESSOR_TESTS_PARSE\" test-all;
                                                        popd";
elif test "${1:-}" = "--sim-full"; then
  nix develop --accept-flake-config --command bash -c  "pushd src/greyhound_v1/tb;
                                                        make -e ALL_TESTS=\"$GREYHOUND_V1_TESTBENCH=$GREYHOUND_V1_TESTS_PARSE,$GREYHOUND_V1_FULL_TESTS_PARSE\" test-all;
                                                        popd;
                                                        pushd src/greyhound_v2_base/tb;
                                                        make -e ALL_TESTS=\"$GREYHOUND_V2_BASE_TESTBENCH=$GREYHOUND_V2_BASE_TESTS_PARSE\" test-all;
                                                        popd;
                                                        pushd src/greyhound_v2_coprocessor/tb;
                                                        make -e ALL_TESTS=\"$GREYHOUND_V2_BASE_TESTBENCH=$GREYHOUND_V2_COPROCESSOR_BASE_TESTS_PARSE $GREYHOUND_V2_COPROCESSOR_TESTBENCH=$GREYHOUND_V2_COPROCESSOR_TESTS_PARSE,$GREYHOUND_V2_COPROCESSOR_FULL_TESTS_PARSE\" test-all;
                                                        ( export GL=1 && make -e ALL_TESTS=\"$GREYHOUND_V2_COPROCESSOR_TESTBENCH=$GREYHOUND_V2_COPROCESSOR_GL_TESTS_PARSE\" test-all; );
                                                        popd";
elif test "${1:-}" = "--synth"; then
  nix develop --accept-flake-config --command bash -c  "pushd src/greyhound_v2_base;
                                                          make librelane;
                                                          popd;
                                                        pushd src/greyhound_v2_coprocessor;
                                                          make librelane;
                                                          popd"
elif test "${1:-}" = "--verify"; then
  extract_results
  nix develop --accept-flake-config --command bash -c  "python3 scripts/verify_results.py $TRACKET_FILES;
                                                        python3 scripts/recreate_result_values.py --tables";
elif test "${1:-}" = "--verify-integrity"; then
  nix develop --accept-flake-config --command bash -c  "python3 scripts/verify_results.py --integrity $TRACKET_FILES";
elif test "${1:-}" = "--verify-only"; then
  nix develop --accept-flake-config --command bash -c  "python3 scripts/verify_results.py $TRACKET_FILES";
elif test "${1:-}" = "--extract-only"; then
  extract_results
elif test "${1:-}" = "--manifest"; then
  nix develop --accept-flake-config --command bash -c  "python3 scripts/recreate_result_values.py --manifest $TRACKET_FILES";
elif test "${1:-}" = "--rebuild"; then
  export RISCV_EXE_PREFIX=riscv32-none-elf-
  nix develop --accept-flake-config --command bash -c  "pushd src/greyhound_v1;
                                                          for dir in $GREYHOUND_V1_ORIGINAL_BITSTREAM; do
                                                            ( cd \"ip/fabulous_fabric/fabric_ihp/user_designs/\$dir\" && make )
                                                          done;
                                                          for dir in $GREYHOUND_V1_BITSTREAM; do
                                                            ( cd \"ip/fabric/user_designs/partial/\$dir\" && make show-config > show_config.log && make )
                                                          done;
                                                          for dir in $GREYHOUND_V1_FIRMWARE; do
                                                            ( cd \"firmware/\$dir\" && make )
                                                          done;
                                                        popd;
                                                        pushd src/greyhound_v2_base;
                                                          make sim-jtag-wrapper;
                                                          make convert-slang;
                                                          for dir in $GREYHOUND_V2_BASE_ORIGINAL_BITSTREAM; do
                                                            ( cd \"ip/fabric/user_designs/\$dir\" && make )
                                                          done;
                                                          for dir in $GREYHOUND_V2_BASE_FIRMWARE; do
                                                              ( cd \"firmware/\$dir\" && make )
                                                          done;
                                                          popd;
                                                        pushd src/greyhound_v2_coprocessor;
                                                          make sim-jtag-wrapper;
                                                          make convert-slang;
                                                          for dir in $GREYHOUND_V2_COPROCESSOR_ORIGINAL_BITSTREAM; do
                                                            ( cd \"ip/fabric/user_designs/\$dir\" && make )
                                                            ( cd \"ip/fabric/user_designs\" && python3 bit_deduplicate.py \"\${dir}/\${dir}.hex\" \"\${dir}/\${dir}-dedup.hex\" )
                                                          done;
                                                          for dir in $GREYHOUND_V2_COPROCESSOR_BITSTREAM; do
                                                            ( cd \"ip/fabric/user_designs/partial/\$dir\" && make show-config > show_config.log && make )
                                                          done;
                                                          ( cd \"ip/fabric/user_designs/partial\" && make bit-to-flash && make bit-to-hex )
                                                          for dir in $GREYHOUND_V2_COPROCESSOR_FIRMWARE; do
                                                              ( cd \"firmware/\$dir\" && make )
                                                          done;
                                                          popd";
else
  copy_input
  nix develop --accept-flake-config --command bash -c  "pushd src/greyhound_v1;
                                                          for dir in $GREYHOUND_V1_BITSTREAM; do
                                                            ( cd \"ip/fabric/user_designs/partial/\$dir\" && make show-config > show_config.log )
                                                          done;
                                                        popd;
                                                        pushd src/greyhound_v2_base;
                                                          make sim-jtag-wrapper;
                                                          make convert-slang;
                                                          popd;
                                                        pushd src/greyhound_v2_coprocessor;
                                                          make sim-jtag-wrapper;
                                                          make convert-slang;
                                                          for dir in $GREYHOUND_V2_COPROCESSOR_BITSTREAM; do
                                                            ( cd \"ip/fabric/user_designs/partial/\$dir\" && make show-config > show_config.log )
                                                          done;
                                                          for dir in $GREYHOUND_V2_COPROCESSOR_ORIGINAL_BITSTREAM; do 
                                                            ( cd \"ip/fabric/user_designs\" && python3 bit_deduplicate.py \"\${dir}/\${dir}.hex\" \"\${dir}/\${dir}-dedup.hex\" )
                                                          done;
                                                          cd ip/fabric/user_designs/partial/standalone;
                                                          make standalone_board;
                                                          popd";
fi

exit 0;
