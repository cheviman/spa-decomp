"""
Name:        text.py
Description: the texts Sonic Pocket Adventure prints with PrintText as text lines (a line of the screen a line), and
             back
Version:     0.1.0
Created:     28-11-2026
Modified:    28-11-2026
Author:      Sebastian Toyos

license:BSD-3-Clause
This module converts a run of consecutive text labels of the cartridge (Sonic Pocket Adventure, Neo Geo Pocket
Color) to an editable text form and back, as PrintText reads them: 00 ends a text, 01 starts a new line on the
screen, 02 and 03 switch the Japanese letters to katakana and hiragana, 04 sets one byte a letter, and A1-DF are
the Japanese letters in JIS X 0201's order, written as half-width katakana; every other byte is {XX}.
"""

import re

_NAME_RE = re.compile(r'^[A-Za-z_][A-Za-z0-9_]*$')
_HEX2_RE = re.compile(r'^[0-9A-Fa-f]{2}$')
_DEC_RE = re.compile(r'^-?[0-9]+$')


def _strip_comment(line):
	"""Remove everything from the first '#' to the end of the line."""
	idx = line.find('#')
	if idx != -1:
		return line[:idx]
	return line


def _is_blank(line):
	"""Check if a line is empty or contains only whitespace."""
	return line.strip() == ''


def _bytes_to_s_bytes(b):
	"""Convert a single byte to its representation in the quoted string S."""
	if 0x20 <= b <= 0x7E and b not in (0x22, 0x23, 0x7B, 0x7D):
		return chr(b)
	if 0xA1 <= b <= 0xDF:
		return chr(0xFF61 + b - 0xA1)
	if b == 0x02:
		return '{kata}'
	if b == 0x03:
		return '{hira}'
	if b == 0x04:
		return '{byte}'
	return '{%02X}' % b


def _s_char_to_byte(c):
	"""Convert a single character from S to its byte value, or None if invalid."""
	if 0x20 <= ord(c) <= 0x7E and c not in ('"', '#', '{', '}'):
		return ord(c)
	o = ord(c)
	if 0xFF61 <= o <= 0xFFDF:
		return o - 0xFF61 + 0xA1
	return None


def _parse_s(s):
	"""Parse a quoted string S into a list of byte values, or None if invalid."""
	result = []
	i = 0
	n = len(s)
	while i < n:
		c = s[i]
		if c == '{':
			end = s.find('}', i)
			if end == -1:
				return None
			inner = s[i + 1:end]
			if inner == 'kata':
				result.append(0x02)
			elif inner == 'hira':
				result.append(0x03)
			elif inner == 'byte':
				result.append(0x04)
			elif len(inner) == 2 and _HEX2_RE.match(inner):
				result.append(int(inner, 16))
			else:
				return None
			i = end + 1
		else:
			b = _s_char_to_byte(c)
			if b is None:
				return None
			result.append(b)
			i += 1
	return result


def _extract_s(rest):
	"""Extract the quoted string S from a command line, returning (s, after) or None."""
	first_q = rest.find('"')
	if first_q == -1:
		return None
	second_q = rest.find('"', first_q + 1)
	if second_q == -1:
		return None
	s = rest[first_q + 1:second_q]
	after = rest[second_q + 1:]
	return (s, after)


def text_to_text(data, base, sections):
	"""Convert PrintText binary data to a list of text lines."""
	if not isinstance(data, (bytes, bytearray)):
		return None
	if not isinstance(base, int) or base < 0:
		return None
	if not isinstance(sections, list):
		return None
	if len(sections) == 0:
		return None
	if len(data) == 0:
		return None

	addrs = []
	names = []
	for s in sections:
		if not isinstance(s, tuple) or len(s) != 3:
			return None
		addr, name, kind = s
		if not isinstance(addr, int) or addr < 0:
			return None
		if not isinstance(name, str) or not _NAME_RE.match(name):
			return None
		if kind != 'text':
			return None
		addrs.append(addr)
		names.append(name)

	if addrs[0] != base:
		return None
	for i in range(1, len(addrs)):
		if addrs[i] <= addrs[i - 1]:
			return None
	for a in addrs:
		offset = a - base
		if offset < 0 or offset >= len(data):
			return None
	if len(set(names)) != len(names):
		return None

	lines = []
	for i in range(len(sections)):
		lines.append('text ' + names[i])
		start = addrs[i] - base
		if i + 1 < len(sections):
			end = addrs[i + 1] - base
		else:
			end = len(data)

		p = start
		while p < end:
			remaining = end - p
			if remaining >= 2:
				val = data[p]
				all_same = True
				for k in range(1, remaining):
					if data[p + k] != val:
						all_same = False
						break
				if all_same and (val == 0x00 or val == 0xFF):
					lines.append('\tfill 0x%02X %d' % (val, remaining))
					break

			q = -1
			for k in range(p, end):
				if data[k] == 0x00 or data[k] == 0x01:
					q = k
					break

			if q != -1:
				s_bytes = data[p:q]
				s_str = ''.join(_bytes_to_s_bytes(b) for b in s_bytes)
				if data[q] == 0x01:
					lines.append('\tline "' + s_str + '"')
				else:
					lines.append('\ttext "' + s_str + '"')
				p = q + 1
			else:
				s_bytes = data[p:end]
				s_str = ''.join(_bytes_to_s_bytes(b) for b in s_bytes)
				lines.append('\tpart "' + s_str + '"')
				break

	result = text_from_text(lines)
	if result != bytes(data):
		return None
	return lines


def text_from_text(lines):
	"""Convert a list of text lines back to PrintText binary data."""
	if not isinstance(lines, list):
		return None
	for l in lines:
		if not isinstance(l, str):
			return None

	result = bytearray()
	used_names = set()
	seen_header = False

	for line in lines:
		stripped = _strip_comment(line)
		if _is_blank(stripped):
			continue

		if not stripped.startswith('\t'):
			tokens = stripped.split()
			if len(tokens) != 2 or tokens[0] != 'text':
				return None
			name = tokens[1]
			if not _NAME_RE.match(name):
				return None
			if name in used_names:
				return None
			used_names.add(name)
			seen_header = True
		else:
			if not seen_header:
				return None
			rest = stripped[1:]
			rest_tokens = rest.split()
			if len(rest_tokens) < 1:
				return None
			cmd = rest_tokens[0]

			if cmd in ('line', 'text', 'part'):
				extracted = _extract_s(rest)
				if extracted is None:
					return None
				s, after = extracted
				if after.strip() != '':
					return None
				b = _parse_s(s)
				if b is None:
					return None
				result.extend(b)
				if cmd == 'line':
					result.append(0x01)
				elif cmd == 'text':
					result.append(0x00)

			elif cmd == 'fill':
				if len(rest_tokens) != 3:
					return None
				hex_str = rest_tokens[1]
				count_str = rest_tokens[2]
				if len(hex_str) != 4 or hex_str[:2] != '0x':
					return None
				hex_digits = hex_str[2:]
				if not _HEX2_RE.match(hex_digits):
					return None
				val = int(hex_digits, 16)
				if not _DEC_RE.match(count_str):
					return None
				count = int(count_str)
				if count < 1:
					return None
				result.extend(bytes([val]) * count)

			else:
				return None

	return bytes(result)
