"""Recognize color-edit directives before normal text or new-scene generation."""
import re

_START = re.compile(r"^(?:please\s+)?(?:make|paint|repaint|recolou?r|turn|change|set)\s+"
                    r"(?:(?:only|just)\s+)?(?:it\b|this\b|that\b|its\b|the\b|both\b|all\b)", re.I)
_COLOR = re.compile(r"\b(?:colou?r|black|white|gray|grey|silver|red|maroon|orange|gold|yellow|olive|lime|"
                    r"green|teal|cyan|aqua|blue|navy|purple|violet|magenta|fuchsia|pink|brown|coral|"
                    r"salmon|turquoise|ivory|indigo|lavender)\b|#[a-f0-9]{3,6}\b", re.I)


_FULL_SCENE = re.compile(r"^(?:please\s+)?(?:make|render|create|draw|show)\s+the\s+same\s+"
                         r"(?:studio\s+still\s+life|still\s+life|scene|composition)\s*[:;,]", re.I)


def is_edit_request(prompt):
    if not isinstance(prompt,str) or not _COLOR.search(prompt) or _FULL_SCENE.match(prompt.strip()):
        return False
    text=prompt.strip()
    if _START.match(text):
        return True
    # A preserved-object directive may precede the paint request. Both clauses
    # must still pass the scene revision and rule checks before execution.
    if re.match(r"^(?:please\s+)?(?:render|draw|create|generate|show|build|sketch|add|make\s+(?:a|an))\b",text,re.I):
        return False
    parts=re.split(r"\s*(?:[.;,]\s*(?:and\s+)?|\band\s+|\bwhile\s+)\s*",text.rstrip(".!"),flags=re.I)
    return len(parts)==2 and bool(_START.match(parts[1]))
