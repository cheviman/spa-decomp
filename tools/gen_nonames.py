# generation without the names pass and the passes after it (for tools/local_names.py dump/merge, which must see the
# text the names pass sees in a full generation): decompile_program with NAMES = False and every step after the names
# skipped: round 7's walks (rom_walks.py), pointers and fields (pointer_names.py, ram_fields.py), the three form steps
# and the casts (plain_casts.py), and round 8's numbers by name (enums.py), values and page links (ref_values.py,
# page_links.py), and round 9's indexes and pointers (rom_indexes.py, ram_pointers.py). Round 6's
# build/round6/gen_nonames.py, with round 7's, round 8's and round 9's passes
import sys, pathlib
sys.path.insert(0, str(pathlib.Path("tools").resolve()))
sys.argv = ["decompile_program.py"] + sys.argv[1:]
import decompile_program as d
d.NAMES = False
d.RAM_FIELDS = False
d.POINTER_NAMES = False
d.PLAIN_CASTS = False
d.ENUMS = False
d.BLOCK_COMMENTS = False
d.RAM_POINTERS = False
# (round 10: carried.py runs after the names too)
d.CARRIED = False
d.rom_walks.apply = lambda out: "skipped"
d.ref_values.apply = lambda out: "skipped"
d.page_links.apply = lambda out, pieces, rom=None: "skipped"
d.rom_indexes.apply = lambda out: "skipped"
d.results.finish = lambda out: "skipped"
d.calls_apart = lambda out: "skipped"
d.records_after_structs = lambda out: "skipped"
d.main()
