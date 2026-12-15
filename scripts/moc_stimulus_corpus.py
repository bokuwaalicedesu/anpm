"""Normalize public training records into bounded prompts for a frozen teacher. No inference."""

import hashlib
import re
import unicodedata

MAX_BYTES = 2500
PASSAGE_BYTES = 1850
PASSAGE_TASKS = (
    "Summarize the main idea of this passage and support it with one detail from the text.",
    "Explain a concept from this passage using an example supported by the passage.",
    "State one relationship described in this passage and the evidence the passage gives for it.",
    "What question can this passage answer? Give the question and an answer grounded in the passage.",
)


def identity(text):
    canonical = " ".join(unicodedata.normalize("NFKC", text).casefold().split())
    return hashlib.sha256(canonical.encode("utf-8")).digest()


def split_for(key):
    bucket = int.from_bytes(key[:4], "big") % 1000
    if bucket < 10:
        return "test"
    if bucket < 20:
        return "validation"
    return "train"


def instruction(messages):
    instructions = []
    for turn in messages or ():
        text = turn.get("content")
        if not isinstance(text, str) or not text.strip():
            return None, "empty_turn"
        text = text.strip()
        if turn.get("role") == "system":
            instructions.append(text)
        elif turn.get("role") == "user":
            # Source system text stays inside the user's stimulus. It cannot replace the harness policy.
            prompt = (
                "Source task instructions:\n" + "\n".join(instructions) + "\n\nUser input:\n" + text
                if instructions
                else text
            )
            if len(prompt.encode()) > MAX_BYTES:
                return None, "instruction_exceeds_budget"
            return (text, prompt), None
        else:
            return None, "no_independent_first_user_turn"
    return None, "no_user_turn"


def from_document(text):
    if not isinstance(text, str):
        return None, "empty_document"
    passage = text.strip()
    encoded = passage.encode()
    if len(encoded) > PASSAGE_BYTES:
        prefix = encoded[:PASSAGE_BYTES].decode("utf-8", errors="ignore")
        stops = list(re.finditer(r"""[.!?]["'’”)]*(?=\s)|\n(?=\s*\n)""", prefix))
        if not stops:
            return None, "no_complete_passage"
        passage = prefix[: stops[-1].end()].strip()
    if len(passage) < 120:
        return None, "short_passage"
    key = identity(passage)
    task = PASSAGE_TASKS[key[8] % len(PASSAGE_TASKS)]
    return (passage, task + "\n\nSource passage:\n" + passage), None
