"""
Name:        asset_names.py
Description: the names of the extracted art, level, sprite and sound files, by theme, by level, by object and by
             song (asset_names.txt), from AS's listing: which routine, table, script or comment names each file of
             assets.txt
Version:     0.4.0
Created:     10-12-2026
Modified:    10-12-2026
Author:      Sebastian Toyos

license:BSD-3-Clause
asset_names.txt gives each tile set, tile map, level file, sprite, song and effect of assets.txt the name its
extracted form has, so that none of those files is named by an address or a number of the ROM. A line is
  PATH FILE [SECTION]
PATH the binary file's in assets.txt, FILE the form's path under assets/ without its extension, SECTION the part
of it (the screens' tile maps are one file a theme, a section a map).
  - A level's files are under levels/ZONE[/actN], by what they are; the zone and the act are the labels'
    (LvlNS2_..., LvlObj_SP1).
  - A screen's tile maps are maps/THEME, its tile sets tiles/THEME/NAME. THEME is the theme of the functions that
    use the file, through the tables that point at it (tools/program_files.py's, the bosses' by their zone);
    'common' when they are of more than one. NAME is the file's label of symbols.txt where it is a name and no
    address; else the table of pointers it is in, or the function that reads it, and where there are several, the
    order they come in. A file that nothing names gets its theme from its label's prefix (SSTDat_, FontL_), and one
    with no such prefix is 'unowned'.
  - A sprite is a frame of a sheet, sprites/THEME/OBJECT (one text with its frames, one picture): SECTION is the
    frame's name, which is also what the scripts and tables call it. OBJECT is the object's of its definition
    (obj1D_Coconuts: Coconuts), else of the routines that show it (their name up to the '_'), else of the table it is
    in; Player_SprList's are the player's, by their number in it. THEME is that object's theme.
  - A song is music/NAME and an effect effects/NAME: what the listing's comments call its number where the program
    plays it (the most written one), else the code the sound test shows for it, else the first routine that plays
    it, and 'unused_N' when nothing does. The SEGA voice is voices/sega.
  A line 'animation FILE NAME FRAME...' gives a sheet's frames in the order an animation or a table shows them.
  - The listing's scripts, texts and tables are scripts/THEME.txt, texts/THEME.txt and data/THEME.txt, a section a
    label. A line 'theme ADDRESS THEME' says THEME is that of the labels from ADDRESS up to the next such line: of the
    objects that show the label's data (their definitions point at it), else of the functions that get to it, 'common'
    when they are of more than one; a boss has its own (bosses/NAME) and a label that no function gets to goes with
    the one before it. By address, so a renamed label moves nothing.
It is written from the listing (build/asm/Main.lst, as tools/listing_map.py's), and it is committed: run it again
when symbols.txt's names change.
  py tools/asset_names.py [--listing build/asm/Main.lst] [--assets assets.txt] [--symbols symbols.txt]
                          [--out asset_names.txt] [--report]
--report says, file by file, who names each one.
"""
import argparse
import bisect
import collections
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import program_files  # noqa: E402
from extract_assets import LISTING_NAME  # noqa: E402

LINE = re.compile(r"^(?:\(\d+\))?\s*\d+/\s*([0-9A-F]+)\s*:(.*)$")
TOKEN = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
LABEL = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*):")
SYMBOL_ADDRESS = re.compile(r"[0-9A-F]{6}")
# a label that is no name: its kind and its address
ADDRESSY = re.compile(r"^(TMap|TDat|SSTMap|SSTDat|off|word|byte|stru|dword|unk|data|asc|sub|loc|locret|nullsub|"
	r"AniScr|PAniScr|asLoc|Spr_[0-9A-F]{4}|Seq_BGM|Seq_SE)_[0-9A-F]{4,6}$|^SpriteCollectn$")
OBJECT_DEFINITION = re.compile(r"^obj([0-9A-F]{2})_([A-Za-z0-9_]+)$")
OBJECT_FAMILY = re.compile(r"^[Oo]bj([0-9A-F]{2})$")
SCRIPT = re.compile(r"^(AniScr|PAniScr|asLoc)_")
PLAYER_LIST = "Player_SprList"
PLAYER_SPRITE = re.compile(r"^asPlrSprite\s+\w+\s*,\s*([0-9A-F]+)h?$")
# the themes of the engine's routines: they show any object's sprites, and say nothing of whose they are
ENGINE = ("sprites", "animation_scripts", "objects")
LEVEL_FILE = re.compile(r"^level/\d(?:-\d)?_([A-Za-z0-9]+)\.bin$")
LEVEL_LABEL = re.compile(r"^(?:LvlObj_|Lvl)([A-Z]{2})([0-9])?(?:_|$)")
ART_FILE = re.compile(r"^art/.*\.(map|til|bin)$")
ART_MAP_BIN = {"art/HiddenSonic_TileMap.bin"}   # a tile map kept as words, not as a .map
ZONES = {"NS": "neo_south_island", "SP": "secret_plant", "CC": "cosmic_casino", "AR": "aquatic_relix",
	"SC": "sky_chase", "AB": "aerobase", "GA": "gigantic_angel", "LU": "last_utopia"}
PARTS = {"TileData": "tiles", "Coll": "collision", "BlkPlane1": "plane1", "BlkPlane2": "plane2",
	"BlkTileMap": "blocks", "PalsPlane1": "palettes_plane1", "PalsPlane2": "palettes_plane2",
	"Objects": "objects", "ObjParams": "paths"}
# program_files.py's themes that name a zone, and those of the same thing
THEME_NAMES = {"zone_neo_south_island": "neo_south_island", "zone_secret_plant": "secret_plant",
	"zone_cosmic_casino": "cosmic_casino", "zone_aquatic_relix": "aquatic_relix", "zone_sky_chase": "sky_chase",
	"zone_aerobase": "aerobase", "zone_gigantic_angel": "gigantic_angel", "zone_chaotic_space": "chaotic_space",
	"boss_knuckles": "aquatic_relix", "boss_silver_sonic": "aerobase", "boss_gigantic_angel": "gigantic_angel",
	"boss_last_utopia": "last_utopia", "boss_chaotic_space": "chaotic_space", "special_stage_objects": "special_stage",
	"special_stage_messages": "special_stage", "text": "fonts"}
BOSS_ZONES = {"Boss0": "neo_south_island", "boss0": "neo_south_island", "Boss1": "secret_plant",
	"Boss2": "cosmic_casino"}
# a name's prefix that says its theme, for a file of several themes or that no function gets to (by its label, or by
# the name it takes from its reader)
PREFIX_THEMES = [(re.compile(r"^(SSTDat|SSTMap|Tube)_|^SpcStg|^SS[A-Z]"), "special_stage"),
	(re.compile(r"^Font[LMS]_"), "fonts"), (re.compile(r"^HidSonic_"), "hidden_sonic"),
	(re.compile(r"^ZSel_"), "zone_select"), (re.compile(r"^(LvlCS_|b7_)"), "chaotic_space"),
	(re.compile(r"^Boss6"), "last_utopia")]


def read_listing(path):
	"""({label: address}, {target address: [(referencing address, order)]}, [(address, source)]) of the listing's
	lines of source: a label's definition, every name a line mentions that is a label, and the lines."""
	label_at, lines = {}, []
	with open(path, encoding="latin-1") as f:
		for line in f:
			m = LINE.match(line.rstrip("\n"))
			if not m:
				continue
			address, rest = int(m.group(1), 16), m.group(2)
			if "(MACRO-" in rest[:24]:      # a macro's expansion: the line that calls it names the labels
				continue
			source = re.sub(r'"[^"]*"', "", rest[21:]).split(";")[0].strip()
			if not source:
				continue
			defined = LABEL.match(source)
			if defined:
				label_at.setdefault(defined.group(1), address)
				source = source[defined.end():].strip()
			if source:
				lines.append((address, source))
	references = collections.defaultdict(list)
	order = 0
	for address, source in lines:
		words = source.split(None, 1)
		if len(words) < 2:
			continue
		for token in TOKEN.findall(words[1]):
			if token in label_at:
				order += 1
				references[label_at[token]].append((address, order))
	return label_at, references, lines


class Program:
	"""symbols.txt's functions and data, and who names what in the listing."""

	def __init__(self, symbols_path, references):
		rows = []
		self.listing = {}       # {address: the listing's name of the data label there}
		with open(symbols_path, encoding="latin-1") as f:
			for line in f:
				words = line.partition("#")[0].split()
				if len(words) >= 3 and SYMBOL_ADDRESS.fullmatch(words[0]) and words[1] in ("func", "data"):
					rows.append((int(words[0], 16), words[1], words[2]))
					if words[1] == "data":
						renamed = LISTING_NAME.search(line)
						self.listing.setdefault(int(words[0], 16), renamed.group(1) if renamed else words[2])
		rows.sort()
		self.functions = {address: name for address, kind, name in rows if kind == "func"}
		self.data = {}
		for address, kind, name in rows:
			if kind == "data":
				self.data.setdefault(address, name)
		self.names = {name: address for address, _, name in rows}
		self.starts = sorted({address for address, _, _ in rows})
		self.references = references
		self.themes = program_files.themes(sorted(self.functions), self.functions)

	def holder(self, address):
		"""The function or the data label (kind, address) that has 'address'."""
		k = bisect.bisect_right(self.starts, address) - 1
		start = self.starts[k]
		return ("func" if start in self.functions else "data"), start

	def name(self, kind, address):
		return self.functions[address] if kind == "func" else self.data[address]

	def users(self, address, seen=None):
		"""Every function that gets to 'address' through the tables that point at it, and every table on the way:
		([function addresses], [data addresses])."""
		seen = {address} if seen is None else seen
		functions, tables = [], []
		for at, _ in self.references.get(address, ()):
			kind, start = self.holder(at)
			if kind == "func":
				functions.append(start)
				continue
			if start in seen:
				continue
			seen.add(start)
			tables.append(start)
			more_functions, more_tables = self.users(start, seen)
			functions += more_functions
			tables += more_tables
		return functions, tables

	def theme_of(self, function):
		theme = self.themes[function][0]
		if theme == "bosses":
			name = self.functions[function]
			return next((zone for prefix, zone in BOSS_ZONES.items() if name.startswith(prefix)), "bosses")
		return THEME_NAMES.get(theme, theme)


def level_name(path, label):
	"""A level file's name: levels/ZONE[/actN]/PART."""
	found, level = LEVEL_FILE.match(path), LEVEL_LABEL.match(label)
	if not found or not level:
		sys.exit(f"{path}: {label} does not say its zone")
	act = f"act{level.group(2)}/" if level.group(2) else ""
	return f"levels/{ZONES[level.group(1)]}/{act}{PARTS[found.group(1)]}"


def owner_of(program, address):
	"""(sort key, name) of the table of pointers or the function that names the file at 'address', or None: the
	nearest holder that is a name and no address, walking out through the tables and the callers."""
	direct = sorted(program.references.get(address, ()), key=lambda ref: ref[0])
	wave, seen = [(at, order, at) for at, order in direct], set()
	while wave:
		later = []
		for at, order, site in wave:
			kind, start = program.holder(at)
			name = program.name(kind, start)
			if not ADDRESSY.match(name):
				return (site, order), name, start
			if start in seen:
				continue
			seen.add(start)
			later += [(ref, number, site) for ref, number in program.references.get(start, ())]
		wave = later
	return None


def theme_of_file(program, address, names, others):
	"""The theme of an art file: of the functions that get to it; else by a prefix of its names (its label, then the
	one it takes from its reader), else by the theme of the others of its label's prefix, else 'unowned'."""
	functions, _ = program.users(address)
	themes = {program.theme_of(function) for function in functions}
	if len(themes) == 1:
		return themes.pop()
	for name in names:
		for pattern, theme in PREFIX_THEMES:
			if pattern.match(name):
				return theme
	if themes:
		return "common"
	label = names[0]
	counted = collections.Counter(others.get(label.split("_")[0], []))
	if "_" in label and counted and not ADDRESSY.match(label):
		return counted.most_common(1)[0][0]
	return "unowned"


def owner_of(program, address):
	"""(sort key, name) of the table of pointers or the function that names the file at 'address', or None: the
	nearest holder that is a name and no address, walking out through the tables and the callers."""
	direct = sorted(program.references.get(address, ()), key=lambda ref: ref[0])
	wave, seen = [(at, order, at) for at, order in direct], set()
	while wave:
		later = []
		for at, order, site in wave:
			kind, start = program.holder(at)
			name = program.name(kind, start)
			if not ADDRESSY.match(name):
				return (site, order), name
			if start in seen:
				continue
			seen.add(start)
			later += [(ref, number, site) for ref, number in program.references.get(start, ())]
		wave = later
	return None


def natural(name):
	"""A name's sort key with its numbers as numbers (part_2 before part_10)."""
	return [int(part) if part.isdigit() else part for part in re.split(r"(\d+)", name)]


def mentions(name, kind):
	return re.search(r"TMap|TileMap|Tmap" if kind == "TMap" else r"TData|TileData|Tiles|TDat", name) is not None


def art_names(program, entries, report):
	"""{path: (theme, name, how)} of the art files: tile maps (kind TMap) and tile sets (TData)."""
	files = []
	for address, length, path, label in entries:
		if ART_FILE.match(path):
			kind = "TMap" if path.endswith(".map") or path in ART_MAP_BIN else "TData"
			files.append((address, path, program.data.get(address, label), kind))
	# the themes of the labels that have one, by prefix: for the files that no code names
	others = collections.defaultdict(list)
	for address, path, label, kind in files:
		functions, _ = program.users(address)
		themes = {program.theme_of(function) for function in functions}
		if len(themes) == 1:
			others[label.split("_")[0]].append(next(iter(themes)))

	found, owned = {}, collections.defaultdict(list)
	for address, path, label, kind in files:
		owner = owner_of(program, address)
		if not ADDRESSY.match(label):
			found[path] = (theme_of_file(program, address, [label], others), label, "its label")
		elif owner:
			key, name = owner
			owned[name, kind].append((key, path, theme_of_file(program, address, [label, name], others)))
		else:
			owned["unused", kind].append(((address, 0), path, theme_of_file(program, address, [label], others)))
	for (name, kind), members in owned.items():
		members.sort()
		for index, (_, path, theme) in enumerate(members):
			if name == "unused":
				text = f"unused_{kind}{index:02d}"
			elif len(members) == 1:
				text = name if mentions(name, kind) else f"{name}_{kind}"
			else:
				text = f"{name}_{index}" if mentions(name, kind) else f"{name}_{kind}{index}"
			found[path] = (theme, text, f"read by {name}" if name != "unused" else "no code names it")
	if report:
		for path, (theme, name, how) in sorted(found.items(), key=lambda item: (item[1][0], item[1][1])):
			print(f"{theme:18s} {name:34s} {path:36s} {how}")
	return found


class Sprites:
	"""The sprites' sheets: whose each one is, and the animations that show it."""

	def __init__(self, program, entries, lines):
		self.program = program
		self.files = {address: path for address, _, path, _ in entries if path.endswith(".spr")}
		self.definitions = {}
		for address, name in sorted(program.data.items()):
			found = OBJECT_DEFINITION.match(name)
			if found:
				self.definitions.setdefault(found.group(1), found.group(2))
		self.family_themes = collections.defaultdict(collections.Counter)
		for address, name in program.functions.items():
			self.family_themes[name.split("_")[0]][program.theme_of(address)] += 1
		self.data_starts = sorted(program.data)
		self.player = self.player_list()
		self.player_scripts = collections.defaultdict(list)      # {script: [numbers in Player_SprList]}
		for address, source in lines:
			found = PLAYER_SPRITE.match(source)
			if found:
				self.player_scripts[self.script_of(self.program.holder(address)[1])].append(int(found.group(1), 16))

	def player_list(self):
		"""The sprites of Player_SprList, by their number in it (None where it is none of them)."""
		start = next((address for address, name in self.program.data.items() if name == PLAYER_LIST), None)
		if start is None:
			sys.exit(f"no {PLAYER_LIST} in symbols.txt")
		end = next((address for address in self.program.starts if address > start), start)
		numbered = sorted((at, order, target) for target, found in self.program.references.items() if target in self.files
			for at, order in found if start <= at < end)
		return [target for _, _, target in numbered]

	def script_of(self, start):
		"""The animation script a data label is in: itself, or for a script's loop (asLoc_) the script before it."""
		name = self.program.data.get(start, "")
		if not name.startswith("asLoc_"):
			return start
		k = bisect.bisect_left(self.data_starts, start)
		while k > 0 and self.program.data[self.data_starts[k]].startswith("asLoc_"):
			k -= 1
		return self.data_starts[k]

	def object_name(self, family, theme=None):
		"""A family's sheet: the object's of its definition; for the routines that show something (Show..., Do...,
		Draw...), their theme's; else the family, without a trailing Draw or Init."""
		found = OBJECT_FAMILY.match(family)
		if found:
			return self.definitions.get(found.group(1), family)
		if theme and theme not in ENGINE and re.match(r"(Show|Do|Draw)[A-Z0-9]", family):
			return theme
		return re.sub(r"(?<=.)(Draw|Init)$", "", family)

	def family_theme(self, family):
		counted = self.family_themes.get(family)
		return counted.most_common(1)[0][0] if counted else None

	def resolve(self, kind, start):
		"""(rank, theme, object, the animation's name) of a holder of a sprite: a function, or a table or script. The
		lower the rank, the surer."""
		if kind == "func":
			name = self.program.functions[start]
			theme = self.program.theme_of(start)
			family = name.split("_")[0]
			return (3 if theme in ENGINE else 1), theme, self.object_name(family, theme), name
		name = self.program.data[start]
		functions, tables = self.program.users(start)
		shown = sorted(f for f in set(functions) if self.program.theme_of(f) not in ENGINE)
		reader = self.program.functions[shown[0]] if shown else None
		animation = name if not ADDRESSY.match(name) and not SCRIPT.match(name) else (reader or name)
		for table in [start] + tables:
			found = OBJECT_DEFINITION.match(self.program.data.get(table, ""))
			if found:
				family = f"Obj{found.group(1)}"
				theme = self.family_theme(family) or (self.program.theme_of(shown[0]) if shown else "objects")
				if animation == name and ADDRESSY.match(name):
					animation = found.group(2)
				return 0, theme, found.group(2), animation
		if reader:
			theme = self.program.theme_of(shown[0])
			return 1, theme, self.object_name(reader.split("_")[0], theme), animation
		if not ADDRESSY.match(name):
			return 2, None, name, name
		if functions:
			function = sorted(set(functions))[0]
			family = self.program.functions[function].split("_")[0]
			theme = self.program.theme_of(function)
			return 3, theme, self.object_name(family, theme), self.program.functions[function]
		return 4, None, None, None

	def sheets(self, report):
		"""({sprite's path: (theme, object, frame)}, [(theme, object, animation, [frames])])."""
		shows = collections.defaultdict(list)        # {sprite: [(resolve()'s, holder, referencing address)]}
		for address in self.files:
			for at, order in self.program.references.get(address, ()):
				kind, start = self.program.holder(at)
				if kind == "data":
					if self.program.data[start] == PLAYER_LIST:
						shows[address].append(((-1, "player", "Player", None), start, (at, order)))
						continue
					start = self.script_of(start)
				shows[address].append((self.resolve(kind, start), start, (at, order)))
		owner, frames = {}, collections.defaultdict(dict)        # {(theme, object): {sprite: where it comes first}}
		for address in sorted(self.files):
			ranked = sorted(shows.get(address, ()), key=lambda item: (item[0][0], item[1], item[2]))
			if not ranked or ranked[0][0][2] is None:
				owner[address] = ("unowned", "unused")
				frames[owner[address]][address] = (address, 0)
				continue
			(rank, theme, name, _), start, where = ranked[0]
			theme = theme or self.theme_by_name(name)
			owner[address] = (theme, name)
			frames[owner[address]][address] = (start, where)
		# one sheet an object: an object of two themes takes the first's
		themes = {}
		for theme, name in sorted(frames):
			themes.setdefault(name, theme)
		merged = collections.defaultdict(dict)
		for (theme, name), members in frames.items():
			merged[themes[name], name].update(members)

		names = {}
		for (theme, name), members in merged.items():
			if name == "Player":
				for address in members:
					names[address] = f"Player_f{self.player.index(address)}"
				continue
			ordered = sorted(members, key=lambda address: members[address])
			for number, address in enumerate(ordered):
				names[address] = f"{name}_f{number}"

		# the animations: each holder that shows a sprite of the sheet, in the order it names them
		shown = collections.defaultdict(list)      # {(sheet, animation's name, holder): [(where, frame)]}
		sheet_of = {address: (themes[owner[address][1]], owner[address][1]) for address in self.files}
		for address, found in shows.items():
			for (_, _, _, animation), start, where in found:
				if animation:
					shown[sheet_of[address], animation, start].append((where, names[address]))
		for script, numbers in self.player_scripts.items():
			functions, _ = self.program.users(script)
			animation = self.program.functions[sorted(set(functions))[0]] if functions else "script"
			for number, index in enumerate(numbers):
				if index < len(self.player):
					address = self.player[index]
					shown[sheet_of[address], animation, script].append(((script, number), names[address]))
		counts = collections.Counter((sheet, animation) for sheet, animation, _ in shown)
		numbered, animations = collections.Counter(), []
		for (sheet, animation, start), members in sorted(shown.items(), key=lambda item: (item[0][0], item[0][1], item[0][2])):
			label = animation
			if counts[sheet, animation] > 1:
				label = f"{animation}_{numbered[sheet, animation]}"
				numbered[sheet, animation] += 1
			animations.append((sheet[0], sheet[1], label, [frame for _, frame in sorted(members)]))
		found = {self.files[address]: (*sheet_of[address], names[address]) for address in self.files}
		if report:
			for (theme, name), members in sorted(merged.items()):
				print(f"{theme:18s} {name:28s} {len(members)} frames")
		return found, animations

	def theme_by_name(self, name):
		for pattern, theme in PREFIX_THEMES:
			if pattern.match(name):
				return theme
		return self.family_theme(name.split("_")[0]) or "common"


def theme_folder(theme, name):
	"""The file of a program theme's data, under scripts/, texts/ or data/; 'name' is a function's of that theme."""
	if theme == "bosses":
		found = re.match(r"[Bb]oss([012])", name)
		return f"bosses/boss{found.group(1)}" if found else "bosses/common"
	if theme.startswith("boss_"):
		return "bosses/" + theme[5:]
	if theme.startswith("zone_"):
		return theme[5:]
	return "special_stage" if theme.startswith("special_stage") else theme


def label_theme(program, families, address):
	"""The theme of the listing's data label at 'address', or None when nothing says it."""
	functions, tables = program.users(address)
	for table in [address] + tables:
		found = OBJECT_DEFINITION.match(program.listing.get(table, ""))
		if found:
			family = f"Obj{found.group(1)}"
			if families.get(family):
				return theme_folder(families[family].most_common(1)[0][0], family)
	users = [(function, program.themes[function][0]) for function in sorted(set(functions))]
	users = [(function, theme) for function, theme in users if theme not in ENGINE] or users
	themes = {theme_folder(theme, program.functions[function]) for function, theme in users}
	if themes:
		return themes.pop() if len(themes) == 1 else "common"
	for pattern, theme in PREFIX_THEMES:
		if pattern.match(program.listing[address]):
			return theme
	return None


def label_themes(program):
	"""[(address, theme)] where the theme of the cartridge's data labels changes, by address."""
	families = collections.defaultdict(collections.Counter)
	for address, name in program.functions.items():
		families[name.split("_")[0]][program.themes[address][0]] += 1
	changes = []
	for address in sorted(program.data):
		if not 0x200000 <= address < 0x400000:
			continue
		theme = label_theme(program, families, address)
		if theme and (not changes or changes[-1][1] != theme):
			changes.append((address, theme))
	return changes


def read_assets(path):
	"""[(address, length, path, label)] of assets.txt."""
	entries = []
	with open(path, encoding="latin-1") as f:
		for line in f:
			words = line.split()
			if len(words) >= 4 and not line.startswith("#"):
				entries.append((int(words[0], 16), int(words[1]), words[2], words[3]))
	return entries


SONG_COMMENT = re.compile(r";.*?\b(00[0-9A-F]{2})h? - (.*)$")
SOUND_COMMAND = re.compile(r"PlaySound\s+0*([0-9A-F]+)h$")
SOUND_LOAD = re.compile(r"^LD\s+WA\s*,\s*0*([0-9A-F]+)h$")
SONG_FILE = re.compile(r"^sound/(bgm|se)([0-9A-F]{2})\.bin$")
# the sound test's lists of codes: (the label, the first number it names)
SOUND_TEST_CODES = (("SndTst_MusName", 0x20), ("SndTst_SFXName", 0x80))
VOICES = {"sound/SegaSound.bin": "voices/sega"}


def slug(text):
	"""A comment's words as a file's name, without its code in brackets; '' when it says nothing."""
	text = re.sub(r"\([^)]*\)|\?\?\?|\bSFX\b|plus special flag|\+ Special", " ", text)
	return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")


def players(program, lines):
	"""{number: the first function (by address) that plays it}: an 'LD WA, n' before a call of PlaySound, or a
	script's PlaySound command."""
	found = {}
	for k, (address, source) in enumerate(lines):
		said_it = SOUND_COMMAND.search(source)
		if not said_it:
			loaded = SOUND_LOAD.match(source)
			if not loaded or not any("PlaySound" in later for _, later in lines[k + 1:k + 4]):
				continue
			said_it = loaded
		number = int(said_it.group(1), 16) & 0xFF
		kind, start = program.holder(address)
		if kind == "data":       # (a script's loop labels: the script's own label comes before them)
			labels = sorted(program.data)
			k = bisect.bisect_left(labels, start)
			while k > 0 and "loc_" in program.data[labels[k]]:
				k -= 1
			start = labels[k]
		name = program.functions.get(start) if kind == "func" else program.data.get(start)
		if name:
			found.setdefault(number, name)
	return found


def song_names(path, entries, program, lines):
	"""{path of a song or effect: (music or effects)/NAME} from the listing at 'path'."""
	said = collections.defaultdict(collections.Counter)      # {number: {a comment's name: times}}
	codes, listing = {}, collections.defaultdict(list)
	with open(path, encoding="latin-1") as f:
		for line in f:
			line = line.rstrip("\n")
			found = SONG_COMMENT.search(line)
			if found and slug(found.group(2)):
				said[int(found.group(1), 16)][slug(found.group(2))] += 1
			m = LINE.match(line)
			if not m:
				continue
			source = m.group(2)[21:].split(";")[0].strip()
			defined = LABEL.match(source)
			if defined:
				current = defined.group(1)
				source = source[defined.end():].strip()
			elif not source:
				continue
			if source.startswith("DD"):
				listing[current].extend(word.strip() for word in source[2:].split(","))
			elif defined or source:
				current = None
	for label, first in SOUND_TEST_CODES:
		for number, word in enumerate(listing[label], first):
			codes[number] = word[1:].lower()       # (the string's label: aS_trg says "S_TRG")
	names, unused, played = {}, 0, players(program, lines)
	for _, _, file, _ in entries:
		found = SONG_FILE.match(file)
		if not found:
			continue
		number = int(found.group(2), 16)
		name = said[number].most_common(1)[0][0] if said[number] else codes.get(number)
		if not name and number in played:
			name = slug(re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", played[number]))
		if not name:      # nothing of the program names it or plays it
			name = f"unused_{unused}"
			unused += 1
		names[file] = ("music/" if found.group(1) == "bgm" else "effects/", name, codes.get(number))
	twice = collections.Counter((folder, name) for folder, name, _ in names.values())
	return {file: folder + (f"{name}_{code}" if twice[folder, name] > 1 else name)
		for file, (folder, name, code) in names.items()}


def main():
	parser = argparse.ArgumentParser(description="asset_names.txt: the names of the art and level files.")
	parser.add_argument("--listing", default=os.path.join(ROOT, "build", "asm", "Main.lst"))
	parser.add_argument("--assets", default=os.path.join(ROOT, "assets.txt"))
	parser.add_argument("--symbols", default=os.path.join(ROOT, "symbols.txt"))
	parser.add_argument("--out", default=os.path.join(ROOT, "asset_names.txt"))
	parser.add_argument("--report", action="store_true")
	args = parser.parse_args()

	entries = read_assets(args.assets)
	_, references, lines = read_listing(args.listing)
	program = Program(args.symbols, references)
	art = art_names(program, entries, args.report)
	sprites, animations = Sprites(program, entries, lines).sheets(args.report)

	songs = song_names(args.listing, entries, program, lines)
	rows = {}
	for address, length, path, label in entries:
		if path in songs or path in VOICES:
			rows[path] = (songs.get(path) or VOICES[path], None)
		elif path in sprites:
			theme, name, frame = sprites[path]
			rows[path] = (f"sprites/{theme}/{name}", frame)
		elif path == "sprites/Tiles.bin":
			rows[path] = ("sprites/tiles", None)
		elif path.startswith("level/"):
			rows[path] = (level_name(path, label), None)
		elif path in art:
			theme, name, _ = art[path]
			if path.endswith(".map"):
				rows[path] = (f"maps/{theme}", name)
			elif path in ART_MAP_BIN:
				rows[path] = (f"maps/{theme}/{name}", None)
			else:
				rows[path] = (f"tiles/{theme}/{name}", None)
	taken = {}
	for path, (file, section) in rows.items():
		if (file.lower(), section) in taken:
			sys.exit(f"{path} and {taken[file.lower(), section]} are both {file} {section or ''}")
		taken[file.lower(), section] = path
	for path, (file, section) in rows.items():
		made = section or (file.rsplit("/", 1)[1] if path in art or path in songs or path in VOICES else None)
		if made and made in program.names and program.names[made] != next(a for a, n, p, b in entries if p == path):
			sys.exit(f"{path}: {made} is a name of symbols.txt for another place")
	sections = [section for _, section in rows.values() if section]
	if len(sections) != len(set(sections)):
		sys.exit("two parts have the same name: " + " ".join(sorted({s for s in sections if sections.count(s) > 1})[:20]))

	with open(args.out, "w", encoding="utf-8", newline="\n") as f:
		f.write("# Sonic Pocket Adventure: the names of the art and level files of assets.txt, written by\n"
			"# tools/asset_names.py from AS's listing: names and places only, no game data. Format:\n"
			"# PATH (assets.txt's)  FILE (of assets/, without extension)  [SECTION]\n"
			"# then, a sprite sheet's animations: animation FILE NAME FRAME...\n"
			"# then, the theme of the listing's data from each address up to the next: theme ADDRESS THEME\n")
		for path, (file, section) in sorted(rows.items(), key=lambda item: (item[1][0], natural(item[1][1] or ""))):
			f.write(f"{path} {file}" + (f" {section}" if section else "") + "\n")
		for theme, name, animation, frames in sorted(animations, key=lambda a: (a[0], a[1], natural(a[2]))):
			f.write(f"animation sprites/{theme}/{name} {animation} {' '.join(frames)}\n")
		for address, theme in label_themes(program):
			f.write(f"theme {address:06X} {theme}\n")
	counts = collections.Counter(file.split("/")[0] for file, _ in rows.values())
	print(f"{args.out}: " + ", ".join(f"{count} in {top}/" for top, count in sorted(counts.items())))


if __name__ == "__main__":
	main()
