#!/usr/bin/env bash
# Show the used partitionings for measurements, and simulation
#
#   bash "scripts/show partitioning.sh"                     # Default show all partitionings
#   bash "scripts/show partitioning.sh" --v1-dpr
#   bash "scripts/show partitioning.sh" --v1-relocation
#   bash "scripts/show partitioning.sh" --v2-dpr
#   bash "scripts/show partitioning.sh" --v2-relocation
#   bash "scripts/show partitioning.sh" --v2-standalone

if [[ $# -eq 0 ]]; then
    cat results/greyhound_v1/partitioning/custom_instr/show_config.log
    cat results/greyhound_v1/partitioning/custom_instr_2slots/show_config.log
    cat results/greyhound_v2_coprocessor/partitioning/custom_instr/show_config.log
    cat results/greyhound_v2_coprocessor/partitioning/custom_instr_2slot/show_config.log
    cat results/greyhound_v2_coprocessor/partitioning/standalone/show_config.log
elif [[ "$1" == "--v1-dpr" ]]; then
    cat results/greyhound_v1/partitioning/custom_instr/show_config.log
elif [[ "$1" == "--v1-relocation" ]]; then
    cat results/greyhound_v1/partitioning/custom_instr_2slots/show_config.log
elif [[ "$1" == "--v2-dpr" ]]; then
    cat results/greyhound_v2_coprocessor/partitioning/custom_instr/show_config.log
elif [[ "$1" == "--v2-relocation" ]]; then
    cat results/greyhound_v2_coprocessor/partitioning/custom_instr_2slot/show_config.log
elif [[ "$1" == "--v2-standalone" ]]; then
    cat results/greyhound_v2_coprocessor/partitioning/standalone/show_config.log
else
    echo "Unknown partitioning: $1"
    exit 1
fi
