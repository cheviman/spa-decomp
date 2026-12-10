"""
Name:        check_typed.py
Description: compares the memory accesses of two generated C programs of the game, function by function, so that a
             typing that changes what is read or written shows before a build; and says where each base that now
             reads through data_at (which stops where the bus gives a byte) comes from
Version:     0.1.0
Created:     10-12-2026
Modified:    10-12-2026
Author:      Sebastian Toyos

license:BSD-3-Clause
Usage: py -B tools/check_typed.py --old DIR --new DIR [--only NAME,...] [--out FILE] [--limit N]

An access is (op R/W, width 8/16/32, byte offset, sign S/U for reads, a constant ANDed to it): through the bus
(ngp_readN, ngp_writeN), by address (DATAn, dataN, TABLEn, RAMn) or through a typed base (MACRO(base)->Field of
program.h's macros). The base expression is kept for the report, never compared (variables are renamed). Offsets add
the constants of the base expression, the field's offset in the struct and constant array indices; a non-constant
index adds nothing ('dyn'). Order inside a statement is the order of evaluation. The same access through another door
(bus, ram_at, data_at) is not a difference: it is counted apart. What it cannot parse is listed, never guessed.

The origins are read from the C's text, one caller deep: a table's element by an index, a field of a record, a read of
the program's data or of the bus, a call's result, a parameter, a constant. It does not know whether an index is
checked: it shows the expression.
"""
import argparse
import bisect
import difflib
import os
import re
import sys
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor


SCALARS = {'uint8_t': (1, False), 'int8_t': (1, True), 'uint16_t': (2, False), 'int16_t': (2, True),
           'uint32_t': (4, False), 'int32_t': (4, True), 'char': (1, True), 'bool': (1, False),
           'unsigned': (4, False), 'int': (4, True)}


# ---------------------------------------------------------------- structs

class T:
    __slots__ = ('kind', 'size', 'width', 'signed', 'members', 'elem', 'count')

    def __init__(self, kind, size, width=0, signed=False, members=None, elem=None, count=0):
        self.kind, self.size, self.width, self.signed = kind, size, width, signed
        self.members, self.elem, self.count = members or {}, elem, count


TOKEN = re.compile(r'0[xX][0-9A-Fa-f]+|\d+|[A-Za-z_]\w*|[{};\[\]:*]')


def strip_comments(s):
    out = []
    i, n = 0, len(s)
    while i < n:
        c = s[i]
        if c == '/' and i + 1 < n and s[i + 1] == '*':
            j = s.find('*/', i + 2)
            j = n if j < 0 else j + 2
            out.append(re.sub(r'[^\n]', ' ', s[i:j]))
            i = j
        elif c == '/' and i + 1 < n and s[i + 1] == '/':
            j = s.find('\n', i)
            j = n if j < 0 else j
            out.append(' ' * (j - i))
            i = j
        elif c == '"' or c == "'":
            j = i + 1
            while j < n and s[j] != c:
                j += 2 if s[j] == '\\' else 1
            j += 1
            out.append(c + ' ' * (j - i - 2) + c)
            i = j
        else:
            out.append(c)
            i += 1
    return ''.join(out)


class Header:
    def __init__(self, path):
        self.path = path
        text = strip_comments(open(path, encoding='utf-8', errors='replace').read())
        self.struct_body = {}
        self.struct_types = {}
        self.sizeof = {}
        self.problems = []
        for m in re.finditer(r'^struct (\w+)\s*\{', text, re.M):
            depth, i = 1, m.end()
            while depth:
                c = text[i]
                depth += (c == '{') - (c == '}')
                i += 1
            self.struct_body[m.group(1)] = text[m.end():i - 1]
        for m in re.finditer(r'_Static_assert\(sizeof\(struct (\w+)\) == (0[xX][0-9A-Fa-f]+|\d+)', text):
            self.sizeof[m.group(1)] = int(m.group(2), 0)
        self.macros = {}
        for m in re.finditer(r'^#define (\w+)\(address\) \(\((?:const )?struct (\w+) \*\)(ram_at|data_at)\(address\)\)',
                             text, re.M):
            self.macros[m.group(1)] = (m.group(2), m.group(3))
        for name in self.struct_body:
            try:
                t = self.struct_type(name)
                if name in self.sizeof and t.size != self.sizeof[name]:
                    self.problems.append('struct %s: layout size 0x%X, program.h says 0x%X' % (name, t.size, self.sizeof[name]))
            except Exception as e:  # noqa
                self.problems.append('struct %s: not parsed (%s)' % (name, e))

    # ---- parsing
    def struct_type(self, name):
        t = self.struct_types.get(name)
        if t is None:
            if name in self._busy if hasattr(self, '_busy') else False:
                raise ValueError('recursive struct')
            toks = TOKEN.findall(self.struct_body[name])
            pos, members = self.parse_members(toks, 0)
            t = self.build(members, True)
            self.struct_types[name] = t
        return t

    def parse_members(self, toks, pos):
        out = []
        n = len(toks)
        while pos < n and toks[pos] != '}':
            tk = toks[pos]
            if tk in ('union', 'struct') and toks[pos + 1] == '{':
                pos, sub = self.parse_members(toks, pos + 2)
                assert toks[pos] == '}'
                pos += 1
                name, dims, pos = self.name_dims(toks, pos)
                out.append((tk, sub, name, dims))
            elif tk == 'struct':
                sname, name = toks[pos + 1], toks[pos + 2]
                name, dims, pos = self.name_dims(toks, pos + 2)
                out.append(('named', sname, name, dims))
            else:
                tname = tk
                pos += 1
                if tname == 'const':
                    tname = toks[pos]
                    pos += 1
                if tname == 'unsigned' and toks[pos] in ('char', 'short', 'int'):
                    tname = {'char': 'uint8_t', 'short': 'uint16_t', 'int': 'uint32_t'}[toks[pos]]
                    pos += 1
                if tname not in SCALARS:
                    raise ValueError('type ' + tname)
                name, dims, pos = self.name_dims(toks, pos)
                out.append(('scalar', tname, name, dims))
        return pos, out

    @staticmethod
    def name_dims(toks, pos):
        name = None
        if toks[pos] not in (';',):
            name = toks[pos]
            pos += 1
        dims = []
        while toks[pos] == '[':
            dims.append(int(toks[pos + 1], 0))
            assert toks[pos + 2] == ']'
            pos += 3
        if toks[pos] == ':':
            raise ValueError('bit field')
        assert toks[pos] == ';', toks[pos - 3:pos + 2]
        return name, dims, pos + 1

    # ---- layout (packed)
    def build(self, members, sequential):
        mem = {}
        off = 0
        size = 0
        for kind, a, name, dims in members:
            if kind == 'scalar':
                w, sg = SCALARS[a]
                t = T('scalar', w, w, sg)
            elif kind == 'named':
                t = self.struct_type(a)
            else:
                t = self.build(a, kind == 'struct')
            for d in reversed(dims):
                t = T('array', t.size * d, elem=t, count=d)
            at = off if sequential else 0
            if name is None:
                for k, (o, mt) in t.members.items():
                    mem[k] = (at + o, mt)
            else:
                mem[name] = (at, t)
            if sequential:
                off += t.size
                size = off
            else:
                size = max(size, t.size)
        return T('struct', size, members=mem)


def const_int(s):
    s = s.strip()
    m = re.fullmatch(r'\(?\s*(?:\(\w+\))?\s*(0[xX][0-9A-Fa-f]+|\d+)[uUlL]*\s*\)?', s)
    return int(m.group(1), 0) if m else None


def split_top(s, ops):
    """splits s at top-level binary operators in ops; returns [(sign, term)]"""
    terms, depth, cur, sign = [], 0, [], '+'
    i = 0
    s = s.strip()
    while i < len(s):
        c = s[i]
        if c in '([':
            depth += 1
        elif c in ')]':
            depth -= 1
        if depth == 0 and c in ops and cur and ''.join(cur).strip() and not ''.join(cur).rstrip().endswith(('<<', '>>', '(', '*', '/', '&', '|', '^', '=', '<', '>')):
            terms.append((sign, ''.join(cur).strip()))
            sign, cur = c, []
        else:
            cur.append(c)
        i += 1
    terms.append((sign, ''.join(cur).strip()))
    return terms


def unwrap(s):
    s = s.strip()
    while s.startswith('(') and s.endswith(')'):
        depth = 0
        for i, c in enumerate(s):
            depth += (c == '(') - (c == ')')
            if depth == 0 and i < len(s) - 1:
                return s
        s = s[1:-1].strip()
    return s


def addr_parts(expr):
    """address expression -> (constant, [dynamic terms])"""
    expr = unwrap(expr)
    if re.fullmatch(r'\(\s*\w+\s*\)\s*\(.*\)', expr, re.S):  # (uint32_t)(a + b)
        inner = re.sub(r'^\(\s*\w+\s*\)\s*', '', expr)
        c, d = addr_parts(inner)
        return c, d
    terms = split_top(expr, '+-')
    const, dyn = 0, []
    for sign, t in terms:
        v = const_int(t)
        if v is not None:
            const += v if sign == '+' else -v
        else:
            ut = unwrap(t)
            if ut != t or (re.match(r'^\(', t) and len(split_top(ut, '+-')) > 1):
                c2, d2 = addr_parts(ut)
                if len(split_top(ut, '+-')) > 1:
                    const += c2 if sign == '+' else -c2
                    dyn += [(sign if sign == '-' else '') + x for x in d2]
                    continue
            dyn.append(('-' if sign == '-' else '') + re.sub(r'\s+', '', t))
    return const, dyn


# ---------------------------------------------------------------- scanning

CALL_RE = re.compile(r'\b(ngp_read(?:8|16|32)|ngp_write(?:8|16|32)|TABLE(?:8|16|32)|DATA(?:8|16|32)S?|RAM(?:8|16|32)S?|data(?:8|16|32))\s*\(')
MASK_AFTER = re.compile(r'\s*&\s*(?:\(\w+\)\s*)?0[xX]([0-9A-Fa-f]+)[uUlL]*(?![\w.])')
MASK_BEFORE = re.compile(r'0[xX]([0-9A-Fa-f]+)[uUlL]*\s*&\s*\(?\s*(?:\(\w+\)\s*)?$')
CAST_BEFORE = re.compile(r'\(\s*((?:u?int(?:8|16|32)_t)|int|unsigned)\s*\)\s*$')
ASSIGN_AFTER = re.compile(r'\s*(=(?!=)|\+=|-=|\*=|/=|%=|&=|\|=|\^=|<<=|>>=)')
INCDEC_AFTER = re.compile(r'\s*(\+\+|--)')
INCDEC_BEFORE = re.compile(r'(\+\+|--)\s*$')


class Ev:
    __slots__ = ('op', 'width', 'off', 'sign', 'dyn', 'space', 'base', 'line', 'text', 'mask')

    def __init__(self, op, width, off, sign, dyn, space, base, line, text, mask=None):
        self.op, self.width, self.off, self.sign, self.dyn = op, width, off, sign, dyn
        self.space, self.base, self.line, self.text, self.mask = space, base, line, text, mask

    def key(self):
        return (self.op, self.width, self.off, self.sign if self.op == 'R' else None, self.mask)

    def show(self):
        return '%s%d %s%+d%s%s%s' % (self.op, self.width, '' if self.base is None else '[%s]' % self.base[:40], self.off,
                                     '' if self.op == 'W' else ' ' + (self.sign or '?'), ' dyn' if self.dyn else '',
                                     '' if self.mask is None else ' &0x%X' % self.mask)


def match_paren(s, i):
    """s[i] == '(' -> index after the matching ')'"""
    depth = 0
    n = len(s)
    while i < n:
        c = s[i]
        if c == '(':
            depth += 1
        elif c == ')':
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    raise ValueError('unbalanced')


def split_args(s):
    out, depth, cur = [], 0, []
    for c in s:
        if c in '([{':
            depth += 1
        elif c in ')]}':
            depth -= 1
        if c == ',' and depth == 0:
            out.append(''.join(cur))
            cur = []
        else:
            cur.append(c)
    out.append(''.join(cur))
    return out


def stmt_end(s, i, hi):
    """end of the expression that starts at i: top-level ';' ',' or an unmatched closer"""
    depth = 0
    while i < hi:
        c = s[i]
        if c in '([{':
            depth += 1
        elif c in ')]}':
            if depth == 0:
                return i
            depth -= 1
        elif c in ';,' and depth == 0:
            return i
        i += 1
    return hi


class Scanner:
    def __init__(self, header, text, line_of, func_start_line):
        self.h = header
        self.S = text
        self.line_of = line_of
        self.macro_re = re.compile(r'\b(' + '|'.join(sorted(header.macros, key=len, reverse=True)) + r')\s*\(') \
            if header.macros else None
        self.unparsed = []
        self.addr_of = 0
        self.bare = 0

    def note(self, pos, why):
        self.unparsed.append((self.line_of(pos), why, self.S[pos:pos + 70].replace('\n', ' ')))

    def next_match(self, pos, hi):
        m1 = CALL_RE.search(self.S, pos, hi)
        m2 = self.macro_re.search(self.S, pos, hi) if self.macro_re else None
        if m1 and m2:
            return m1 if m1.start() <= m2.start() else m2
        return m1 or m2

    def scan(self, lo, hi):
        S = self.S
        ev = []
        pos = lo
        while pos < hi:
            m = self.next_match(pos, hi)
            if not m:
                break
            name = m.group(1)
            op_paren = m.end() - 1
            try:
                close = match_paren(S, op_paren)
            except ValueError:
                self.note(m.start(), 'unbalanced parentheses')
                break
            if name in self.h.macros:
                pos = self.macro(m, close, ev, hi)
            else:
                pos = self.call(m, close, ev)
        return ev

    def cast_before(self, start, width):
        """sign given by a cast right before the access, only when it is not wider than the access"""
        mc = CAST_BEFORE.search(self.S[max(0, start - 24):start])
        if mc:
            t = mc.group(1)
            cw = 32 if t in ('int', 'unsigned') else int(re.search(r'(8|16|32)', t).group(1))
            if cw <= width:
                return 'U' if t.startswith('u') else 'S'
        return None

    def mask_around(self, start, end):
        """a constant ANDed right after (or right before) the access"""
        m = MASK_AFTER.match(self.S, end)
        if m:
            return int(m.group(1), 16)
        m = MASK_BEFORE.search(self.S[max(0, start - 24):start])
        if m:
            return int(m.group(1), 16)
        return None

    def unary_amp(self, start):
        """is the access preceded by a unary & (address-of), not a binary AND"""
        S = self.S
        j = start - 1
        while j >= 0 and S[j] in ' \t\n':
            j -= 1
        if j < 0 or S[j] != '&' or (j > 0 and S[j - 1] == '&'):
            return False
        k = j - 1
        while k >= 0 and S[k] in ' \t\n':
            k -= 1
        return k < 0 or not (S[k].isalnum() or S[k] in '_)]')

    def call(self, m, close, ev):
        S = self.S
        name = m.group(1)
        w = int(re.search(r'(8|16|32)', name).group(1))
        args = split_args(S[m.end():close - 1])
        base = m.end()
        # positions of args for nested scanning
        offs, p = [], base
        for a in args:
            offs.append((p, p + len(a)))
            p += len(a) + 1
        is_w = name.startswith('ngp_write')
        for (a, b) in offs:
            ev += self.scan(a, b)
        # (TABLEn(NAME, offset) reads NAME_ADDRESS + offset)
        c, dyn = addr_parts('%s_ADDRESS + %s' % (args[0].strip(), args[1]) if name.startswith('TABLE') else args[0])
        sign = None
        if not is_w:
            if name.endswith('S'):
                sign = 'S'
            else:
                sign = self.cast_before(m.start(), w) or 'U'
        space = 'rom' if name.startswith(('DATA', 'data', 'TABLE')) else ('ram' if name.startswith('RAM') else 'bus')
        ev.append(Ev('W' if is_w else 'R', w, c, sign, bool(dyn), space, '+'.join(dyn) or None,
                     self.line_of(m.start()), S[m.start():min(close, m.start() + 80)].replace('\n', ' '),
                     None if is_w else self.mask_around(m.start(), close)))
        return close

    def macro(self, m, close, ev, hi):
        S = self.S
        sname, space = self.h.macros[m.group(1)]
        st = self.h.struct_type(sname)
        ev += self.scan(m.end(), close - 1)
        base_c, base_dyn = addr_parts(S[m.end():close - 1])
        i = close
        start_line = self.line_of(m.start())
        unary = self.unary_amp(m.start())
        t, off, dyn = st, 0, []
        idx_events = []
        chain_text = ''
        # a pointer used as an array of records: MACRO(a)[k].Field
        mi0 = re.compile(r'\s*\[').match(S, i)
        mm = None
        if mi0:
            j = mi0.end()
            k = j
            depth = 1
            while depth:
                depth += (S[k] == '[') - (S[k] == ']')
                k += 1
            idx = S[j:k - 1]
            idx_events += self.scan(j, k - 1)
            v = const_int(idx)
            if v is not None:
                off += v * st.size
            else:
                dyn.append('[%s]*%d' % (re.sub(r'\s+', '', idx), st.size))
            chain_text = '[%s]' % idx
            i = k
            mm = re.compile(r'\s*\.\s*([A-Za-z_]\w*)').match(S, i)
        else:
            mm = re.compile(r'\s*->\s*([A-Za-z_]\w*)').match(S, i)
        if not mm:
            if unary or re.search(r'sizeof\s*\($', S[max(0, m.start() - 8):m.start()]):
                self.addr_of += 1
            else:
                self.bare += 1
                self.note(m.start(), 'pointer used without ->field')
            return close
        name = mm.group(1)
        i = mm.end()
        chain_text += '->' + name
        ok = True
        if name not in t.members:
            self.note(m.start(), 'field %s not in struct %s' % (name, sname))
            return i
        o, t = t.members[name]
        off += o
        while True:
            m2 = re.compile(r'\s*\.\s*([A-Za-z_]\w*)').match(S, i)
            if m2 and t.kind == 'struct':
                if m2.group(1) not in t.members:
                    self.note(m.start(), 'field %s not in struct %s' % (m2.group(1), sname))
                    ok = False
                    break
                o, t = t.members[m2.group(1)]
                off += o
                chain_text += '.' + m2.group(1)
                i = m2.end()
                continue
            m3 = re.compile(r'\s*\[').match(S, i)
            if m3 and t.kind == 'array':
                j = m3.end()
                depth = 1
                k = j
                while depth:
                    depth += (S[k] == '[') - (S[k] == ']')
                    k += 1
                idx = S[j:k - 1]
                idx_events += self.scan(j, k - 1)
                v = const_int(idx)
                if v is not None:
                    off += v * t.elem.size
                else:
                    dyn.append('[%s]*%d' % (re.sub(r'\s+', '', idx), t.elem.size))
                t = t.elem
                chain_text += '[%s]' % idx
                i = k
                continue
            break
        ev += idx_events
        if not ok:
            return i
        if t.kind != 'scalar':
            self.note(m.start(), 'access ends on %s, not a scalar (%s)' % (t.kind, chain_text))
            return i
        total = base_c + off
        wbits, tsigned = t.width * 8, t.signed
        wstart = m.start()          # where the whole access expression starts (for casts and masks)
        mas = re.search(r'\bAS(8|16|32)\s*\(\s*$', S[max(0, m.start() - 12):m.start()])
        mat = re.search(r'\bAT(8|16|32)\s*\(\s*$', S[max(0, m.start() - 12):m.start()])
        mclose = re.compile(r'\s*\)').match(S, i)
        mclose_at = re.compile(r'\s*,\s*([^,()]+?)\s*\)').match(S, i)
        if mas and mclose:
            wbits, tsigned = int(mas.group(1)), False
            i = mclose.end()
            chain_text = 'AS%s(%s)' % (mas.group(1), chain_text)
            wstart = m.start() - len(mas.group(0)) + 0
            wstart = S.rfind('AS' + mas.group(1), 0, m.start())
        elif mat and mclose_at:
            extra = const_int(mclose_at.group(1))
            if extra is None:
                self.note(m.start(), 'AT%s with a non-constant offset' % mat.group(1))
                return mclose_at.end()
            wbits, tsigned = int(mat.group(1)), False
            total += extra
            i = mclose_at.end()
            chain_text = 'AT%s(%s, %d)' % (mat.group(1), chain_text, extra)
            wstart = S.rfind('AT' + mat.group(1), 0, m.start())
        # a unary & in front: the address, not an access
        if self.unary_amp(wstart):
            self.addr_of += 1
            return i
        mk = lambda op, sign, mask=None: Ev(op, wbits, total, sign, bool(base_dyn or dyn), space,
                                            '+'.join(base_dyn) or None, start_line,
                                            S[m.start():i].replace('\n', ' '), mask)
        cs = self.cast_before(wstart, wbits)
        rsign = cs or ('S' if tsigned else 'U')
        mask = self.mask_around(wstart, i)
        ma = ASSIGN_AFTER.match(S, i)
        mi = INCDEC_AFTER.match(S, i)
        pre = INCDEC_BEFORE.search(S[max(0, wstart - 4):wstart])
        if ma:
            end = stmt_end(S, ma.end(), hi)
            if ma.group(1) != '=':
                cm = None
                if ma.group(1) == '&=':
                    mm_ = re.match(r'\s*0[xX]([0-9A-Fa-f]+)[uUlL]*\s*$', S[ma.end():end])
                    cm = int(mm_.group(1), 16) if mm_ else None
                ev.append(mk('R', rsign, cm))
            ev += self.scan(ma.end(), end)
            ev.append(mk('W', None))
            return end
        if mi or pre:
            ev.append(mk('R', rsign))
            ev.append(mk('W', None))
            return mi.end() if mi else i
        ev.append(mk('R', rsign, mask))
        return i


# ---------------------------------------------------------------- functions

SIG_RE = re.compile(r'^[A-Za-z_][\w \t\*]*?\b([A-Za-z_]\w*)\s*\([^;{}]*\)\s*$')


def split_functions(text):
    """name -> (start_offset, end_offset): signature line to the '}' at column 0"""
    lines = text.split('\n')
    pos = 0
    starts = []
    for ln in lines:
        starts.append(pos)
        pos += len(ln) + 1
    funcs = {}
    i = 0
    while i < len(lines) - 1:
        m = SIG_RE.match(lines[i])
        if m and lines[i + 1].startswith('{') and not lines[i].startswith(('if', 'for', 'while', 'switch', 'return')):
            j = i + 2
            while j < len(lines) and not lines[j].startswith('}'):
                j += 1
            funcs[m.group(1)] = (starts[i], starts[min(j, len(lines) - 1)] + 1, i + 1)
            i = j
        i += 1
    return funcs


def load_folder(folder):
    header = Header(os.path.join(folder, 'program.h'))
    files = sorted(f for f in os.listdir(folder) if f.endswith('.c'))

    def work(f):
        raw = open(os.path.join(folder, f), encoding='utf-8', errors='replace').read()
        text = strip_comments(raw)
        nl = [m.start() for m in re.finditer('\n', text)]
        line_of = lambda p: bisect.bisect_left(nl, p) + 1
        res = {}
        for name, (a, b, first) in split_functions(text).items():
            sc = Scanner(header, text, line_of, first)
            body_start = text.find('{', a)
            try:
                evs = sc.scan(body_start, b)
            except Exception as e:  # noqa
                evs = []
                sc.unparsed.append((first, 'scan failed: %r' % e, ''))
            res[name] = {'file': f, 'line': first, 'events': evs, 'unparsed': sc.unparsed,
                         'addr_of': sc.addr_of, 'bare': sc.bare}
        return res

    funcs = {}
    dup = []
    with ThreadPoolExecutor(max_workers=16) as ex:
        for r in ex.map(work, files):
            for k, v in r.items():
                if k in funcs:
                    dup.append(k)
                funcs[k] = v
    return header, funcs, dup


# ---------------------------------------------------------------- comparing

def classify(a, b):
    if a.op != b.op:
        return 'op (read vs write)'
    if a.width != b.width:
        return 'width'
    if a.off != b.off:
        return 'offset'
    if a.sign != b.sign:
        return 'sign (%s -> %s)' % (a.sign, b.sign) if a.width < 32 else 'sign32 (%s -> %s)' % (a.sign, b.sign)
    return 'other'


ROUTES = []


def compare(old, new):
    ka, kb = [e.key() for e in old], [e.key() for e in new]
    sm = difflib.SequenceMatcher(None, ka, kb, autojunk=False)
    diffs = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == 'equal':
            for x, y in zip(old[i1:i2], new[j1:j2]):
                if x.space != y.space:
                    ROUTES.append((x, y))
            continue
        if tag == 'replace' and (i2 - i1) == (j2 - j1):
            for x, y in zip(old[i1:i2], new[j1:j2]):
                diffs.append((classify(x, y), x, y))
        elif tag == 'replace':
            n = min(i2 - i1, j2 - j1)
            for x, y in zip(old[i1:i1 + n], new[j1:j1 + n]):
                diffs.append((classify(x, y), x, y))
            for x in old[i1 + n:i2]:
                diffs.append(('access only in old', x, None))
            for y in new[j1 + n:j2]:
                diffs.append(('access only in new', None, y))
        elif tag == 'delete':
            for x in old[i1:i2]:
                diffs.append(('access only in old', x, None))
        else:
            for y in new[j1:j2]:
                diffs.append(('access only in new', None, y))
    return diffs


# ---------------------------------------------------------------- where a base comes from

# the origins, the one to look at first when a base has several
KINDS = ('table by an index', 'field of a record', 'a variable of the work RAM', "the program's data", 'the bus',
         "a call's result", 'a parameter', 'a shared register', 'a constant')
WORD = re.compile(r'(?<![\w>.])([A-Za-z_]\w*)\b(?!\s*\()')    # (a variable: no field, no call)
REGISTER = re.compile(r'x[a-z]{2}\d?(?:_\d+)?$')
DECLARATION = re.compile(r'^	(?:const )?(?:struct \w+|u?int(?:8|16|32)_t|bool|int|unsigned) ([^;()]*);', re.M)
TYPE_WORDS = {'uint8_t', 'uint16_t', 'uint32_t', 'int8_t', 'int16_t', 'int32_t', 'bool', 'const', 'struct', 'unsigned', 'int'}


class Source:
    """The new C's functions: their text, parameters and the calls of each."""

    def __init__(self, folder):
        self.bodies, self.params, self.lines = {}, {}, {}
        for f in sorted(os.listdir(folder)):
            if f.endswith('.c'):
                text = strip_comments(open(os.path.join(folder, f), encoding='utf-8', errors='replace').read())
                self.lines[f] = text.split('\n')
                for name, (a, b, first) in split_functions(text).items():
                    body = text[a:b]
                    signature = body.split('\n', 1)[0]
                    inside = signature[signature.index('(') + 1:signature.rindex(')')]
                    self.params[name] = [re.findall(r'\w+', part)[-1] for part in inside.split(',') if part.strip() != 'void']
                    self.bodies[name] = body[body.index('{'):]
        self.callers = defaultdict(list)    # function -> [(caller, [arguments])]
        called = re.compile(r'\b([A-Za-z_]\w*)\s*\(')
        for name, body in self.bodies.items():
            for m in called.finditer(body):
                if m.group(1) in self.bodies and self.params[m.group(1)]:
                    close = match_paren(body, m.end() - 1)
                    self.callers[m.group(1)].append((name, split_args(body[m.end():close - 1])))

    def origins(self, expr, function, seen, callers=True):
        """{(kind, detail)} of an address expression in a function."""
        expr = unwrap(re.sub(r'\s+', ' ', expr.strip()))
        if re.fullmatch(r'(?:\(\w+\) ?)?(?:\w+_ADDRESS|0x[0-9A-Fa-f]+u?|\d+u?)(?: ?[+-] ?0x[0-9A-Fa-f]+u?)*', expr):
            return {('a constant', expr)}
        short = expr if len(expr) <= 90 else expr[:87] + '...'
        indexed = re.search(r'\b(?:TABLE|DATA)(?:8|16|32)S?\(|\b[A-Z]\w*\[', expr) or '_ADDRESS' in expr
        if indexed and WORD.search(re.sub(r'\w+_ADDRESS', '', expr)):
            return {('table by an index', short)}
        if indexed:
            return {("the program's data", short)}
        if '->' in expr:
            return {('field of a record', short)}
        if 'ngp_read' in expr:
            return {('the bus', short)}
        called = re.match(r'(?:\(\w+\) ?)?([A-Za-z_]\w*)\(', expr)
        if called and called.group(1) not in ('address_of', 'ram_at', 'data_at'):
            return {("a call's result", called.group(1))}
        found = set()
        for variable in dict.fromkeys(WORD.findall(expr)):
            if variable not in TYPE_WORDS and not variable.endswith('_ADDRESS'):
                found |= self.variable(variable, function, seen, callers)
        return found or {('a constant', short)}

    def variable(self, name, function, seen, callers):
        if (function, name) in seen:
            return set()
        seen.add((function, name))
        body, found = self.bodies.get(function, ''), set()
        declared = {re.findall(r'\w+', part.split('=')[0])[-1]
                    for m in DECLARATION.finditer(body) for part in m.group(1).split(',')}
        # (a name the function neither declares nor takes is a global: a RAM variable, whatever it is set to here)
        if name not in declared and name not in self.params.get(function, ()) and not REGISTER.match(name):
            return {('a variable of the work RAM', name)}
        for m in re.finditer(r'(?<![\w.>])%s = ([^;{}]+);' % name, body):
            rest = re.sub(r'\b%s\b' % name, '0u', m.group(1))
            found |= self.origins(rest, function, seen, callers)
        for m in re.finditer(r'\b([A-Za-z_]\w*)\([^;{}]*&%s\b' % name, body):
            found.add(("a call's result", m.group(1)))
        if name in self.params.get(function, ()):
            position = self.params[function].index(name)
            given = set()
            for caller, args in self.callers.get(function, ()) if callers else ():
                if position < len(args):
                    given |= {(kind, '%s: %s' % (caller, detail))
                              for kind, detail in self.origins(args[position].lstrip('&'), caller, seen, False)}
            found |= {(kind, 'given by ' + detail) for kind, detail in given} if given else {('a parameter', name)}
        if not found:
            found = {('a shared register' if REGISTER.match(name) else 'a constant', name)}
        return found

    def report(self, accesses):
        """The lines for 'accesses', [(function, file, event)]: by the kind of origin of each (function, base)."""
        grouped = Counter()
        for function, file, y in accesses:
            line = self.lines[file][y.line - 1]
            macro = y.text.split('(', 1)[0]
            bases = []
            for m in re.finditer(r'\b%s\(' % re.escape(macro), line):
                try:
                    bases.append(line[m.end():match_paren(line, m.end() - 1) - 1])
                except ValueError:
                    pass
            grouped[function, macro, bases[0] if len(set(bases)) == 1 else y.text[:60]] += 1
        by_kind = defaultdict(list)
        for (function, macro, base), count in sorted(grouped.items()):
            found = self.origins(base, function, set())
            kind = min((kind for kind, _ in found), key=KINDS.index)
            details = sorted({detail for k, detail in found if k == kind and detail not in ('0', '0u')})
            by_kind[kind].append('   %s  %s(%s) x%d  <- %s' % (function, macro, base, count,
                                                             '; '.join(details[:3]) + (' ...' if len(details) > 3 else '')))
        out = ['bus -> data_at or DATAn, bases by origin (%d bases): %s' % (
            len(grouped), ', '.join('%s %d' % (k, len(by_kind[k])) for k in KINDS if by_kind[k]) or 'none')]
        for kind in KINDS:
            if by_kind[kind]:
                out += ['', '-- from %s (%d bases)' % (kind, len(by_kind[kind]))] + by_kind[kind]
        return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--old', required=True)
    ap.add_argument('--new', required=True)
    ap.add_argument('--only', default='')
    ap.add_argument('--out', help='the report (NEW/typed_check.txt)')
    ap.add_argument('--limit', type=int, default=30)
    a = ap.parse_args()
    ho, fo, dupo = load_folder(a.old)
    hn, fn, dupn = load_folder(a.new)
    only = [x for x in a.only.split(',') if x]
    names = [n for n in fo if n in fn and (not only or n in only)]
    out = []
    P = out.append
    P('old %s: %d functions; new %s: %d functions; in both: %d' % (a.old, len(fo), a.new, len(fn), len(names)))
    P('header problems old: %s' % (ho.problems or 'none'))
    P('header problems new: %s' % (hn.problems or 'none'))
    P('duplicate function names: old %s new %s' % (dupo[:5], dupn[:5]))
    P('only in old: %s' % [n for n in fo if n not in fn][:20])
    P('only in new: %s' % [n for n in fn if n not in fo][:20])
    differing = []
    kinds = Counter()
    kind_funcs = defaultdict(set)
    unp = []
    stack = []
    route_kinds = Counter()
    route_funcs = defaultdict(set)
    route_at = []
    stricter = []    # (function, file, access) that went from the bus to data_at, which stops where the bus does not
    for n in names:
        o, w = fo[n], fn[n]
        so = [e for e in o['events'] if e.base and e.base.startswith('memory_sp')]
        sn = [e for e in w['events'] if e.base and e.base.startswith('memory_sp')]
        if len(so) != len(sn):
            stack.append((n, len(so), len(sn)))
        r0 = len(ROUTES)
        d = compare([e for e in o['events'] if e not in so], [e for e in w['events'] if e not in sn])
        for x, y in ROUTES[r0:]:
            route_kinds[(x.space, y.space)] += 1
            route_funcs[(x.space, y.space)].add(n)
            # (a TABLE is only what cannot leave the cartridge: memory.TABLE_OFFSETS)
            if x.space == 'bus' and y.space in ('data_at', 'rom') and not y.text.startswith('TABLE'):
                stricter.append((n, w['file'], y))
            if y.text.startswith(('AT', 'AS')) or 'AT' in y.text[:3]:
                route_at.append((n, x, y))
        if w['unparsed'] or o['unparsed']:
            unp.append((n, o['unparsed'], w['unparsed']))
        if d:
            differing.append((n, d))
            for k, x, y in d:
                kk = re.sub(r' \(.*\)', '', k)
                kinds[kk] += 1
                kind_funcs[kk].add(n)
    P('')
    P('functions compared %d; functions that differ %d' % (len(names), len(differing)))
    P('kinds of difference (count, functions): ' + '; '.join('%s: %d in %d' % (k, c, len(kind_funcs[k])) for k, c in kinds.most_common()))
    P('')
    for n, d in differing[:a.limit] if not only else differing:
        o, w = fo[n], fn[n]
        P('== %s   old %s:%d (%d accesses)   new %s:%d (%d accesses)' % (n, o['file'], o['line'], len(o['events']), w['file'], w['line'], len(w['events'])))
        for k, x, y in d:
            P('   %-22s old %s | new %s' % (k, ('L%d %s  {%s}' % (x.line, x.show(), x.text[:60])) if x else '-',
                                              ('L%d %s  {%s}' % (y.line, y.show(), y.text[:60])) if y else '-'))
    P('')
    P('stack push/pop through memory_sp excluded from the comparison; functions where the count differs old/new: %d (e.g. %s)' % (
        len(stack), ', '.join('%s %d/%d' % x for x in stack[:12])))
    P('ROUTE changes (same address, width and sign, but the access went through another door; not counted as differences above):')
    for k, c in route_kinds.most_common():
        P('   %s -> %s: %d accesses in %d functions' % (k[0], k[1], c, len(route_funcs[k])))
    P('   typed AT/AS forms (data_at(base) then +offset): %d, e.g. %s' % (len(route_at), ', '.join('%s:L%d' % (n, y.line) for n, x, y in route_at[:8])))
    P('all functions that differ: ' + ', '.join('%s(%d)' % (n, len(d)) for n, d in differing))
    P('')
    P('NOT PARSED (%d functions); first 40:' % len(unp))
    for n, uo, un in unp[:40]:
        for tag, lst in (('old', uo), ('new', un)):
            for ln, why, txt in lst[:3]:
                P('   %s %s:%d %s   {%s}' % (n, tag, ln, why, txt))
    P('address-of / bare pointer uses in new: %d / %d' % (sum(f['addr_of'] for f in fn.values()), sum(f['bare'] for f in fn.values())))
    origins = Source(a.new).report(stricter)
    out.insert(next(i for i, line in enumerate(out) if line.startswith('kinds of difference')) + 1, origins[0])
    out += origins[1:]
    text = '\n'.join(out)
    a.out = a.out or os.path.join(a.new, 'typed_check.txt')
    with open(a.out, 'w', encoding='utf-8') as f:
        f.write(text + '\n')
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    print(text if only else '\n'.join(out[:40 + a.limit * 6]))
    print('\nfull report: ' + a.out)


if __name__ == '__main__':
    main()
