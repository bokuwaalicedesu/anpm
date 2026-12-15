"""Trusted, versioned compilers and independent verifiers advertised to portable teachers."""

from dataclasses import dataclass
from functools import partial
from hashlib import sha256
from importlib import import_module
import ast
import os
import re
from typing import Callable

from moc_goods_apps import context
from moc_goods_ir import check_actions, check_math, compile_actions, compile_function, expressions
from moc_ram import encode

IMPLEMENTATION = {
    "type": "object",
    "properties": {"implementation": {"type": "string"}},
    "required": ["implementation"],
    "additionalProperties": False,
}


@dataclass(frozen=True)
class Capability:
    name: str
    version: str
    contract: dict
    claim_domain: str
    inputs: tuple
    outputs: tuple
    instruction: str
    proposal_schema: dict
    compile: Callable
    check: Callable
    teaching_examples: tuple = ()
    diagnose: Callable | None = None
    revision_schema: dict | None = None
    revision_instruction: str = ""

    @property
    def accepted_schema(self):
        if self.revision_schema:
            return {"anyOf": [self.proposal_schema, self.revision_schema]}
        return self.proposal_schema

    @property
    def graph_id(self):
        return sha256(encode(self.contract)).hexdigest()

    def description(self):
        return dict(
            capability=self.name,
            version=self.version,
            graph_id=self.graph_id,
            contract=self.contract,
            inputs=self.inputs,
            outputs=self.outputs,
            task=self.instruction,
            proposal_schema=self.accepted_schema,
            teaching_examples=self.teaching_examples,
        )


def integer(kind, proposal):
    if "implementation" in proposal:
        return compile_function(kind, proposal["implementation"])

    def expression(key):
        # Parse a single expression. An assignment, return statement or second
        # statement cannot escape into the function that the compiler inspects.
        tree = ast.parse(proposal[key].strip(), mode="eval")
        return ast.unparse(tree.body)

    if kind == "math":
        return compile_function(
            kind, "def extend(unit_price_cents, quantity):\n    return " + expression("subtotal_cents")
        )

    source = (
        "def levy(subtotal_cents, rate_bps):\n    tax_cents = "
        + expression("tax_cents")
        + "\n    return tax_cents, "
        + expression("total_cents")
    )
    return compile_function(kind, source)


def integer_diagnostic(kind, proposal):
    """Describe syntax mistakes without supplying the candidate under evaluation."""
    if "implementation" not in proposal:
        issues = []
        for key, expression in proposal.items():
            try:
                tree = ast.parse(expression, mode="eval")
            except SyntaxError as exc:
                issues.append(f"{key} has invalid expression syntax ({exc.msg}).")
                continue
            for node in ast.walk(tree):
                if isinstance(node, ast.BinOp) and not isinstance(
                    node.op, (ast.Add, ast.Sub, ast.Mult, ast.FloorDiv)
                ):
                    issues.append(f"{key} uses {type(node.op).__name__}, which is outside the contract.")
                if isinstance(node, ast.Call):
                    issues.append(f"{key} calls a function, which is outside the contract.")
        if kind == "math":
            issues.append("Give one expression that takes unit_price_cents and quantity to subtotal_cents.")
            return " ".join(issues)
        if not issues:
            try:
                blob = integer("economics", proposal)
            except (TypeError, ValueError, SyntaxError):
                blob = None
            if blob:
                for base, rate, expected in ((850, 1000, (85, 935)), (10, 2500, (3, 13))):
                    actual = expressions(blob, (base, rate), 2)
                    if actual != expected:
                        issues.append(
                            f"On the supplied example ({base}, {rate}) your expressions yielded "
                            f"{actual}; the expected output was {expected}."
                        )
        # This is guidance on the integer representation, independent of the
        # requested good, its price, its tax or the frozen evaluation cases.
        issues.append(
            "Keep the numerator exact through multiplication. Rounding the rate before "
            "multiplication loses the fractional rate. For half-up rounding of an integer "
            "ratio, the threshold lies halfway between consecutive multiples of the denominator. "
            "For example, 37 eighths rounds to 5: (37 + 4) // 8. "
            "Use only the declared variables and + - * // in your expressions."
        )
        return " ".join(issues)
    code = proposal["implementation"]
    issues = []
    try:
        ast.parse(code)
    except SyntaxError as exc:
        issues.append(f"Line {exc.lineno} is invalid Python ({exc.msg}).")
    if re.search(r"(?<!/)/(?!/)", code):
        issues.append("Single slash / produces a float and is forbidden. Use // for integer floor division.")
    if re.search(r"\b(?:int|float|round)\s*\(", code) or re.search(r"\b\d+\.\d+", code):
        issues.append("Remove conversion calls, floating-point literals and rounding calls.")
    issues.append(
        "For example, a different task, the rounded-up midpoint of whole numbers, can be written "
        "as def midpoint(a, b): followed by a newline and four spaces then return (a + b + 1) // 2. "
        "Use a closing brace only in the outer JSON, never in the Python function."
    )
    return " ".join(issues)


def cli(proposal):
    return compile_actions(proposal["implementation"])


INTEGER_LANGUAGE = (
    " Supply a single Python function as the implementation string. Two nonnegative integer parameters. "
    "Use integer literals up to 65535, local assignments, +, -, *, floor division by positive literal "
    "integers and a final return. No imports, annotation requirements, external tools or floating point."
)


def registry():
    caps = [
        Capability(
            "line_subtotal",
            "goods-integer-v1",
            context("math"),
            "goods_app_component",
            ("unit_price_cents", "quantity"),
            ("subtotal_cents",),
            "Teach extended line price. Define extend(unit_price_cents, quantity) returning the subtotal "
            "in integer cents for that many identical items." + INTEGER_LANGUAGE,
            IMPLEMENTATION,
            partial(integer, "math"),
            partial(check_math, "math"),
            diagnose=partial(integer_diagnostic, "math"),
            revision_schema={
                "type": "object",
                "properties": {"subtotal_cents": {"type": "string"}},
                "required": ["subtotal_cents"],
                "additionalProperties": False,
            },
            revision_instruction="Use the one-expression response format. The subtotal_cents field must contain "
            "only an arithmetic expression using unit_price_cents and quantity. Choose the "
            "operation that gives the extended line price. No assignment, function or return.",
        ),
        Capability(
            "exclusive_tax",
            "goods-integer-v1",
            context("economics"),
            "goods_app_component",
            ("subtotal_cents", "rate_bps"),
            ("tax_cents", "total_cents"),
            "Teach a fictional exclusive sales tax. Define levy(subtotal_cents, rate_bps). "
            "The rate is given in basis points: 10000 means 100 percent. Calculate tax on the entire line, "
            "round to the nearest cent with exact halves rounded up, then return a tuple "
            "(tax_cents, total_cents_including_tax)." + INTEGER_LANGUAGE,
            IMPLEMENTATION,
            partial(integer, "economics"),
            partial(check_math, "economics"),
            (
                "On 850 cents at 1000 basis points, tax is 85 cents and total is 935 cents.",
                "On 10 cents at 2500 basis points, tax is 3 cents and total is 13 cents.",
            ),
            partial(integer_diagnostic, "economics"),
            {
                "type": "object",
                "properties": {"tax_cents": {"type": "string"}, "total_cents": {"type": "string"}},
                "required": ["tax_cents", "total_cents"],
                "additionalProperties": False,
            },
            "Use the two-expression response format for this revision. Return one bare integer arithmetic "
            "expression string per output, with no assignment, function, prose or line breaks. "
            "Inputs are subtotal_cents and rate_bps. The second expression may also use tax_cents. "
            "Allowed operators: +, -, *, //, parentheses and integer literals. Write each output "
            "expression yourself. A basis point is one ten-thousandth. At exact half cents, round up.",
        ),
        Capability(
            "receipt_cli",
            "goods-cli-v1",
            context("python"),
            "goods_app_component",
            ("argv", "calculation", "labels"),
            ("stdout", "exit_status"),
            "Teach a positional command-line interface. Order these action names into a space-separated "
            "implementation: APPLY calculates, ARGS reads arguments, ARITY checks their count, LABEL prints "
            "the requested outputs, NATURAL checks nonnegative integers, PARSE converts arguments.",
            IMPLEMENTATION,
            cli,
            check_actions,
        ),
    ]
    for driver in filter(None, os.environ.get("ANPM_TEACHING_PLUGINS", "").split(",")):
        module, sep, name = driver.strip().partition(":")
        if not sep or not name.isidentifier() or not all(s.isidentifier() for s in module.split(".")):
            raise ValueError("Expected a trusted capability provider as module:function")
        caps.extend(getattr(import_module(module), name)())
    out = {}
    graphs = set()
    for cap in caps:
        if not isinstance(cap, Capability) or not re.fullmatch(r"[a-z][a-z0-9_-]{0,63}", cap.name):
            raise ValueError("Invalid registered teaching capability")
        if cap.name in out or cap.graph_id in graphs:
            raise ValueError("Duplicate portable capability name or contract")
        if not cap.version or not cap.claim_domain or not callable(cap.compile) or not callable(cap.check):
            raise ValueError("Capability needs executable verification and a versioned claim domain")
        out[cap.name] = cap
        graphs.add(cap.graph_id)
    return out
