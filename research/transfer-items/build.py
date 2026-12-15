"""Reproduce the serving lexicon from wordnet-base 1:3.0-36.

Run: python research/transfer-items/build.py /usr/share/wordnet > scripts/data/transfer-items.txt
Only first-ranked noun senses that descend from the selected Princeton synsets qualify.
"""
from pathlib import Path
from functools import cache
import sys

source = Path(sys.argv[1])
parents = {}
for line in (source / "data.noun").read_text().splitlines():
    if not line[0].isdigit():
        continue
    fields = line.partition("|")[0].split()
    start = 4 + 2 * int(fields[3], 16)
    pointers = fields[start+1:start+1+4*int(fields[start])]
    parents[fields[0]] = [pointers[i+1] for i in range(0, len(pointers), 4) if pointers[i] in {"@", "@i"}]

@cache
def ancestry(offset):
    return {offset}.union(*(ancestry(parent) for parent in parents[offset]))

# Categories are intentionally narrow. Person, measure, substance and abstract noun senses are excluded.
roots = {"07705931", "03489162", "03964744", "04608567", "03621049"}
words = []
for row in (source / "index.noun").read_text().splitlines():
    if row.startswith(" "):
        continue
    fields = row.split()
    word = fields[0]
    first_sense = fields[6+int(fields[3])]
    if word.isascii() and word.isalpha() and (ancestry(first_sense) & roots):
        words.append(word)
print("\n".join(sorted(words)))
