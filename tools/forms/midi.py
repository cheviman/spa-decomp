"""
Name:        midi.py
Description: a song or effect (forms/seq.py's lines) as a MIDI file that plays it and, beside it, the text of what
             MIDI cannot hold; and back
Version:     0.1.1
Created:     10-12-2026
Modified:    10-12-2026
Author:      Sebastian Toyos

license:BSD-3-Clause
The MIDI file (format 1) plays the song as the Z80 driver does: a track a channel, loops and subroutines run out (a
loop that goes on forever once), a MIDI tick a step of the driver's sequencer (48 a quarter, and the driver's tempo T
is a quarter of 61250000/T microseconds: its timer is at 12000/49 Hz and a step is 625 of 2T a tick). In it, with
their times, are all the values:
  note           a note: C2 + 12 * its high hex digit + its low one (the driver's periods are C2's octave, shifted);
                 velocity 127 - 8 * its attenuation (1 for 15, silence); it ends where the driver releases it (notes
                 whose lengths add up overlap)
  instrument     program change
  pitch          pitch bend, a range of 12 semitones (set at the start of each track)
  level          pan (CC10): the side the driver attenuates, and by how much
  volume         channel volume (CC7), 127 - 8 * the attenuation
  tempo          set tempo (track 1), with a marker "tempo" in the channel's track
  loop, end, call  markers ("loop 2", "end", "call S1"), for their times
The noise channel (the chip's 3) is MIDI channel 10, its notes mapped the same way.

The text has the driver's streams, a line an event in the order they run, as forms/seq.py writes them with each value
that comes from the MIDI as "*" and each time as "*" or "=": "=" repeats the last one where the MIDI says so too (a
command's "=" is no wait), else the MIDI's is written. What has no time in the MIDI keeps it as a number: a call, a
subroutine's end and a stream's last end take none. Loop counts, call targets, lengths of 0 (a note that goes on),
the channels and the instrument list are the text's.

A line that runs more than once (a loop, a subroutine) takes its values from the first time, and every other time must
have the same: editing one pass in the MIDI and not the rest is an error. So is a note, a tempo, a controller or a
marker of the MIDI that no line of the text takes: nothing of an edit is dropped. A value the driver does not have (a
velocity, a pan, a tempo) is the nearest one it has.
"""
import collections
import math
import struct

PPQ = 48
TEMPO_BASE = 61250000          # microseconds a quarter at the driver's tempo 1
DEFAULT_TEMPO = 120            # the driver's at a song's start, and the effects'
BEND_RANGE = 12
PAN = [64, 65, 55, 73, 46, 82, 37, 91, 28, 100, 19, 109, 10, 118, 0, 127]      # by the level's value
VALUES = ("instrument", "pitch", "level", "volume", "tempo")
NOTE_BASE = 36                 # C2
RPN = (6, 38, 100, 101)        # the controllers that set the pitch bend's range


def _bend(value):
	"""The 14-bit pitch bend of a pitch command's value (0-127; 64 is none)."""
	period = (256 - 2 * (value - 64)) if value >= 64 else (256 + 4 * (64 - value))
	return 8192 + round(-12 * math.log2(period / 256) / BEND_RANGE * 8191)


BENDS = [_bend(value) for value in range(128)]


def _velocity(v):
	return 1 if v == 15 else 127 - 8 * v


def _attenuation(velocity):
	return 15 if velocity <= 8 else min(14, max(0, round((127 - velocity) / 8)))


def _nearest(table, value):
	return min(range(len(table)), key=lambda k: abs(table[k] - value))


def _parse(lines):
	"""(the head lines, [(channel, stream)], {stream: [words]}, [stream names in order]) of seq.py's lines."""
	head, channels, streams, order, current = [], [], {}, [], None
	for line in lines:
		words = line.partition("#")[0].split()
		if not words:
			continue
		if words[0] == "channel" and len(words) == 3:
			channels.append((int(words[1]), words[2]))
			head.append(" ".join(words))
		elif words[0] == "list":
			head.append(" ".join(words))
		elif words[0] == "stream" and len(words) == 2:
			order.append(words[1])
			current = streams[words[1]] = []
		elif current is None:
			raise ValueError(f"'{line.strip()}' before any stream")
		else:
			current.append(words)
	return head, channels, streams, order


def _walk(streams, start):
	"""The lines of a channel as the driver runs them from stream 'start': ((stream, index), words, 0 or 1 in a
	subroutine, whether time passes after it)."""
	loops, back, stream, i = [], None, start, 0
	for _ in range(1000000):
		if stream not in streams or i >= len(streams[stream]):
			raise ValueError(f"stream {stream} has no line {i + 1}: no end before it")
		words, key = streams[stream][i], (stream, i)
		i += 1
		sub = 1 if back else 0
		if words[0] == "loop":
			loops.append([int(words[2]) or 255, i])
			yield key, words, sub, True
		elif words[0] == "call":
			if back:
				raise ValueError(f"stream {stream}: a call in a subroutine")
			yield key, words, sub, False
			back, stream, i = (stream, i), words[2], 0
		elif words[0] == "end":
			if back:
				yield key, words, sub, False
				(stream, i), back = back, None
			elif not loops or loops[-1][0] == 255:
				yield key, words, sub, False
				return
			else:
				yield key, words, sub, True
				loops[-1][0] -= 1
				if loops[-1][0]:
					i = loops[-1][1]
				else:
					loops.pop()
		else:
			yield key, words, sub, True
	raise ValueError("a loop that does not end")


class _State:
	"""What a channel's "=" repeats."""

	def __init__(self):
		self.wait = [None, None]      # a stream's and a subroutine's: the last wait given
		self.note = self.volume = self.length = None
		self.release = 0              # the step the last note's length runs out at


def _marker(words):
	return {"loop": f"loop {words[2] if len(words) > 2 else ''}", "end": "end", "call": f"call {words[-1]}",
		"tempo": "tempo"}[words[0]]


def _variable_length(value):
	out = [value & 0x7F]
	while value > 0x7F:
		value >>= 7
		out.append(0x80 | value & 0x7F)
	return bytes(reversed(out))


def _meta(kind, data):
	return bytes((0xFF, kind)) + _variable_length(len(data)) + data


def _track(events):
	"""A track chunk of [(tick, order, bytes)]."""
	out, last = bytearray(), 0
	for tick, _, data in sorted(events, key=lambda event: (event[0], event[1])):
		out += _variable_length(tick - last) + data
		last = tick
	out += _variable_length(0) + _meta(0x2F, b"")
	return b"MTrk" + struct.pack(">I", len(out)) + bytes(out)


def seq_to_midi(lines, title):
	"""(the MIDI file's bytes, the text's lines) of a song or effect's lines (forms/seq.py), or None when they do not
	come back the same."""
	try:
		head, channels, streams, order = _parse(lines)
		tracks, tempos, timed = [], [], {}
		for chip, start in channels:
			state, tick, events, notes, count = _State(), 0, [], [], 0
			channel = 9 if chip == 3 else chip
			for key, words, sub, passes in _walk(streams, start):
				kind, wait = words[0], words[1]
				timed[key] = passes
				if wait == "=":
					gap = (state.wait[sub] or 0) if kind == "note" else 0
				else:
					gap = state.wait[sub] = int(wait.rstrip("L"))
				count += 1
				place = 2 * count      # (the order in a tick: a note's off before what starts at it)
				if kind == "note":
					state.note = state.note if words[2] == "=" else int(words[2])
					state.volume = state.volume if words[3] == "=" else int(words[3])
					state.length = state.length if words[4] == "=" else int(words[4].rstrip("L"))
					length, tied = state.length or 0, state.release > tick
					state.release = state.release + length if tied else tick + length
					note = state.note or 0
					pitch = NOTE_BASE + 12 * (note >> 4) + (note & 15)
					notes.append([tick, place, pitch, state.release if length or tied else None])
					events.append((tick, place, bytes((0x90 | channel, pitch, _velocity(state.volume or 0)))))
				elif kind == "instrument":
					events.append((tick, place, bytes((0xC0 | channel, int(words[2])))))
				elif kind == "pitch":
					bend = BENDS[int(words[2])]
					events.append((tick, place, bytes((0xE0 | channel, bend & 0x7F, bend >> 7))))
				elif kind == "level":
					events.append((tick, place, bytes((0xB0 | channel, 10, PAN[int(words[2])]))))
				elif kind == "volume":
					events.append((tick, place, bytes((0xB0 | channel, 7, 127 - 8 * int(words[2])))))
				else:
					if kind == "tempo":
						tempos.append((tick, len(tempos), _meta(0x51, round(TEMPO_BASE / int(words[2])).to_bytes(3, "big"))))
					events.append((tick, place, _meta(0x06, _marker(words).encode("ascii"))))
				if passes:
					tick += gap
			for k, (on, place, pitch, off) in enumerate(notes):
				if off is None:       # a length of 0 goes on to the next note, or to the channel's end
					off = notes[k + 1][0] if k + 1 < len(notes) else tick
				events.append((off, place + 1 if off == on else -1, bytes((0x80 | channel, pitch, 0))))
			setup = [_meta(0x03, f"channel {chip}: {start}".encode("ascii"))]
			if any(data[0] & 0xF0 == 0xE0 for _, _, data in events):
				setup += [bytes((0xB0 | channel, control, value)) for control, value in ((101, 0), (100, 0), (6, BEND_RANGE))]
			events += [(0, -1000 + k, data) for k, data in enumerate(setup)]
			tracks.append(_track(events))
		if not any(tick == 0 for tick, _, _ in tempos):
			tempos.append((0, -1, _meta(0x51, round(TEMPO_BASE / DEFAULT_TEMPO).to_bytes(3, "big"))))
		first = _track([(0, -1000, _meta(0x03, title.encode("ascii")))] + tempos)
		midi = b"MThd" + struct.pack(">IHHH", 6, 1, 1 + len(tracks), PPQ) + first + b"".join(tracks)

		text = list(head)
		for name in order:
			text.append(f"stream {name}")
			for index, words in enumerate(streams[name]):
				kind, wait = words[0], words[1]
				if timed.get((name, index), True):
					wait = "=" if wait == "=" else "*L" if wait.endswith("L") else "*"
				if kind == "note":
					note, volume, length = words[2:5]
					note = "=" if note == "=" else "*"
					volume = "=" if volume == "=" else "*"
					length = length if length in ("=", "0") else "*L" if length.endswith("L") else "*"
					text.append(f"\t{kind} {wait} {note} {volume} {length}")
				elif kind in VALUES:
					text.append(f"\t{kind} {wait} *")
				else:
					text.append("\t" + " ".join([kind, wait] + words[2:]))
		if seq_from_midi(midi, text) != _canonical(lines):
			return None
		return midi, text
	except (ValueError, KeyError, IndexError, TypeError, OverflowError):
		return None


def _canonical(lines):
	head, _, streams, order = _parse(lines)
	return head + [line for name in order for line in [f"stream {name}"] + ["\t" + " ".join(w) for w in streams[name]]]


def _read_track(data):
	"""[(tick, status, bytes)] of a track chunk's data; a meta event's status is 0x100 + its type."""
	events, at, tick, status = [], 0, 0, 0

	def number():
		nonlocal at
		value = 0
		while True:
			byte = data[at]
			at += 1
			value = value << 7 | byte & 0x7F
			if not byte & 0x80:
				return value

	while at < len(data):
		tick += number()
		if data[at] & 0x80:
			status = data[at]
			at += 1
		if status == 0xFF:
			kind = data[at]
			at += 1
			length = number()
			events.append((tick, 0x100 + kind, data[at:at + length]))
			at += length
		elif status in (0xF0, 0xF7):
			length = number()
			at += length
		elif status >= 0x80:
			length = 1 if status & 0xF0 in (0xC0, 0xD0) else 2
			events.append((tick, status, data[at:at + length]))
			at += length
		else:
			raise ValueError("a data byte with no status")
	return events


def _read_midi(midi):
	"""([a channel's track: {kind: deque}], deque of tempos) of a MIDI file; the first track is the tempo map's."""
	if midi[:4] != b"MThd":
		raise ValueError("not a MIDI file")
	size, form, count, division = struct.unpack_from(">IHHH", midi, 4)
	if division != PPQ or form != 1:
		raise ValueError(f"a format 1 file of {PPQ} ticks a quarter is wanted, and it is format {form} of {division}")
	at, chunks = 8 + size, []
	while at + 8 <= len(midi):
		name, length = midi[at:at + 4], struct.unpack_from(">I", midi, at + 4)[0]
		if name == b"MTrk":
			chunks.append(_read_track(midi[at + 8:at + 8 + length]))
		at += 8 + length
	tempos = sorted(((tick, int.from_bytes(data, "big")) for track in chunks for tick, status, data in track
		if status == 0x151), key=lambda item: item[0])      # (0x151: the meta event of a tempo)
	tracks = []
	for track in chunks[1:]:
		found, sounding = collections.defaultdict(collections.deque), collections.defaultdict(collections.deque)
		for tick, status, data in track:
			kind = status & 0xF0 if status < 0x100 else status
			if kind == 0x90 and data[1]:
				note = [tick, data[0], data[1], None]
				found["note"].append(note)
				sounding[data[0]].append(note)
			elif kind in (0x80, 0x90):
				if sounding[data[0]]:
					sounding[data[0]].popleft()[3] = tick
			elif kind == 0xC0:
				found["instrument"].append((tick, data[0]))
			elif kind == 0xE0:
				found["pitch"].append((tick, data[0] | data[1] << 7))
			elif kind == 0xB0 and data[0] in (7, 10):
				found["volume" if data[0] == 7 else "level"].append((tick, data[1]))
			elif (kind == 0xB0 and data[0] not in RPN) or kind in (0xA0, 0xD0):
				found["controller"].append((tick, data[0]))
			elif kind == 0x106:
				found["marker"].append((tick, data.decode("ascii", "replace")))
		tracks.append(found)
	by_tick = collections.defaultdict(collections.deque)
	for tick, microseconds in tempos:
		by_tick[tick].append(microseconds)
	return tracks, by_tick


def seq_from_midi(midi, text):
	"""The lines of forms/seq.py that the MIDI file and its text give, or a str saying why there are none."""
	try:
		head, channels, streams, order = _parse(text)
		tracks, tempos = _read_midi(midi)
		if len(tracks) != len(channels):
			return f"{len(tracks)} tracks after the tempo's, and the text has {len(channels)} channels"
		built, tempo_at_start = {}, False

		def settle(key, field, token, where):
			if built.setdefault(key, {}).setdefault(field, token) != token:
				raise ValueError(f"{where}: its line (stream {key[0]}, event {key[1] + 1}) was {built[key][field]} in "
					f"an earlier pass and is {token} here: every pass of a loop or subroutine must be the same")

		for number, ((chip, start), found) in enumerate(zip(channels, tracks)):
			state, last = _State(), None      # last: (key, words, sub, passes, tick) of the line before
			for key, words, sub, passes in list(_walk(streams, start)) + [(None, None, 0, False)]:
				if key is None:
					tick = None
				else:
					kind = words[0]
					queue = found["note" if kind == "note" else kind if kind in VALUES and kind != "tempo" else "marker"]
					where = f"channel {chip} (track {number + 2}), {kind}"
					if not queue:
						return f"{where}: the text has one more than the track, after tick {last[4] if last else 0}"
					event = queue.popleft()
					tick = event[0]
					where += f" at tick {tick}"
				if last is not None:
					before, line, level, timed, then = last
					wait, command = line[1], line[0] != "note"
					if timed:
						gap = (tick if tick is not None else then) - then
						if gap < 0 or gap > 255:
							return f"channel {chip}: {gap} ticks between the events at ticks {then} and {tick}"
						repeats = 0 if command else state.wait[level]
						token = "=" if wait == "=" and gap == (repeats or 0) else f"{gap}L" if wait == "*L" else str(gap)
						settle(before, 1, token, f"channel {chip} at tick {then}")
						if token != "=":
							state.wait[level] = gap
					else:
						if tick is not None and tick != then:
							return (f"channel {chip}: the {line[0]} at tick {then} takes no time, and what follows is at "
								f"tick {tick}")
						settle(before, 1, wait, f"channel {chip} at tick {then}")
						if wait != "=":
							state.wait[level] = int(wait.rstrip("L"))
				elif key is not None and tick != 0:
					return f"{where}: the channel's first event must be at tick 0"
				if key is None:
					break
				if kind == "note":
					_, pitch, velocity, off = event
					note = pitch - NOTE_BASE
					note = note // 12 << 4 | note % 12
					if not 0 <= note <= 127:
						return f"{where}: a note below C2 or above what the driver has"
					volume = _attenuation(velocity)
					for field, token, value, repeats in ((2, words[2], note, state.note), (3, words[3], volume, state.volume)):
						keep = token == "=" and (repeats is None or value == repeats)
						settle(key, field, "=" if keep else str(value), where)
					if built[key][2] != "=":
						state.note = note
					if built[key][3] != "=":
						state.volume = volume
					if off is None:
						return f"{where}: a note with no end"
					tied = state.release > tick
					length = off - (state.release if tied else tick)
					token = words[4]
					if token == "0":
						settle(key, 4, "0", where)
						state.length = 0
					elif token == "=" and (not state.length or length == state.length):
						settle(key, 4, "=", where)
					else:
						if not 1 <= length <= 255:
							return f"{where}: a length of {length} steps (1 to 255)"
						settle(key, 4, f"{length}L" if token == "*L" else str(length), where)
						state.length = length
					state.release = (state.release if tied else tick) + (state.length or 0)
				elif kind in VALUES:
					if kind == "tempo":
						if event[1] != "tempo":
							return f"{where}: the marker is '{event[1]}', and the text has a tempo here"
						if not tempos.get(tick):
							return f"{where}: no set tempo at its tick"
						value = round(TEMPO_BASE / tempos[tick].popleft())
						tempo_at_start |= tick == 0
					elif kind == "pitch":
						value = _nearest(BENDS, event[1])
					elif kind == "level":
						value = _nearest(PAN, event[1])
					elif kind == "volume":
						value = min(15, max(0, round((127 - event[1]) / 8)))
					else:
						value = event[1]
					settle(key, 2, str(value), where)
				elif event[1] != _marker(words):
					return f"{where}: the marker is '{event[1]}', and the text has '{_marker(words)}' here"
				last = (key, words, sub, passes, tick)
			left = {kind: len(queue) for kind, queue in found.items() if queue}
			if left:
				return (f"channel {chip} (track {number + 2}): events the text has no line for: "
					+ ", ".join(f"{count} {kind}" for kind, count in sorted(left.items())))

		# what is left of the tempo map: only the driver's own tempo at the start, where no line gives one
		left = [(tick, value) for tick, values in sorted(tempos.items()) for value in values]
		if left and (tempo_at_start or left != [(0, round(TEMPO_BASE / DEFAULT_TEMPO))]):
			return "tempos the text has no line for, at ticks " + ", ".join(str(tick) for tick, _ in left)

		lines = list(head)
		for name in order:
			lines.append(f"stream {name}")
			for index, words in enumerate(streams[name]):
				fields = built.get((name, index), {})
				lines.append("\t" + " ".join(fields.get(k, word) for k, word in enumerate(words)))
		return lines
	except (ValueError, KeyError, IndexError, TypeError, struct.error) as error:
		return str(error) or type(error).__name__
