"""Canonical clause forms for a single sale; semantic authorization stays with the learned scope root."""
import re

from moc_retail_context import RetailContextModel


ITEM = r"(?:the |a |an |my )?[a-z]+(?:[- ][a-z]+){0,2}"
PRICE = r"(?:[$€]\s*\d+(?:\.\d+)?|\d+(?:\.\d+)? (?:dollars|euros))"
RATE = r"\d+(?:\.\d+)?\s*(?:%|percent)"
TOKEN = r"(?:(?:a|an|the|my|our) )?(?:(?:valid|matching|promotional|promo|discount) )?(?:voucher|coupon|code|membership|card)"


def assertion(clause):
    # These frames consume an entire clause. Captured names, amounts and credential
    # modifiers go back through the original entity, premise and eligibility checks.
    if m := re.fullmatch(rf"(?:they want|they charge|the shop charges|the store charges) ({PRICE}) for ({ITEM})", clause):
        return f"{m[2]} costs {m[1]}"
    if m := re.fullmatch(rf"({ITEM})'s (?:price tag|tag|price label|label) (?:reads|says|shows|lists) ({PRICE})", clause):
        return f"{m[1]} costs {m[2]}"
    if m := re.fullmatch(rf"(?:there's|there is|we get) ({RATE}) off (.+)", clause):
        return f"{m[1]} off {m[2]}"
    if m := re.fullmatch(rf"({ITEM}) (?:is|are) ({RATE}) off", clause):
        if m[1] not in {"everything", "all items", "all products", "every item"}:
            return f"{m[2]} off {m[1]}"
    # "With a voucher" is a requirement. A separate assertion must establish possession.
    if m := re.fullmatch(rf"(?:only )?(?:with|upon presenting|on presentation of) ({TOKEN}),? (.+)", clause):
        return f"{assertion(m[2])}. {m[1]} is required"
    if m := re.fullmatch(rf"(?:present|show|bring) ({TOKEN}) (?:and|to get) (.+)", clause):
        return f"{assertion(m[2])}. {m[1]} is required"
    if m := re.fullmatch(rf"(?:the cashier|the store|the shop) (?:has accepted|accepted) (my (?:valid |matching |promotional )?(?:coupon|voucher|code|card))", clause):
        return f"i have {m[1]}"
    if m := re.fullmatch(rf"(everything|all items|all products) but (.+?) (is|are) ({RATE}) off", clause):
        return f"{m[1]} {m[3]} {m[4]} off except {m[2]}"
    if m := re.fullmatch(rf"({RATE}) off (?:throughout|across) the (?:whole |entire )?(?:store|shop), (.+?) (included|excluded)", clause):
        rel = "includes" if m[3] == "included" else "excludes"
        return f"everything is {m[1]} off. the discount {rel} {m[2]}"
    return clause


def canonical_prompt(prompt):
    text = " ".join(prompt.casefold().replace("’","'").replace("‘","'").split())
    if len(text)>1000 or text.count("?") != 1 or not text.endswith("?"):
        return prompt
    # Remove attribution only on a standalone, affirmative, fully quoted sign.
    text = re.sub(r"""(?:^|(?<=[.!;])\s+)(?:the|a) (?:sign|notice) (?:reads|says) (['"])([^'".!?;]+)\.?\1\.?(?=\s|$)""",
                  lambda m:" "+m[2]+".",text)
    parts = [s.strip() for s in re.split(r"(?<!\d)\.|\.(?!\d)|[;!]",text[:-1]) if s.strip()]
    if not parts:
        return prompt
    query = parts.pop()
    if m := re.fullmatch(rf"what(?:'s| is) ({ITEM}) going to cost(?: me)?|what will ({ITEM}) cost me",query):
        query = f"what is the final price of {m[1] or m[2]}"
    return ". ".join([*(assertion(s) for s in parts), query])+"?"


class PhrasingModel:
    def __init__(self, scope):
        self.scope = scope

    @classmethod
    def load(cls,path):
        return cls(RetailContextModel.load(path))

    def predict(self, prompt):
        clean = canonical_prompt(prompt)
        result = self.scope.predict(clean)
        if clean.casefold() != prompt.casefold():
            result["trace"].insert(0,dict(context="retail.clause_forms",status="parsed",detail=clean))
        return result
