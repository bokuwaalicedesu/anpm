"""Read supported printed diagrams from PNG pixels. Coordinates come from Tesseract TSV."""
from collections import defaultdict
import csv
from dataclasses import dataclass
from decimal import Decimal
from io import StringIO
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess


@dataclass(frozen=True)
class Line:
    text: str
    left: int
    right: int
    top: int
    bottom: int

    @property
    def middle(self):
        return (self.left + self.right) / 2


def read_ocr_word_rows(image):
    """OCR lines and their word boxes, in display order."""
    path = Path(image).resolve()
    with path.open("rb") as f:
        header = f.read(24)
    if len(header) != 24 or header[:8] != bytes.fromhex("89504e470d0a1a0a") or header[12:16] != b"IHDR":
        raise ValueError("A PNG attachment is required")
    w,h = struct.unpack(">II",header[16:24])
    if w*h > 8_000_000 or path.stat().st_size > 16_000_000:
        raise ValueError("PNG exceeds the bounded diagram reader")
    env = dict(os.environ, OMP_THREAD_LIMIT="1")
    binary = shutil.which("tesseract")
    if not binary:
        local = Path(env.get("XDG_CACHE_HOME",Path.home()/".cache"))/"anpm/ocr/root/usr"
        binary = str(local/"bin/tesseract")
        env.update(TESSDATA_PREFIX=str(local/"share/tesseract-ocr/4.00/tessdata"),
                   LD_LIBRARY_PATH=os.pathsep.join([str(local/"lib/x86_64-linux-gnu"),env.get("LD_LIBRARY_PATH","")]))
    output = subprocess.run([binary,str(path),"stdout","-l","eng","--oem","1","--psm","11","tsv"],
                            capture_output=True,check=True,timeout=10,env=env)
    lines = defaultdict(list)
    for word in csv.DictReader(StringIO(output.stdout.decode()),delimiter="\t",quoting=csv.QUOTE_NONE):
        if word["level"] == "5" and word["text"]:
            lines[tuple(word[k] for k in ("block_num","par_num","line_num"))].append(word)
    def box(words):
        xs = [int(x["left"]) for x in words]
        ys = [int(x["top"]) for x in words]
        return Line(" ".join(x["text"] for x in words), min(xs), max(x+int(v["width"]) for x,v in zip(xs,words)),
                    min(ys),max(y+int(v["height"]) for y,v in zip(ys,words)))
    rows = [(box(words), tuple(box([word]) for word in words)) for words in lines.values()]
    return sorted(rows, key=lambda row: (row[0].top, row[0].left))


def read_ocr(image):
    return [line for line, words in read_ocr_word_rows(image)]


def unique(values, description):
    if len(values) != 1:
        raise ValueError("Missing or ambiguous " + description)
    return values[0]


def under_label(lines, label, pattern):
    header = unique([l for l in lines if l.text.casefold()==label.casefold()],label)
    # Accept only the line beneath the caption whose center projects onto the
    # caption's horizontal span. This excludes oven tick labels and the other tuner.
    candidates = [m for l in lines if l.top >= header.bottom and header.left <= l.middle <= header.right
                  and (m := re.fullmatch(pattern,l.text,re.I))]
    return unique(candidates,label+" reading")


D = r"(-?\d{1,5}(?:\.\d{1,4})?)"


def oven_readout(lines):
    c,f = [Decimal(under_label(lines,"set temperature",D+r"\s*°?\s*"+u)[1]) for u in ("C","F")]
    if abs(c*9/5+32-f) > Decimal("0.5"):
        raise ValueError("The two displayed temperature scales disagree")
    return c,f


def tuner_readouts(lines):
    readings = {letter:Decimal(under_label(lines,"tuner "+letter,D+r"\s*MHz")[1]) for letter in "AB"}
    order = unique([m for l in lines if (m := re.fullmatch(
        r"difference\s*=\s*tuner\s*([AB])\s*[-−–—]\s*tuner\s*([AB])",l.text,re.I))],"subtraction order")
    a,b = order[1].upper(),order[2].upper()
    if a == b:
        raise ValueError("Expected two different tuner inputs")
    return a,readings[a],b,readings[b]


def sketch_tabs(lines):
    # Only drawings that explicitly describe the behavior of their tabs qualify.
    notes = unique([l for l in lines if l.text.casefold()=="interaction notes"],"interaction heading")
    titles = [l for l in lines if l.top < notes.top]
    if not titles:
        raise ValueError("Missing sketch title")
    title = titles[0].text
    tabs = []
    for l in lines:
        if l.top <= notes.bottom:
            continue
        m = re.fullmatch(r"(.+?)\s+tab\s+(?:→|->|>|[-–—])\s+(.+?)\s+[-·•:–—]\s+(.+)",l.text,re.I)
        if not m:
            raise ValueError("Unrecognized sketch instruction")
        tabs.append(m.groups())
    if not 2 <= len(tabs) <= 8 or len({t[0].casefold() for t in tabs}) != len(tabs):
        raise ValueError("Missing or ambiguous tab labels")
    if any(len(s)>90 or not re.fullmatch(r"[\w .,:'!?&()\-]+",s) for t in tabs for s in t):
        raise ValueError("Unsupported sketch label")
    return title,tabs
