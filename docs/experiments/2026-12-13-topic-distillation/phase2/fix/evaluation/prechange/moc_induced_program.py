"""Infer a bounded unsigned integer mapping from independent input/output observations.

The search covers integer affine functions with slope -32..32 and floor or ceiling
division by 2..32, optionally translated by a signed 31-bit offset after division.
Zero slope includes constants. One demonstration fixes the offset of every candidate.
Inference evaluates a single compact instruction inside its declared finite domain.
"""
from dataclasses import dataclass
from functools import lru_cache

LIMIT = (1 << 31) - 1
MAX_PARAMETER = 32
MAX_DOMAIN = 4096
MAX_SAMPLES = 256
VERSION = 0x10
IDENTITY, CONSTANT, AFFINE, FLOOR, CEIL = range(5)
HAS_OFFSET = 8
OPERATIONS = ("identity", "constant", "affine", "floor_divide", "ceil_divide")


class InductionError(ValueError):
    def __init__(self, reason, stats=None):
        super().__init__(reason)
        self.stats = dict(stats or {})


def _is_value(value):
    return type(value) is int and 0 <= value <= LIMIT


def _check_domain(minimum, maximum):
    if (not _is_value(minimum) or not _is_value(maximum)
            or not 5 <= maximum - minimum + 1 <= MAX_DOMAIN):
        raise InductionError("Expected a domain of 5..4096 consecutive unsigned 31-bit integers")


def _samples(pairs, minimum, maximum, stats):
    try:
        iterator = iter(pairs)
    except TypeError:
        raise InductionError("Expected a collection of integer observation pairs", stats) from None
    rows = {}
    for pair in iterator:
        if isinstance(pair, dict) and set(pair) == {"input", "output"}:
            x, y = pair["input"], pair["output"]
        elif isinstance(pair, (list, tuple)) and len(pair) == 2:
            x, y = pair
        else:
            raise InductionError("Expected an integer input and output for each example", stats)
        if not _is_value(x) or not minimum <= x <= maximum or not _is_value(y):
            raise InductionError("Invalid observation or input outside the declared domain", stats)
        if x in rows:
            raise InductionError("Repeated observation input", stats)
        if len(rows) == MAX_SAMPLES:
            raise InductionError("Too many observations", stats)
        rows[x] = y
    return rows


def _uint(value):
    result = bytearray()
    while value >= 128:
        result.append((value & 127) | 128)
        value >>= 7
    result.append(value)
    return result


def _zigzag(value):
    return value * 2 if value >= 0 else -value * 2 - 1


def _signed(value):
    return -(value // 2) - 1 if value & 1 else value // 2


def _read_uint(data, position):
    value = 0
    for shift in range(0, 35, 7):
        if position == len(data):
            break
        octet = data[position]
        position += 1
        value |= (octet & 127) << shift
        if not octet & 128:
            if (shift and not octet) or value > 2 * LIMIT:
                break
            return value, position
    raise InductionError("Truncated or noncanonical integer in induced program")


@dataclass(frozen=True)
class _Rule:
    operation: int
    factor: int
    offset: int

    def apply(self, x):
        if self.operation == FLOOR:
            return x // self.factor + self.offset
        if self.operation == CEIL:
            return -(-x // self.factor) + self.offset
        return x * self.factor + self.offset

    def pack(self, low, high):
        """Version/opcode, lower bound, span, and only the operands actually needed."""
        op = self.operation
        if op == AFFINE and self.factor == 0:
            op = CONSTANT
        elif op == AFFINE and self.factor == 1 and self.offset == 0:
            op = IDENTITY
        shift = op in (AFFINE, FLOOR, CEIL) and self.offset != 0
        encoded = bytearray([VERSION | op | (HAS_OFFSET if shift else 0)])
        encoded.extend(_uint(low))
        encoded.extend(_uint(high - low))
        if op == CONSTANT:
            encoded.extend(_uint(self.offset))
        elif op != IDENTITY:
            encoded.extend(_uint(_zigzag(self.factor) if op == AFFINE else self.factor))
            if shift:
                encoded.extend(_uint(_zigzag(self.offset)))
        return bytes(encoded)


@lru_cache(maxsize=256)
def _decode(data):
    if data[0] >> 4 != 1:
        raise InductionError("Unsupported or damaged induced program")
    opcode = data[0] & 7
    shifted = bool(data[0] & HAS_OFFSET)
    low, position = _read_uint(data, 1)
    span, position = _read_uint(data, position)
    high = low + span
    _check_domain(low, high)
    if opcode == IDENTITY:
        rule = _Rule(AFFINE, 1, 0)
    elif opcode == CONSTANT:
        value, position = _read_uint(data, position)
        rule = _Rule(AFFINE, 0, value)
    elif opcode in (AFFINE, FLOOR, CEIL):
        factor, position = _read_uint(data, position)
        if opcode == AFFINE:
            factor = _signed(factor)
            if not -MAX_PARAMETER <= factor <= MAX_PARAMETER:
                raise InductionError("Invalid multiplier in induced program")
        elif not 2 <= factor <= MAX_PARAMETER:
            raise InductionError("Invalid divisor in induced program")
        offset = 0
        if shifted:
            raw, position = _read_uint(data, position)
            offset = _signed(raw)
        rule = _Rule(opcode, factor, offset)
    else:
        raise InductionError("Unknown induced opcode")
    # Each operation is monotone throughout this interval; the extrema are endpoints.
    if (position != len(data) or not _is_value(rule.apply(low)) or not _is_value(rule.apply(high))
            or rule.pack(low, high) != data):
        raise InductionError("Noncanonical or out-of-range induced program")
    return opcode, low, high, rule


def _program(data):
    if type(data) is not bytes or not 3 <= len(data) <= 18:
        raise InductionError("An induced program must be between 3 and 18 packed bytes")
    return _decode(data)


def describe(program):
    """Decode the operation, its signed parameters and inclusive input bounds."""
    opcode, low, high, rule = _program(program)
    return dict(operation=OPERATIONS[opcode], minimum=low, maximum=high,
                factor=rule.factor, offset=rule.offset)


def evaluate(program, value):
    """Run this verified mapping on a single value inside its declared interval."""
    _, low, high, rule = _program(program)
    if not _is_value(value) or not low <= value <= high:
        raise InductionError("Input outside the verified integer domain")
    return rule.apply(value)


def _hypotheses(x, y):
    for operation, factors in ((AFFINE, range(-MAX_PARAMETER, MAX_PARAMETER + 1)),
                               (FLOOR, range(2, MAX_PARAMETER + 1)),
                               (CEIL, range(2, MAX_PARAMETER + 1))):
        for factor in factors:
            base = _Rule(operation, factor, 0)
            offset = y - base.apply(x)
            if abs(offset) <= LIMIT:
                yield _Rule(operation, factor, offset)


def synthesize(demonstrations, challenges, *, minimum, maximum):
    """Return (packed program, audit counts) or raise InductionError with its counts.

    Freeze the shortest demo-consistent candidate before reading challenge outputs.
    Fresh observations must confirm it. All surviving candidates must then agree at
    every integer in the declared domain. Finite evidence does not identify rules
    outside this family and serving declines inputs outside the checked interval.
    """
    _check_domain(minimum, maximum)
    stats = dict(domain_points=maximum - minimum + 1, candidate_count=0,
                 in_range_candidates=0, demo_survivors=0, challenge_survivors=0)
    training = _samples(demonstrations, minimum, maximum, stats)
    stats["demonstrations"] = len(training)
    if len(training) < 3:
        raise InductionError("At least three distinct demonstrations are required", stats)

    x, y = min(training.items())
    fits = []
    for rule in _hypotheses(x, y):
        stats["candidate_count"] += 1
        if not (_is_value(rule.apply(minimum)) and _is_value(rule.apply(maximum))):
            continue
        stats["in_range_candidates"] += 1
        if all(rule.apply(arg) == value for arg, value in training.items()):
            fits.append((rule.pack(minimum, maximum), rule))
    stats["demo_survivors"] = len(fits)
    if not fits:
        raise InductionError("No bounded integer rule fits the demonstrations", stats)
    # Executable length is the description length. Lexicographic byte order is the
    # stable tie break and never depends on challenge targets or evidence order.
    fits.sort(key=lambda entry: (len(entry[0]), entry[0]))
    program, chosen = fits[0]
    stats["demo_candidate"] = describe(program)

    evidence = _samples(challenges, minimum, maximum, stats)
    stats["challenges"] = len(evidence)
    if len(evidence) < 2 or training.keys() & evidence.keys():
        raise InductionError("At least two disjoint fresh challenges are required", stats)
    seen = training.keys() | evidence.keys()
    first, last = min(seen), max(seen)
    if (2 * (last - first) < maximum - minimum
            or not 2 * first < minimum + maximum < 2 * last):
        raise InductionError("Examples must span half the interval and cover both sides of its midpoint", stats)
    survivors = [rule for _, rule in fits if all(rule.apply(arg) == value for arg, value in evidence.items())]
    stats["challenge_survivors"] = len(survivors)
    if chosen not in survivors:
        raise InductionError("Independent challenges refuted the frozen demonstration candidate", stats)
    for other in survivors:
        if other == chosen:
            continue
        for arg in range(minimum, maximum + 1):
            if chosen.apply(arg) != other.apply(arg):
                stats["disagreement_input"] = arg
                raise InductionError("Surviving rules disagree inside the declared domain", stats)
    stats["program_bytes"] = len(program)
    return program, stats
