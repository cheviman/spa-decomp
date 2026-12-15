/*
Name:        rom_data_check.c
Description: the dump of the cartridge's data as C arrays (tools/rom_arrays.py) that tools/check_rom_data.py reads: each
             piece's bytes as the build of OUT/rom_data has them
Version:     0.2.0
Created:     15-12-2026
Modified:    15-12-2026
Author:      Sebastian Toyos

license:BSD-3-Clause
  rom_data_dump DUMP          writes, for each piece of rom_map.c (its address, size, array and place in it), its
                              address, size and bytes to DUMP, 32-bit little-endian
CMake builds two: rom_data_check, the PC's build (the pointers are the Pocket's addresses: the pieces are the
cartridge's), and rom_data_dump_port, with NGP_REF_PORT and the references of OUT/rom_data/port_test/ref_port.h (the
array's number and the place in it, the routine's number). tools/check_rom_data.py compares them with the cartridge
and with each other.
*/
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

typedef struct { uint32_t address, size; const void *array; uint32_t offset; unsigned width; } rom_piece;

extern const rom_piece rom_pieces[];
extern const unsigned rom_piece_count;

int main(int argc, char **argv)
{
	FILE *dump = argc > 1 ? fopen(argv[1], "wb") : NULL;
	uint64_t bytes = 0;

	if (!dump)
	{
		fprintf(stderr, "usage: rom_data_check DUMP\n");
		return 2;
	}
	for (unsigned at = 0; at < rom_piece_count; at++)
	{
		const rom_piece *piece = &rom_pieces[at];
		const uint32_t head[2] = { piece->address, piece->size };

		fwrite(head, sizeof head, 1, dump);
		fwrite((const uint8_t *)piece->array + (size_t)piece->offset, 1, piece->size, dump);
		bytes += piece->size;
	}
	fclose(dump);
	printf("%u pieces, %llu bytes dumped\n", rom_piece_count, (unsigned long long)bytes);
	return 0;
}
