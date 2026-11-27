#!/usr/bin/env python

import argparse

def bit_deduplicate(input_path, output_path, bytes_per_word=1):
    bitstream_start = False
    chunk_size = 4

    bitstream = {}

    with open(input_path, 'r') as file_in:
        data = bytes.fromhex(file_in.read())

    with open(output_path, 'w') as file_out:
        i_byte = 0
        data_chunk = data[i_byte:i_byte+chunk_size]
        
        while data_chunk != None:
            i_byte += chunk_size

            if data_chunk[:4] == 0xFAB0FAB1.to_bytes(4):
                bitstream_start = True
                chunk_size = 76 # 19 words per frame

            if bitstream_start and (data_chunk[:4] == 0x00100000.to_bytes(4)):
                bitstream_start = False
                chunk_size = 4
                
                for bitstream_key, bitstream_frame in bitstream.items():
                    for byte in range(0, len(bitstream_frame), bytes_per_word):
                        file_out.write(f"{int.from_bytes(bitstream_frame[byte:byte+bytes_per_word], "big"):0{bytes_per_word*2}x}\n")

            if not bitstream_start:
                for byte in range(0, len(data_chunk), bytes_per_word):
                    file_out.write(f"{int.from_bytes(data_chunk[byte:byte+bytes_per_word], "big"):0{bytes_per_word*2}x}\n")
            else:
                col = int.from_bytes(data_chunk[:1], "big")>>3

                if (col, int.from_bytes(data_chunk[4:], "big")) in bitstream.keys():
                    bitstream[(col, int.from_bytes(data_chunk[4:], "big"))] = (int.from_bytes(data_chunk, "big") | int.from_bytes(bitstream[(col, int.from_bytes(data_chunk[4:], "big"))], "big")).to_bytes(76)
                else:
                    bitstream[(col, int.from_bytes(data_chunk[4:], "big"))] = data_chunk
            
            if i_byte > len(data):
                data_chunk = None
            elif (i_byte+chunk_size) > len(data):
                data_chunk = data[i_byte:]
            else:
                data_chunk = data[i_byte:i_byte+chunk_size]

if __name__ == "__main__":

    parser = argparse.ArgumentParser(description="Deduplicate Greyhound FABulous bitstreams")
    parser.add_argument("input", help="binary input file")
    parser.add_argument("output", help="binary output file")
    parser.add_argument("--bytes-per-word", type=int, default=1, help="number of bytes for one word")
    args = parser.parse_args()

    bit_deduplicate(args.input, args.output, args.bytes_per_word)
