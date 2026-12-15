# license:BSD-3-Clause
# copyright-holders:Sebastian Toyos
"""
Name:        bus_census.py
Description: where the game's own C reaches over the console's bus (ngp_read*/ngp_write*): the check that none of it is
             hardware
Version:     0.1.0
Created:     15-12-2026
Modified:    15-12-2026
Author:      Sebastian Toyos

The hardware (the K2GE, the sound, the ports, the BIOS's work area, the interrupts) is behind ngp/hardware.h in the game's
files (tools/hardware.py). What the game's files still reach by address is the work RAM, the cartridge and the stack,
at addresses the C works out. This tool proves it on a run, the way the batches' checks prove the rest.

  py tools/bus_census.py make OUT CENSUS_OUT
      CENSUS_OUT is a copy of the generated C OUT whose game files' accesses (not the Pocket's side's: bios*.c and
      pocket_*.c, which are the hardware itself) go through bus_census.c, which notes where each one landed. Build it as
      the game, and run the scenarios with SPA_BUS_CENSUS=DIR set: each process writes DIR/<pid>.txt when it ends.
  py tools/bus_census.py report DIR [--game OUT]
      the sites by file and line: the regions they reached and how many times; the sites no scenario ran, from OUT's
      text (--game), with their address's text. Exit 1 if a site reached anything but the work RAM, the cartridge or
      the BIOS's work area's stack (the program's stack lives in the work RAM).
"""
import argparse
import re
import shutil
import sys
from collections import defaultdict
from pathlib import Path

ACCESS = re.compile(r"\bngp_(read|write)(8|16|32)\(")
POCKET_SIDE = ("bios", "pocket_")
NOT_GAME = ("table.c", "ram.c", "ram_image.c", "bus_census.c")

HEADER = """#ifndef SPA_BUS_CENSUS_H
#define SPA_BUS_CENSUS_H
#include <stdint.h>
uint32_t bus_census_read(uint32_t address, unsigned bits, const char *text, const char *file, int line);
void bus_census_write(uint32_t address, uint32_t value, unsigned bits, const char *text, const char *file, int line);
#define BUS_READ8(a) bus_census_read((a), 8, #a, __FILE__, __LINE__)
#define BUS_READ16(a) bus_census_read((a), 16, #a, __FILE__, __LINE__)
#define BUS_READ32(a) bus_census_read((a), 32, #a, __FILE__, __LINE__)
#define BUS_WRITE8(a, v) bus_census_write((a), (v), 8, #a, __FILE__, __LINE__)
#define BUS_WRITE16(a, v) bus_census_write((a), (v), 16, #a, __FILE__, __LINE__)
#define BUS_WRITE32(a, v) bus_census_write((a), (v), 32, #a, __FILE__, __LINE__)
#endif
"""

SOURCE = r'''#include "program.h"
#include "bus_census.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#ifdef _WIN32
#include <process.h>
#define GETPID _getpid
#else
#include <unistd.h>
#define GETPID getpid
#endif

#define MAX_SITES 4096
static struct { const char *file, *text; int line; unsigned bits; char write; const char *region; unsigned long count; }
	sites[MAX_SITES];
static unsigned used;
#define TABLE_SIZE 16384u
static unsigned table[TABLE_SIZE];
static int registered;

static const char *region_of(uint32_t a)
{
	a &= 0xFFFFFFu;
	if (a < 0x100u) return "ports";
	if (a < 0x4000u) return "low";
	if (a < 0x6C00u) return "ram";
	if (a < 0x7000u) return "bios-ram";
	if (a < 0x8000u) return "z80-ram";
	if (a < 0xC000u) return "k2ge";
	if (a < 0x200000u) return "unmapped";
	if (a < 0x400000u) return "cartridge";
	return "bios-rom";
}

static void flush(void)
{
	char name[512];
	const char *dir = getenv("SPA_BUS_CENSUS");
	FILE *out;
	unsigned index;

	if (!dir)
		return;
	snprintf(name, sizeof name, "%s/%d.txt", dir, (int)GETPID());
	out = fopen(name, "w");
	if (!out)
		return;
	for (index = 0; index < used; index++)
		fprintf(out, "%s\t%d\t%c%u\t%s\t%lu\t%s\n", sites[index].file, sites[index].line, sites[index].write ? 'W' : 'R',
		        sites[index].bits, sites[index].region, sites[index].count, sites[index].text);
	fclose(out);
}

static void note(uint32_t address, unsigned bits, char write, const char *text, const char *file, int line)
{
	const char *region = region_of(address);
	unsigned index, slot;

	/* a hash of (the file's text, the line, the region, read or write) into table: a scan of the sites at each access
	   made a run ten times slower */
	slot = (unsigned)(((uintptr_t)file >> 4) * 2654435761u + (unsigned)line * 40503u + (unsigned)((uintptr_t)region >> 3)
	                  + (unsigned)write) & (TABLE_SIZE - 1);
	while (table[slot])
	{
		index = table[slot] - 1;
		if (sites[index].line == line && sites[index].region == region && sites[index].write == write
		    && (sites[index].file == file || strcmp(sites[index].file, file) == 0))
		{
			sites[index].count++;
			return;
		}
		slot = (slot + 1) & (TABLE_SIZE - 1);
	}
	if (used == MAX_SITES)
		return;
	if (!registered)
	{
		registered = 1;
		atexit(flush);
	}
	sites[used].file = file; sites[used].text = text; sites[used].line = line; sites[used].bits = bits;
	sites[used].write = write; sites[used].region = region; sites[used].count = 1;
	used++;
	table[slot] = used;
}

uint32_t bus_census_read(uint32_t address, unsigned bits, const char *text, const char *file, int line)
{
	note(address, bits, 0, text, file, line);
	return bits == 8 ? ngp_read8(address) : bits == 16 ? ngp_read16(address) : ngp_read32(address);
}

void bus_census_write(uint32_t address, uint32_t value, unsigned bits, const char *text, const char *file, int line)
{
	note(address, bits, 1, text, file, line);
	if (bits == 8)
		ngp_write8(address, value);
	else if (bits == 16)
		ngp_write16(address, value);
	else
		ngp_write32(address, value);
}
'''


def game_files(out):
	return [path for path in sorted(out.glob("*.c")) if path.name not in NOT_GAME and not path.name.startswith(POCKET_SIDE)]


def make(source, target):
	if target.exists():
		shutil.rmtree(target)
	shutil.copytree(source, target, ignore=shutil.ignore_patterns("*.txt"))
	(target / "bus_census.h").write_text(HEADER, encoding="ascii")
	(target / "bus_census.c").write_text(SOURCE, encoding="ascii")
	done = 0
	for path in game_files(target):
		text = path.read_text(encoding="utf-8")
		text, found = ACCESS.subn(lambda match: f"BUS_{match.group(1).upper()}{match.group(2)}(", text)
		if found:
			# (a #line after the include: the lines of the copy are the lines of the generated file)
			head, mark, tail = text.partition('#include "program.h"\n')
			text = f'{head}{mark}#include "bus_census.h"\n#line {head.count(chr(10)) + 2}\n{tail}'
			path.write_text(text, encoding="utf-8")
			done += found
	print(f"{done} accesses of the game's files go through bus_census.c")


def arguments_of(text, start):
	depth, first, parts = 0, start, []
	for index in range(start, len(text)):
		letter = text[index]
		if letter in "([":
			depth += 1
		elif letter in ")]":
			if depth == 0:
				parts.append(text[first:index].strip())
				return parts
			depth -= 1
		elif letter == "," and depth == 0:
			parts.append(text[first:index].strip())
			first = index + 1
	return parts


def static_sites(out):
	"""{(file, line): (the access, the address's text)} of the game's files in OUT."""
	found = {}
	for path in game_files(out):
		for number, line in enumerate(path.read_text(encoding="utf-8").split("\n"), 1):
			for match in ACCESS.finditer(line):
				parts = arguments_of(line, match.end())
				found[(path.name, number, match.start())] = (match.group(0)[:-1], parts[0] if parts else "?")
	return found


def kind_of(text):
	"""What an address's text says it is, when it says."""
	if "memory_sp" in text:
		return "stack"
	return "?"


def report(directory, game):
	seen = defaultdict(lambda: defaultdict(int))
	texts = {}
	for path in sorted(Path(directory).glob("*.txt")):
		for row in path.read_text(encoding="utf-8").split("\n"):
			if not row:
				continue
			file, line, access, region, count, text = row.split("\t", 5)
			site = (Path(file).name, int(line), access)
			seen[site][region] += int(count)
			texts[site] = text
	by_region = defaultdict(int)
	bad = []
	for site, regions in sorted(seen.items()):
		for region, count in regions.items():
			by_region[region] += 1
			if region not in ("ram", "cartridge"):
				bad.append((site, region, count))
	print(f"{len(seen)} sites of the game's files reached by the scenarios; by region (sites): {dict(by_region)}")
	for (file, line, access), region, count in bad:
		print(f"  {file}:{line} {access} reached {region} {count} times: {texts[(file, line, access)]}")
	if game:
		ran = {(file, line) for file, line, _ in seen}
		left = [(key, value) for key, value in static_sites(Path(game)).items() if key[:2] not in ran]
		print(f"{len(left)} sites no scenario ran (by their address's text):")
		for (file, line, _), (access, text) in left:
			print(f"  {file}:{line} {access} {text}  [{kind_of(text)}]")
	return 1 if bad else 0


def main():
	parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
	sub = parser.add_subparsers(dest="mode", required=True)
	make_parser = sub.add_parser("make")
	make_parser.add_argument("source", type=Path)
	make_parser.add_argument("target", type=Path)
	report_parser = sub.add_parser("report")
	report_parser.add_argument("directory", type=Path)
	report_parser.add_argument("--game", type=Path, default=None)
	options = parser.parse_args()
	if options.mode == "make":
		make(options.source, options.target)
		return 0
	return report(options.directory, options.game)


if __name__ == "__main__":
	sys.exit(main())
