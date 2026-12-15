"""Stable opcode order and ordered input/output types for grounded pathway records.

Append new instructions at the end. A change to existing semantics requires a new policy.
"""
SCHEMA = "anpm.grounded-dag.v1"
GROUND_OPS = {
    "bag_count": ((), "Count"),
    "retail_quote": ((), "Quote"),
    "unit_price": (("Quote",), "Price"),
    "multiply_price": (("Price", "Count"), "Subtotal"),
    "quote_receipt": (("Quote", "Count", "Subtotal"), "Receipt"),
    "source_png": ((), "Image"),
    "read_ocr": (("Image",), "OCR lines"),
    "oven_readout": (("OCR lines",), "Display pair"),
    "equivalent_scales": (("Display pair",), "Oven report"),
    "source_celsius": ((), "Celsius"),
    "scale_nine_fifths": (("Celsius",), "Fahrenheit difference"),
    "plus_32": (("Fahrenheit difference",), "Fahrenheit"),
    "worked_conversion": (("Celsius", "Fahrenheit"), "Conversion"),
    "sketch_tabs": (("OCR lines",), "Tab specification"),
    "render_tabs": (("Tab specification",), "Tabbed page"),
    "reference_instant": ((), "Instant"),
    "request_zone": ((), "Zone"),
    "local_date": (("Instant", "Zone"), "Local date"),
    "add_one_day": (("Local date",), "Requested date"),
    "weekday": (("Requested date",), "Weekday"),
    "svg_ticket": (("Zone", "Weekday"), "Ticket"),
    "tuner_readouts": (("OCR lines",), "Tuner pair"),
    "first_operand": (("Tuner pair",), "Frequency"),
    "second_operand": (("Tuner pair",), "Frequency"),
    "subtract_mhz": (("Frequency", "Frequency"), "Difference"),
    "render_logger": (("Tuner pair", "Difference"), "Radio script"),
    "source_fahrenheit": ((), "Fahrenheit"),
    "minus_32": (("Fahrenheit",), "Fahrenheit difference"),
    "scale_five_ninths": (("Fahrenheit difference",), "Celsius"),
    "worked_reverse_conversion": (("Fahrenheit", "Celsius"), "Reverse conversion"),
}

# Extra domains using the packed typed-node format have their own teacher
# vocabularies. Preserve the original grounded teacher's opcode catalogue.
from moc_linear_factor import SIGNATURES as FACTOR_SIGNATURES
from moc_repeated_choices import SIGNATURES as CHOICE_SIGNATURES
CODEC_OPS = {**GROUND_OPS, **FACTOR_SIGNATURES, **CHOICE_SIGNATURES}
