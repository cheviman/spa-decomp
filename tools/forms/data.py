"""
Name:        data.py
Description: the listing's pointer tables, sound groups, sequence headers and the driver's instrument data as text
             lines, and back
Version:     0.3.0
Created:     28-11-2026
Modified:    29-11-2026
Author:      Sebastian Toyos

license:BSD-3-Clause
This module converts runs of consecutive labels in a Sonic Pocket Adventure cartridge (tables of
pointers, sound groups read by LoadSoundGroup, sequence headers, and the sound driver's
instrument data) into a list of text lines and back to the original bytes, for the asset tools
of a decompilation.  The text form lists each section with a header line and indented body
lines; addresses are resolved to names where possible, and every line's length in bytes is
determined by its tokens so that the sections' addresses can be recovered from the layout
alone.
"""

import re

_HEX_BYTE_RE = re.compile(r"0x[0-9A-Fa-f]{2}")
_HEX_WORD_RE = re.compile(r"0x[0-9A-Fa-f]{4}")
_HEX_LONG_RE = re.compile(r"0x[0-9A-Fa-f]{8}")
_HEX_ANY_RE = re.compile(r"0x[0-9A-Fa-f]+")
_DEC_RE = re.compile(r"-?[0-9]+")
_NAME_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
# The lines that hold a pointer: its bytes, and what they are of the address it names (a "rel" one, its distance from
# the section's start).
_POINTERS = {"ptr": (4, "address"), "sequence": (4, "address"), "tri": (3, "address"), "low": (2, "low"),
	"rel": (2, "section")}
_KINDS = ("pointers", "sndgrp", "seq", "insdata")


def _strip_comment(line):
	"""Return the line with everything from the first '#' to the end removed."""
	idx = line.find("#")
	if idx < 0:
		return line
	return line[:idx]


def _parse_byte(tok):
	"""Parse a byte token (0xNN or decimal 0-255) and return the int, or None."""
	if _HEX_BYTE_RE.fullmatch(tok):
		return int(tok, 16)
	if _DEC_RE.fullmatch(tok):
		v = int(tok)
		if 0 <= v <= 255:
			return v
	return None


def _parse_word(tok):
	"""Parse a word token (0xNNNN) and return the int, or None."""
	if _HEX_WORD_RE.fullmatch(tok):
		return int(tok, 16)
	return None


def _parse_long(tok):
	"""Parse a long token (0xNNNNNNNN) and return the int, or None."""
	if _HEX_LONG_RE.fullmatch(tok):
		return int(tok, 16)
	return None


def _parse_hex_any(tok):
	"""Parse a hex token of any digit count (0xHEX) and return the int, or None."""
	if _HEX_ANY_RE.fullmatch(tok):
		return int(tok, 16)
	return None


def _fmt_byte(v):
	"""Format a byte as 0xNN."""
	return "0x%02X" % v


def _fmt_word(v):
	"""Format a word as 0xNNNN."""
	return "0x%04X" % v


def _fmt_long(v):
	"""Format a long as 0xNNNNNNNN."""
	return "0x%08X" % v


def _bytes_lines(chunk):
	"""Split a bytes object into lines of up to 16 bytes, each a bytes line."""
	lines = []
	i = 0
	while i < len(chunk):
		part = chunk[i:i + 16]
		toks = [_fmt_byte(b) for b in part]
		lines.append("\tbytes " + " ".join(toks))
		i += 16
	return lines


def _find_tail_fill(chunk):
	"""Find a trailing run of 64 or more identical bytes; return (body, fill_value, fill_count) or None."""
	n = len(chunk)
	if n < 64:
		return None
	v = chunk[n - 1]
	c = 1
	while c < n and chunk[n - 1 - c] == v:
		c += 1
	if c >= 64:
		return chunk[:n - c], v, c
	return None


def _resolve(v, sections, names):
	"""Resolve an address v to a name using sections and names, or return None."""
	for addr, name, _kind in sections:
		if v == addr:
			return name
	if v in names:
		return names[v]
	return None


def _resolve_plus(v, sections, names):
	"""Resolve v with an offset: exact name, or NAME+0xK if within 0x3FF of a known address below v."""
	r = _resolve(v, sections, names)
	if r is not None:
		return r
	best_a = None
	for addr, _name, _kind in sections:
		if addr < v:
			if best_a is None or addr > best_a:
				best_a = addr
	for a in names:
		if a < v:
			if best_a is None or a > best_a:
				best_a = a
	if best_a is not None and v - best_a <= 0x3FF:
		nm = _resolve(best_a, sections, names)
		if nm is not None:
			return "%s+0x%X" % (nm, v - best_a)
	return None


def _u16(chunk, off):
	"""Read a little-endian u16 from chunk at off, or None if not enough bytes."""
	if off + 2 > len(chunk):
		return None
	return chunk[off] | (chunk[off + 1] << 8)


def _u32(chunk, off):
	"""Read a little-endian u32 from chunk at off, or None if not enough bytes."""
	if off + 4 > len(chunk):
		return None
	return chunk[off] | (chunk[off + 1] << 8) | (chunk[off + 2] << 16) | (chunk[off + 3] << 24)


def _u24(chunk, off):
	"""Read a little-endian u24 from chunk at off, or None if not enough bytes."""
	if off + 3 > len(chunk):
		return None
	return chunk[off] | (chunk[off + 1] << 8) | (chunk[off + 2] << 16)


def _pointers_to_text(chunk, sec_addr, sections, names):
	"""Convert a pointers section's bytes to text lines (without the header line)."""
	tail = _find_tail_fill(chunk)
	if tail is not None:
		body, fv, fc = tail
	else:
		body, fv, fc = chunk, None, 0

	n = len(body)

	# Mode A: 4-byte pointers, each resolving to a name or zero
	if n % 4 == 0 and n > 0:
		entries = []
		ok = True
		for i in range(0, n, 4):
			v = _u32(body, i)
			if v == 0:
				entries.append("\tptr 0")
			else:
				r = _resolve_plus(v, sections, names)
				if r is None:
					ok = False
					break
				entries.append("\tptr %s" % r)
		if ok:
			if fv is not None:
				entries.append("\tfill %s %d" % (_fmt_byte(fv), fc))
			return entries

	# Mode B: 2-byte relative offsets from section address
	if n % 2 == 0 and n > 0:
		entries = []
		ok = True
		for i in range(0, n, 2):
			w = _u16(body, i)
			r = _resolve(sec_addr + w, sections, names)
			if r is None:
				ok = False
				break
			entries.append("\trel %s" % r)
		if ok:
			if fv is not None:
				entries.append("\tfill %s %d" % (_fmt_byte(fv), fc))
			return entries

	# Mode C: 2-byte low addresses (0x200000 + offset)
	if n % 2 == 0 and n > 0:
		entries = []
		ok = True
		for i in range(0, n, 2):
			w = _u16(body, i)
			r = _resolve(0x200000 + w, sections, names)
			if r is None:
				ok = False
				break
			entries.append("\tlow %s" % r)
		if ok:
			if fv is not None:
				entries.append("\tfill %s %d" % (_fmt_byte(fv), fc))
			return entries

	# Mode D: 3-byte addresses
	if n % 3 == 0 and n > 0:
		entries = []
		ok = True
		for i in range(0, n, 3):
			v = _u24(body, i)
			r = _resolve(v, sections, names)
			if r is None:
				ok = False
				break
			entries.append("\ttri %s" % r)
		if ok:
			if fv is not None:
				entries.append("\tfill %s %d" % (_fmt_byte(fv), fc))
			return entries

	# Mode E: 4-byte entries while possible, then leftover bytes
	lines = []
	i = 0
	while i + 4 <= n:
		v = _u32(body, i)
		if v == 0:
			lines.append("\tptr 0")
		else:
			r = _resolve_plus(v, sections, names)
			if r is not None:
				lines.append("\tptr %s" % r)
			elif i + 6 <= n and _u32(body, i + 2) and _resolve(_u32(body, i + 2), sections, names):
				# (a word, and then a pointer)
				lines.extend(_bytes_lines(body[i:i + 2]))
				lines.append("\tptr %s" % _resolve(_u32(body, i + 2), sections, names))
				i += 2
			else:
				lines.append("\tlong %s" % _fmt_long(v))
		i += 4
	if i < n:
		lines.extend(_bytes_lines(body[i:]))
	if fv is not None:
		lines.append("\tfill %s %d" % (_fmt_byte(fv), fc))
	return lines


def _sndgrp_to_text(chunk, sec_addr, sections, names):
	"""Convert a sndgrp section's bytes to text lines (without the header line)."""
	if len(chunk) < 7:
		return _bytes_lines(chunk)
	w0 = _u16(chunk, 0)
	w1 = _u16(chunk, 2)
	w2 = _u16(chunk, 4)
	n = chunk[6]
	if len(chunk) < 7 + 2 * n:
		return _bytes_lines(chunk)
	lines = []
	lines.append("\toffsets %s %s %s" % (_fmt_word(w0), _fmt_word(w1), _fmt_word(w2)))
	toks = [_fmt_word(_u16(chunk, 7 + 2 * i)) for i in range(n)]
	if n == 0:
		lines.append("\tinstruments")
	else:
		lines.append("\tinstruments " + " ".join(toks))
	off = 7 + 2 * n
	while True:
		if off + 4 > len(chunk):
			lines.extend(_bytes_lines(chunk[off:]))
			break
		p = _u32(chunk, off)
		if p == 0:
			lines.append("\tend")
			if off + 4 < len(chunk):
				lines.extend(_bytes_lines(chunk[off + 4:]))
			break
		# Check if the full entry (pointer + size byte + k bytes) fits
		if off + 5 > len(chunk):
			lines.extend(_bytes_lines(chunk[off:]))
			break
		k = chunk[off + 4]
		if off + 5 + k > len(chunk):
			lines.extend(_bytes_lines(chunk[off:]))
			break
		off += 4
		r = _resolve(p, sections, names)
		if r is not None:
			name_part = r
		else:
			name_part = "0x%06X" % p
		byte_toks = [_fmt_byte(chunk[off + 1 + i]) for i in range(k)]
		if k == 0:
			lines.append("\tsequence %s" % name_part)
		else:
			lines.append("\tsequence %s %s" % (name_part, " ".join(byte_toks)))
		off += 1 + k
	return lines


def _seq_to_text(chunk, sec_addr, sections, names):
	"""Convert a seq section's bytes to text lines (without the header line)."""
	if len(chunk) >= 3:
		w = _u16(chunk, 0)
		h = chunk[2]
		lines = ["\tseq %s %s" % (_fmt_word(w), _fmt_byte(h))]
		if len(chunk) > 3:
			lines.extend(_bytes_lines(chunk[3:]))
		return lines
	return _bytes_lines(chunk)


def _insdata_to_text(chunk, sec_addr, sections, names):
	"""Convert an insdata section's bytes to text lines (without the header line)."""
	lines = []
	i = 0
	while i + 4 <= len(chunk):
		lines.append("\tins %s %s %s %s" % (
			_fmt_byte(chunk[i]), _fmt_byte(chunk[i + 1]),
			_fmt_byte(chunk[i + 2]), _fmt_byte(chunk[i + 3])))
		i += 4
	if i < len(chunk):
		lines.extend(_bytes_lines(chunk[i:]))
	return lines


def data_to_text(data, base, sections, names):
	"""Convert a run of consecutive labelled data sections to a list of text lines, or None."""
	if not isinstance(data, bytes):
		return None
	if not isinstance(base, int):
		return None
	if not isinstance(sections, list):
		return None
	if not isinstance(names, dict):
		return None
	if len(sections) == 0:
		return None
	# Validate sections
	prev_addr = None
	sec_addrs = set()
	for item in sections:
		if not isinstance(item, tuple) or len(item) != 3:
			return None
		addr, name, kind = item
		if not isinstance(addr, int) or not isinstance(name, str) or not isinstance(kind, str):
			return None
		if kind not in _KINDS:
			return None
		if not _NAME_RE.fullmatch(name):
			return None
		if addr in sec_addrs:
			return None
		sec_addrs.add(addr)
		if prev_addr is not None and addr <= prev_addr:
			return None
		prev_addr = addr
		if addr < base or addr >= base + len(data):
			return None
	if sections[0][0] != base:
		return None
	# Validate names
	for a, nm in names.items():
		if not isinstance(a, int) or not isinstance(nm, str):
			return None
		if not _NAME_RE.fullmatch(nm):
			return None
	# Build text
	lines = []
	for i, (addr, name, kind) in enumerate(sections):
		start = addr - base
		if i + 1 < len(sections):
			end = sections[i + 1][0] - base
		else:
			end = len(data)
		chunk = data[start:end]
		lines.append("%s %s" % (kind, name))
		if kind == "pointers":
			lines.extend(_pointers_to_text(chunk, addr, sections, names))
		elif kind == "sndgrp":
			lines.extend(_sndgrp_to_text(chunk, addr, sections, names))
		elif kind == "seq":
			lines.extend(_seq_to_text(chunk, addr, sections, names))
		elif kind == "insdata":
			lines.extend(_insdata_to_text(chunk, addr, sections, names))
	# Round-trip check
	inverse_names = {}
	for a, nm in names.items():
		inverse_names[nm] = a
	result = data_from_text(lines, base, inverse_names)
	if result != data:
		return None
	return lines


def _parse_ptr_value(tok, addr_map):
	"""Parse a ptr value token and return the u32, or None."""
	if tok == "0":
		return 0
	if _HEX_ANY_RE.fullmatch(tok):
		v = int(tok, 16)
		if v <= 0xFFFFFFFF:
			return v
		return None
	if _NAME_RE.fullmatch(tok):
		if tok in addr_map:
			return addr_map[tok]
		return None
	m = re.fullmatch(r"([A-Za-z_][A-Za-z0-9_]*)\+0x([0-9A-Fa-f]+)", tok)
	if m:
		nm = m.group(1)
		off = int(m.group(2), 16)
		if nm in addr_map:
			v = addr_map[nm] + off
			if v <= 0xFFFFFFFF:
				return v
		return None
	return None


def _parse_seq_name(tok, addr_map):
	"""Parse a sequence name or hex token and return the u32 address, or None."""
	if _HEX_ANY_RE.fullmatch(tok):
		v = int(tok, 16)
		if v <= 0xFFFFFFFF:
			return v
		return None
	if _NAME_RE.fullmatch(tok):
		if tok in addr_map:
			return addr_map[tok]
		return None
	return None


def _parse_name_only(tok, addr_map):
	"""Parse a name-only token (for rel, low, tri) and return the address, or None."""
	if _NAME_RE.fullmatch(tok):
		if tok in addr_map:
			return addr_map[tok]
		return None
	return None


def _parse_count(tok):
	"""Parse a decimal count token (positive integer), or None."""
	if _DEC_RE.fullmatch(tok):
		v = int(tok)
		if v >= 1:
			return v
	return None


def _is_header(toks):
	"""Check whether a token list looks like a section header line."""
	if len(toks) != 2:
		return False
	if toks[0] not in _KINDS:
		return False
	if not _NAME_RE.fullmatch(toks[1]):
		return False
	return True


def data_from_text(lines, base, addresses, refs=None):
	"""Convert a list of text lines back to bytes, or None on any error. refs, a list, takes (address, bytes, how) of
	each pointer given by a name: how "address", "low" (its low word), or the address a distance is from."""
	if not isinstance(lines, list):
		return None
	if not isinstance(base, int):
		return None
	if not isinstance(addresses, dict):
		return None
	# Strip comments and blank lines, then parse
	clean = []
	for line in lines:
		if not isinstance(line, str):
			return None
		s = _strip_comment(line)
		toks = s.split()
		if toks:
			clean.append(toks)
	if not clean:
		return None
	# Parse sections from layout
	sections = []
	i = 0
	n_lines = len(clean)
	while i < n_lines:
		toks = clean[i]
		if not _is_header(toks):
			return None
		kind, name = toks
		for prev in sections:
			if prev[1] == name:
				return None
		body_start = i + 1
		j = body_start
		while j < n_lines:
			if _is_header(clean[j]):
				break
			j += 1
		body_end = j
		sections.append((kind, name, i, body_end))
		i = body_end

	# Compute section sizes from body tokens
	sec_info = []
	for kind, name, s, e in sections:
		size = 0
		valid = True
		for toks in clean[s + 1:e]:
			if len(toks) == 0:
				continue
			kw = toks[0]
			if kw == "bytes":
				if len(toks) < 2:
					valid = False
					break
				size += len(toks) - 1
			elif kw == "fill":
				if len(toks) != 3:
					valid = False
					break
				if _parse_byte(toks[1]) is None:
					valid = False
					break
				c = _parse_count(toks[2])
				if c is None:
					valid = False
					break
				size += c
			elif kw == "ptr":
				if len(toks) != 2:
					valid = False
					break
				size += 4
			elif kw == "long":
				if len(toks) != 2:
					valid = False
					break
				if _parse_long(toks[1]) is None:
					valid = False
					break
				size += 4
			elif kw == "rel":
				if len(toks) != 2:
					valid = False
					break
				size += 2
			elif kw == "low":
				if len(toks) != 2:
					valid = False
					break
				size += 2
			elif kw == "tri":
				if len(toks) != 2:
					valid = False
					break
				size += 3
			elif kw == "offsets":
				if len(toks) != 4:
					valid = False
					break
				for t in toks[1:4]:
					if _parse_word(t) is None:
						valid = False
						break
				if not valid:
					break
				size += 6
			elif kw == "instruments":
				n_toks = len(toks) - 1
				if n_toks > 255:
					valid = False
					break
				for t in toks[1:]:
					if _parse_word(t) is None:
						valid = False
						break
				if not valid:
					break
				size += 1 + 2 * n_toks
			elif kw == "sequence":
				if len(toks) < 2:
					valid = False
					break
				n_bytes = len(toks) - 2
				if n_bytes > 255:
					valid = False
					break
				for t in toks[2:]:
					if _parse_byte(t) is None:
						valid = False
						break
				if not valid:
					break
				size += 5 + n_bytes
			elif kw == "end":
				if len(toks) != 1:
					valid = False
					break
				size += 4
			elif kw == "seq":
				if len(toks) != 3:
					valid = False
					break
				if _parse_word(toks[1]) is None or _parse_byte(toks[2]) is None:
					valid = False
					break
				size += 3
			elif kw == "ins":
				if len(toks) != 5:
					valid = False
					break
				for t in toks[1:5]:
					if _parse_byte(t) is None:
						valid = False
						break
				if not valid:
					break
				size += 4
			else:
				valid = False
				break
		if not valid:
			return None
		sec_info.append((kind, name, s, e, size))

	# Compute section addresses from layout
	sec_addrs = {}
	addr = base
	for kind, name, s, e, size in sec_info:
		sec_addrs[name] = addr
		addr += size

	# Build addr_map: section names first (layout addresses), then external addresses
	addr_map = {}
	for nm, a in sec_addrs.items():
		addr_map[nm] = a
	for nm, a in addresses.items():
		if nm not in addr_map:
			addr_map[nm] = a

	# Build bytes, validating address-dependent tokens
	out = bytearray()
	for kind, name, s, e, size in sec_info:
		sec_base = sec_addrs[name]
		chunk = bytearray()
		for toks in clean[s + 1:e]:
			if len(toks) == 0:
				continue
			kw = toks[0]
			if refs is not None and kw in _POINTERS and not (toks[1] == "0" or _HEX_ANY_RE.fullmatch(toks[1])):
				width, how = _POINTERS[kw]
				refs.append((base + len(out) + len(chunk), width, sec_base if how == "section" else how))
			if kw == "bytes":
				for t in toks[1:]:
					v = _parse_byte(t)
					if v is None:
						return None
					chunk.append(v)
			elif kw == "fill":
				v = _parse_byte(toks[1])
				c = _parse_count(toks[2])
				if v is None or c is None:
					return None
				chunk.extend(bytes([v]) * c)
			elif kw == "ptr":
				v = _parse_ptr_value(toks[1], addr_map)
				if v is None:
					return None
				chunk.extend(v.to_bytes(4, "little"))
			elif kw == "long":
				v = _parse_long(toks[1])
				if v is None:
					return None
				chunk.extend(v.to_bytes(4, "little"))
			elif kw == "rel":
				v = _parse_name_only(toks[1], addr_map)
				if v is None:
					return None
				w = v - sec_base
				if w < 0 or w > 0xFFFF:
					return None
				chunk.extend(w.to_bytes(2, "little"))
			elif kw == "low":
				v = _parse_name_only(toks[1], addr_map)
				if v is None:
					return None
				w = v - 0x200000
				if w < 0 or w > 0xFFFF:
					return None
				chunk.extend(w.to_bytes(2, "little"))
			elif kw == "tri":
				v = _parse_name_only(toks[1], addr_map)
				if v is None:
					return None
				if v < 0 or v > 0xFFFFFF:
					return None
				chunk.extend(v.to_bytes(3, "little"))
			elif kw == "offsets":
				for t in toks[1:4]:
					v = _parse_word(t)
					if v is None:
						return None
					chunk.extend(v.to_bytes(2, "little"))
			elif kw == "instruments":
				n_toks = len(toks) - 1
				chunk.append(n_toks)
				for t in toks[1:]:
					v = _parse_word(t)
					if v is None:
						return None
					chunk.extend(v.to_bytes(2, "little"))
			elif kw == "sequence":
				n_bytes = len(toks) - 2
				p = _parse_seq_name(toks[1], addr_map)
				if p is None:
					return None
				chunk.extend(p.to_bytes(4, "little"))
				chunk.append(n_bytes)
				for t in toks[2:]:
					v = _parse_byte(t)
					if v is None:
						return None
					chunk.append(v)
			elif kw == "end":
				chunk.extend(bytes(4))
			elif kw == "seq":
				w = _parse_word(toks[1])
				h = _parse_byte(toks[2])
				if w is None or h is None:
					return None
				chunk.extend(w.to_bytes(2, "little"))
				chunk.append(h)
			elif kw == "ins":
				for t in toks[1:5]:
					v = _parse_byte(t)
					if v is None:
						return None
					chunk.append(v)
			else:
				return None
		if len(chunk) != size:
			return None
		out.extend(chunk)
	return bytes(out)
