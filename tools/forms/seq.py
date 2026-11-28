"""
Name:        seq.py
Description: the songs and effects of Sonic Pocket Adventure (the Z80 driver's sequences) as a channel and an event a
             line, and back
Version:     0.1.0
Created:     28-11-2026
Modified:    28-11-2026
Author:      Sebastian Toyos

license:BSD-3-Clause
A sequence file (sound/bgmXX.bin, seXX.bin) is a size word (the length, the channel count - 1 in its top 2 bits),
a word a channel (the chip's channel in its top 2 bits, the stream's offset from the end of the word), the list
LoadSoundGroup replaces with its group's, then the streams. A stream is read as the driver reads it
(tools/sound_driver.py's listing): most significant bit first, each event a kind bit and a wait (1 the last one,
00 and 4 bits, 01 and 8 bits), then a note (1 the last or 0 and 7 bits; 1 the last volume or 0 and 4 bits; a length
coded as the wait) or a command (3 bits and its operand: instrument 5, pitch 7, level 4, volume 4, loop 5, end 0,
tempo 8, call 11, the low 8 first). A loop goes on at the next byte; a call's target is the byte after the one its
operand ends in plus the value; an end ends a subroutine, the channel when no loop is open or the open one loops
forever (0), and closes a counted loop otherwise. The text: "channel C NAME" lines, "list" and its bytes, then
"stream NAME" and its events ("note W N V L", "NAME W X", "end W", "call W TARGET"), the streams named S0, S1, ...
in the order of their starts, which must cover the file with no gap, no overlap and no padding bit set.
seq_from_text builds the bytes back from the text, and seq_to_text returns None unless that round trip gives the
input back.
"""
import struct
import re

NAMES = ["instrument", "pitch", "level", "volume", "loop", "end", "tempo", "call"]
WIDTHS = [5, 7, 4, 4, 5, 0, 8, 11]
_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


class _Reader:
	"""The driver's bit reader (054D): most significant bit first, a byte loaded when the bits run out."""

	def __init__(self, data, at):
		self.data, self.byte, self.left, self.cur = data, at, 0, 0

	def bits(self, n):
		value = 0
		for _ in range(n):
			if self.left == 0:
				if self.byte >= len(self.data):
					raise IndexError
				self.cur = self.data[self.byte]
				self.byte += 1
				self.left = 8
			value = value << 1 | (self.cur >> 7)
			self.cur = (self.cur << 1) & 0xFF
			self.left -= 1
		return value

	def align(self):
		pad = self.cur
		self.left = 0
		return pad


def _length_token(r):
	"""A wait or a length (052A): '=' the last one, 00 and 4 bits, 01 and 8 bits ('NL' when below 16)."""
	if r.bits(1):
		return "="
	if r.bits(1):
		v = r.bits(8)
		return f"{v}L" if v < 16 else str(v)
	return str(r.bits(4))


def _read_stream(data, at, in_call):
	"""One stream from the byte at: (the byte after its end, its lines, its calls' targets), or None."""
	r = _Reader(data, at)
	loops, lines, calls = [], [], []
	while True:
		kind = r.bits(1)
		w = _length_token(r)
		if not kind:
			n = "=" if r.bits(1) else str(r.bits(7))
			v = "=" if r.bits(1) else str(r.bits(4))
			lines.append(f"\tnote {w} {n} {v} {_length_token(r)}")
			continue
		i = r.bits(3)
		if WIDTHS[i] > 8:
			lo = r.bits(8)
			value = r.bits(WIDTHS[i] - 8) << 8 | lo
		else:
			value = r.bits(WIDTHS[i])
		if i == 7:
			calls.append(r.byte + value)
			lines.append(("call", w, r.byte + value))
			continue
		lines.append(f"\t{NAMES[i]} {w}" + ("" if i == 5 else f" {value}"))
		if i == 4:
			loops.append(value)
			if r.align():
				return None
		elif i == 5:
			if in_call or not loops or loops[-1] == 0:
				if r.align():
					return None
				return r.byte, lines, calls
			loops.pop()


def _tok_len(tok):
	"""The (value, bit_count) pieces of a wait or length token, or None if it is not one."""
	if tok == "=":
		return [(1, 1)]
	m = re.fullmatch(r"(\d+)L", tok)
	if m:
		v = int(m.group(1))
		if v < 16:
			return [(0, 1), (1, 1), (v, 8)]
		return None
	m = re.fullmatch(r"\d+", tok)
	if m:
		v = int(tok)
		if v < 16:
			return [(0, 1), (0, 1), (v, 4)]
		if v < 256:
			return [(0, 1), (1, 1), (v, 8)]
	return None


def _tok_val(tok, lo, hi):
	"""A decimal integer in [lo, hi] parsed from tok, or None."""
	m = re.fullmatch(r"-?\d+", tok)
	if not m:
		return None
	v = int(tok)
	if v < lo or v > hi:
		return None
	return v


def _parse_event(tokens, stream_names):
	"""The (value, bit_count) pieces of one event line plus its call target (or None), or None on error."""
	if tokens[0] == "note":
		if len(tokens) != 5:
			return None
		w = _tok_len(tokens[1])
		if w is None:
			return None
		if tokens[2] == "=":
			n = [(1, 1)]
		else:
			v = _tok_val(tokens[2], 0, 127)
			if v is None:
				return None
			n = [(0, 1), (v, 7)]
		if tokens[3] == "=":
			vl = [(1, 1)]
		else:
			v = _tok_val(tokens[3], 0, 15)
			if v is None:
				return None
			vl = [(0, 1), (v, 4)]
		l = _tok_len(tokens[4])
		if l is None:
			return None
		return [(0, 1)] + w + n + vl + l, None
	if tokens[0] == "end":
		if len(tokens) != 2:
			return None
		w = _tok_len(tokens[1])
		if w is None:
			return None
		return [(1, 1)] + w + [(5, 3)], None
	if tokens[0] == "call":
		if len(tokens) != 3:
			return None
		w = _tok_len(tokens[1])
		if w is None:
			return None
		if tokens[2] not in stream_names:
			return None
		return [(1, 1)] + w + [(7, 3)], tokens[2]
	if tokens[0] in NAMES and tokens[0] not in ("end", "call"):
		idx = NAMES.index(tokens[0])
		if idx == 7:
			return None
		if len(tokens) != 3:
			return None
		w = _tok_len(tokens[1])
		if w is None:
			return None
		v = _tok_val(tokens[2], 0, (1 << WIDTHS[idx]) - 1)
		if v is None:
			return None
		return [(1, 1)] + w + [(idx, 3), (v, WIDTHS[idx])], None
	return None


def _clean_lines(lines):
	"""The token lists (comments and blanks removed), or None if lines is not a list of str."""
	if not isinstance(lines, list):
		return None
	out = []
	for line in lines:
		if not isinstance(line, str):
			return None
		toks = line.split("#", 1)[0].split()
		if toks:
			out.append(toks)
	return out


def seq_from_text(lines):
	"""The bytes of the song or effect the text lines describe, or None (see the header)."""
	toks = _clean_lines(lines)
	if toks is None:
		return None
	i = 0
	channels = []
	list_bytes = None
	streams = {}
	stream_order = []
	while i < len(toks):
		t = toks[i]
		if t[0] == "channel":
			if len(t) != 3:
				return None
			c = _tok_val(t[1], 0, 3)
			if c is None or not _NAME_RE.match(t[2]):
				return None
			channels.append((c, t[2]))
			i += 1
		elif t[0] == "list":
			if list_bytes is not None:
				return None
			lb = []
			for tok in t[1:]:
				m = re.fullmatch(r"0[xX][0-9A-Fa-f]{1,2}", tok)
				if m:
					v = int(tok, 16)
				else:
					m2 = re.fullmatch(r"\d+", tok)
					if not m2:
						return None
					v = int(tok)
				if v > 255:
					return None
				lb.append(v)
			list_bytes = lb
			i += 1
		elif t[0] == "stream":
			if len(t) != 2 or not _NAME_RE.match(t[1]) or t[1] in streams or list_bytes is None:
				return None
			streams[t[1]] = []
			stream_order.append(t[1])
			i += 1
		elif stream_order:
			# An event line of the stream above it, parsed once every stream's name is known.
			streams[stream_order[-1]].append(t)
			i += 1
		else:
			return None
	if list_bytes is None or not 1 <= len(channels) <= 4:
		return None
	for _, name in channels:
		if name not in streams:
			return None
	stream_names = set(stream_order)
	for name in stream_order:
		if not streams[name]:
			return None
		events = []
		for t in streams[name]:
			res = _parse_event(t, stream_names)
			if res is None:
				return None
			events.append(res)
		streams[name] = events
	header_size = 2 + 2 * len(channels)
	list_size = len(list_bytes)
	# Compute the bit length of each stream (including padding after loops and at the end).
	stream_bits = {}
	for name in stream_order:
		bits = 0
		for event, target in streams[name]:
			for _val, count in event:
				bits += count
			if target is not None:
				bits += 11  # the call's operand, written apart once its value is known
			# Pad after a loop event to the next byte boundary.
			if any(v == 4 and c == 3 for v, c in event):
				pad = (8 - bits % 8) % 8
				bits += pad
		# Pad at the end of the stream.
		pad = (8 - bits % 8) % 8
		bits += pad
		stream_bits[name] = bits
	total_size = header_size + list_size + sum(b // 8 for b in stream_bits.values())
	if total_size >= 16384:
		return None
	# Compute the byte offset of each stream.
	starts = {}
	pos = header_size + list_size
	for name in stream_order:
		starts[name] = pos
		pos += stream_bits[name] // 8
	# Build the output buffer.
	buf = bytearray(total_size)
	struct.pack_into("<H", buf, 0, total_size | ((len(channels) - 1) << 14))
	for idx, (c, name) in enumerate(channels):
		offset = starts[name] - (4 + 2 * idx)
		if offset < 0 or offset > 16383:
			return None
		struct.pack_into("<H", buf, 2 + 2 * idx, (c << 14) | offset)
	buf[header_size:header_size + list_size] = bytes(list_bytes)
	# Write each stream bit by bit.
	for name in stream_order:
		s_start = starts[name]
		bit_pos = 0
		for event, target in streams[name]:
			# Determine whether this is a call event so we can compute the operand value.
			if target is not None:
				# The 11-bit operand starts after the 3-bit command index.
				# Position before the 11 bits = bit_pos + sum of bits already in this event up to and including (7,3).
				# The (7,3) is the last piece in the event list for a call.
				operand_start = bit_pos + sum(c for _v, c in event)
				operand_end = operand_start + 11
				last_bit = operand_end - 1
				byte_idx = last_bit // 8
				value = starts[target] - (s_start + byte_idx + 1)
				if value < 0 or value > 2047:
					return None
				lo = value & 0xFF
				hi = value >> 8
				# Write the event pieces, replacing the (7,3) with the full operand.
				for v, c in event:
					for b in range(c):
						if v >> (c - 1 - b) & 1:
							buf[s_start + (bit_pos + b) // 8] |= 1 << (7 - (bit_pos + b) % 8)
					bit_pos += c
				# Write the 11-bit operand.
				for b in range(8):
					if lo >> (7 - b) & 1:
						buf[s_start + (bit_pos + b) // 8] |= 1 << (7 - (bit_pos + b) % 8)
				bit_pos += 8
				for b in range(3):
					if hi >> (2 - b) & 1:
						buf[s_start + (bit_pos + b) // 8] |= 1 << (7 - (bit_pos + b) % 8)
				bit_pos += 3
			else:
				for v, c in event:
					for b in range(c):
						if v >> (c - 1 - b) & 1:
							buf[s_start + (bit_pos + b) // 8] |= 1 << (7 - (bit_pos + b) % 8)
					bit_pos += c
			# Pad after a loop event.
			if any(v == 4 and c == 3 for v, c in event):
				pad = (8 - bit_pos % 8) % 8
				bit_pos += pad
	# Verify the total bits written match the computed size.
	return bytes(buf)


def seq_to_text(data):
	"""The text lines of a song or effect, or None if its bytes are not the driver's streams (see the header)."""
	if not isinstance(data, (bytes, bytearray)):
		return None
	try:
		size, = struct.unpack_from("<H", data)
		count = (size >> 14) + 1
		if size & 0x3FFF != len(data):
			return None
		words = struct.unpack_from(f"<{count}H", data, 2)
		channel_starts = [2 + 2 * i + 2 + (w & 0x3FFF) for i, w in enumerate(words)]
		first = 2 + 2 * count
		starts = {s: False for s in channel_starts}
		done = {}
		todo = sorted(starts)
		while todo:
			s = todo.pop(0)
			if s in done:
				continue
			got = _read_stream(data, s, starts[s])
			if got is None:
				return None
			done[s] = got
			for c in got[2]:
				if c not in starts:
					starts[c] = True
					todo.append(c)
			todo.sort()
	except (IndexError, struct.error):
		return None
	order = sorted(done)
	if not order or order[0] < first:
		return None
	cover = order[0]
	for s in order:
		if s != cover:
			return None
		cover = done[s][0]
	if cover != len(data):
		return None
	name = {s: f"S{i}" for i, s in enumerate(order)}
	lines = [f"channel {w >> 14} {name[s]}" for w, s in zip(words, channel_starts)]
	lines.append("list" + "".join(f" 0x{b:02X}" for b in data[first:order[0]]))
	for s in order:
		lines.append(f"stream {name[s]}")
		for line in done[s][1]:
			lines.append(f"\tcall {line[1]} {name[line[2]]}" if isinstance(line, tuple) else line)
	if seq_from_text(lines) != bytes(data):
		return None
	return lines
