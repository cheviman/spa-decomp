"""
Name:        order.py
Description: which sections of the forms their readers go on from into the next one, as their last line says
Version:     0.1.0
Created:     29-11-2026
Modified:    29-11-2026
Author:      Sebastian Toyos

license:BSD-3-Clause
A script, a list or a text of Sonic Pocket Adventure (Neo Geo Pocket Color) with no end of its own goes on into what
the cartridge has next: the two sections must stay one after the other. What ends each kind, from its reader:
  script      asEnd, asJump, and a wait of 0 (asWait, asSpriteWait), which lasts forever (as1_SpriteWait, as3_Wait);
  hitbox      HitBoxEnd (CheckCollision);
  spcstg      ssEnd, ssJump, ssReturn (DoSpcStgScript);
  boss6       a command with a delay of 0 (DoBoss6Script);
  boss6spin   sb6sEnd, sb6sJump (DoBoss6sScript);
  text        a "text" line, its 00; a "part" line goes on (PrintText);
  moves, palette_script, tube   a jump: "again" or "jump" (Boss4_NextMove, Boss2_PalScript, DoSSTubeScript).
Where the program goes on for another reason (a copy longer than its file, a header in front of its data), it is
tools/forms/follows.txt that says it, and why.
"""

import os

ENDS = {
	"script": ("asEnd", "asJump"),
	"hitbox": ("HitBoxEnd",),
	"spcstg": ("ssEnd", "ssJump", "ssReturn"),
	"boss6": (),
	"boss6spin": ("sb6sEnd", "sb6sJump"),
	"text": ("text",),
	"moves": ("again",),
	"palette_script": ("jump",),
	"tube": ("jump",),
}
WAITS = {"script": ("asWait", "asSpriteWait"), "boss6": ("sb6Command",)}


def goes_on(kind, lines):
	"""Whether the reader of a section of 'kind' goes on past its last line (its lines with no header or comment)."""
	if kind not in ENDS:
		return False
	commands = [line.split() for line in lines if line.split()[0] not in ("unread", "fill")]
	if not commands or len(commands) < len(lines) and lines[-1].split()[0] == "unread":
		return False      # (what comes after a section's end is there for no reader)
	last = commands[-1]
	if last[0] in WAITS.get(kind, ()) and last[1] == "0":
		return False
	return last[0] not in ENDS[kind]


def sections_of(lines):
	"""[(kind, name, its lines)] of a form's text: a header line that starts at the first column, the rest
	indented."""
	found = []
	for line in lines:
		line = line.partition("#")[0].rstrip()
		if not line:
			continue
		if line[0] not in " \t":
			kind, _, name = line.partition(" ")
			found.append((kind, name.strip(), []))
		elif found:
			found[-1][2].append(line.strip())
	return found


def read_follows(path=None):
	"""follows.txt: [(first, second, why)], the addresses where the two start."""
	path = path or os.path.join(os.path.dirname(os.path.abspath(__file__)), "follows.txt")
	found = []
	with open(path, encoding="utf-8") as f:
		for number, line in enumerate(f, 1):
			text, _, why = line.partition("#")
			words = text.split()
			if not words:
				continue
			if len(words) != 2 or not why.strip():
				raise ValueError(f"{path}:{number}: not FIRST SECOND  # why")
			found.append((int(words[0], 16), int(words[1], 16), why.strip()))
	return found
