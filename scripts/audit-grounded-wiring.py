"""Count type-compatible compositions of the current acyclic grounded vocabulary."""
import argparse
from collections import defaultdict
from functools import lru_cache
import json
from math import prod
from pathlib import Path

from moc_grounded_compiler import OUTPUTS
from moc_grounded_ops import GROUND_OPS


def choices(signatures, outputs):
    producers = defaultdict(list)
    for name, (args, result) in signatures.items():
        producers[result].append((name, args))

    @lru_cache(maxsize=None)
    def count(result, active=()):
        if result in active:
            raise ValueError("Unbounded recursive vocabulary. Specify a depth before counting.")
        # The slots are ordered. Two inputs may legally read the same earlier value.
        return sum(prod(count(t, active+(result,)) for t in args) for _, args in producers[result])

    return {domain: {"output_type": target,"rooted_expressions": count(target)}
            for domain, target in outputs.items()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    out = parser.parse_args().output
    data = {"method":"Given the requested output type, count legal rooted expressions using only operation "
            "signatures. Count operand order and permit sharing. Ignore permutations of independent "
            "instructions, runtime values, teacher responses and semantic guards. No neural calls.",
            "primitive_count":len(GROUND_OPS), "choices":choices(GROUND_OPS, OUTPUTS)}
    text = json.dumps(data, indent=2)+"\n"
    if out:
        with out.open("x") as f:
            f.write(text)
    print(text)
