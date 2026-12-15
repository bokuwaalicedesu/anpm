"""Display binary sizes without changing stored byte counts or research records."""

import re

_UNITS = ("B", "KiB", "MiB", "GiB", "TiB", "PiB", "EiB")


def format_size(count, *, exact=False):
    if count is None:
        return "Unmeasured"
    if abs(count) < 1024:
        return f"{count:,} B"
    amount = count
    for unit in _UNITS[1:]:
        amount /= 1024
        if abs(round(amount, 2)) < 1024:
            break
    number = f"{amount:.2f}".rstrip("0").rstrip(".")
    raw = f" ({count:,} B)" if exact else ""
    return f"{number} {unit}{raw}"


# Historical studies contain both "1024 B to 2048 B" and "1024 to 2048 B".
# Match a sequence only when its unit is explicit or given by the column.
_INTEGER = r"[+-]?(?:\d{1,3}(?:,\d{3})+|\d+)"
_UNIT = r"\s*(?:B|bytes?)\b"
_LINK = r"\s*(?:→|->|to|/|–)\s*"
_COUNTS = rf"{_INTEGER}(?:(?:{_UNIT})?{_LINK}{_INTEGER})*"
_SIZE = re.compile(rf"(?<![\w.,$]){_COUNTS}{_UNIT}")
_KIB = re.compile(rf"(?<![\w.,$])({_INTEGER}) KiB\b")
_QUALIFIERS = {
    "new": "of new data",
    "added": "added",
    "reserved": "reserved",
    "graph": "of graph data",
    "total scene-record": "for the complete scene record",
}
_QUALIFIED = re.compile(rf"(?<![\w.,$])({_INTEGER}) ({'|'.join(_QUALIFIERS)}){_UNIT}")


def measured_sizes(text, heading="", *, exact=False):
    """Format explicit sizes in measurement text. Prompt and answer text stays literal."""
    text = str(text)
    in_bytes = heading.lower().endswith(("bytes", "(bytes)")) or heading.endswith("(B)")
    if in_bytes and re.fullmatch(_COUNTS, text):
        text += " B"

    def convert(match):
        raw = match.group()
        parts = re.split(f"({_LINK})", raw)
        counts = [int(re.match(_INTEGER, p)[0].replace(",", "")) for p in parts[::2]]
        if all(abs(n) < 1024 for n in counts):
            return raw
        fields = [
            ("+" if source.startswith("+") else "") + format_size(n)
            for source, n in zip(parts[::2], counts)
        ]
        # Small savings can vanish on rounding. Keep a signed difference visible.
        delta = ""
        if len(counts) == 2 and counts[0] != counts[1] and fields[0] == fields[1]:
            change = counts[1] - counts[0]
            delta = f" ({'+' if change > 0 else ''}{format_size(change)})"
        if len({field.split()[-1] for field in fields}) == 1:
            fields[:-1] = [field.rsplit(" ", 1)[0] for field in fields[:-1]]
        parts[::2] = fields
        return "".join(parts) + (f" ({raw})" if exact else delta)

    def implicit(match):
        count = int(match[1].replace(",", ""))
        if abs(count) < 1024:
            return match.group()
        if match.re is _KIB:
            return format_size(count * 1024, exact=exact)
        return f"{format_size(count, exact=exact)} {_QUALIFIERS[match[2]]}"

    sized = _SIZE.sub(convert, text)
    return _QUALIFIED.sub(implicit, _KIB.sub(implicit, sized))
