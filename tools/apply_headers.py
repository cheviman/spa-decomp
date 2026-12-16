"""apply_headers.py TSV: puts each function's header (TSV lines: NAME<TAB>HEADER) in symbols.txt's and names.txt's
`comment` lines, the sources of the C's function comments (tools/listing_map.py writes symbols.txt's from names.txt's).
A name with no comment line in either file stops it, nothing written (round 7, the 100 largest functions' headers)."""
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]


def apply(table):
    headers = {}
    for line in pathlib.Path(table).read_text(encoding="utf-8").splitlines():
        if line.strip() and not line.startswith("#"):
            name, text = line.split("\t", 1)
            if "*/" in text or "\n" in text:
                raise SystemExit(f"{name}: a header has no '*/' and no line break")
            headers[name] = text.strip()
    files = {}
    for path in (ROOT / "symbols.txt", ROOT / "names.txt"):
        lines = path.read_text(encoding="utf-8").split("\n")
        done = set()
        for index, line in enumerate(lines):
            found = re.match(r"^comment(\s+)(\S+)(\s+)(.*?)(\r?)$", line)
            if found and found.group(2) in headers:
                lines[index] = (f"comment{found.group(1)}{found.group(2)}{found.group(3)}{headers[found.group(2)]}"
                                f"{found.group(5)}")
                done.add(found.group(2))
        missing = set(headers) - done
        if missing:
            raise SystemExit(f"{path.name}: no comment line for {', '.join(sorted(missing))}")
        files[path] = "\n".join(lines)
    for path, text in files.items():
        path.write_text(text, encoding="utf-8", newline="\n")
    return f"{len(headers)} headers in symbols.txt and names.txt"


if __name__ == "__main__":
    print(apply(sys.argv[1]))
