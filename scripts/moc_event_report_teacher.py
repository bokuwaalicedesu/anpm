"""Bridge the C++ event-report trainer to the existing metered teacher and checkpoint APIs."""

import ctypes as C
from functools import lru_cache
from hashlib import sha256
import json
import re

from moc_connected_teacher import teacher_configuration
from moc_context_links import contract_id
from moc_count_guard_language import obj, STRING
from moc_event_scope import _split_request, key
from moc_event_teacher import enum
from moc_packed_index import library_path
from moc_role_teacher import call
from moc_router_cycle import _lock, _read, _save

VERSION = "event-report-lesson.v1"
CALLBACK = C.CFUNCTYPE(
    C.c_int,
    C.c_void_p,
    C.c_char_p,
    C.c_char_p,
    C.c_char_p,
    C.c_char_p,
    C.c_void_p,
    C.c_size_t,
)


def folder_for(store, item):
    return (
        store.path
        / VERSION
        / contract_id(teacher_configuration())
        / contract_id([item["teacher_id"], item["prompt"]])
    )


@lru_cache(maxsize=1)
def library():
    dll = C.CDLL(str(library_path().with_name("libanpm_report_teacher.so")))
    f = dll.anpm_race_teach_report
    f.argtypes = [
        C.c_char_p,
        C.c_char_p,
        C.c_char_p,
        CALLBACK,
        C.c_void_p,
        C.c_void_p,
        C.c_size_t,
    ]
    f.restype = C.c_int
    return f


def proposal(folder, prompt, answer):
    split = _split_request(prompt)
    if not split:
        return None
    q, start, end = split
    errors = []

    @CALLBACK
    def callback(_ctx, what, policy, raw, spec, dst, capacity):
        try:
            fields = json.loads(spec)
            schema = obj({k: enum(*v) if v else STRING for k, v in fields.items()})
            key = (
                what.decode()
                + "-"
                + contract_id([policy.decode(), json.loads(raw), schema])[:20]
            )
            _, result = call(folder, key, policy.decode(), json.loads(raw), schema)
            values = [result[k] for k in fields]
            if any(
                not isinstance(v, str) or not v or "\n" in v or "\x00" in v
                for v in values
            ):
                raise ValueError("Bad structured teacher field.")
            payload = ("\n".join(values)).encode() + b"\0"
            if len(payload) > capacity:
                raise ValueError("Oversized teacher message.")
            C.memmove(dst, payload, len(payload))
            return 0
        except Exception as exc:
            errors.append(exc)
            return 1

    output = C.create_string_buffer(16384)
    status = library()(
        q.encode(),
        prompt[start:end].encode(),
        answer.encode(),
        callback,
        None,
        output,
        C.sizeof(output),
    )
    if errors:
        raise errors[0]
    if status == 1:
        raise ValueError(output.value.decode())
    if status:
        raise RuntimeError(output.value.decode() or "Native teacher interface error.")
    return json.loads(output.value)


def qualify(item, store, guess):
    from moc_native_report_admission import publish
    from moc_event_scope import infer

    prompt = item.get("prompt", "")
    if (
        not _split_request(prompt)
        or item.get("image_present")
        or not item.get("teacher_id")
        or item.get("teacher_finish") != "eos"
    ):
        return None
    identity = teacher_configuration()
    if (
        item.get("teacher_adapter", identity["adapter"]) != identity["adapter"]
        or item.get("teacher_identity")
        and item["teacher_identity"] != identity
    ):
        return None
    folder = folder_for(store, item)

    def accepted(digest):
        return dict(
            decision="admitted",
            rules=[],
            proposed_domain=key()["domain"],
            contract_id=digest,
            parent=contract_id(key()),
            reason="Inkling verified the wording under changed participants, standings and measurement orders.",
        )

    with _lock(folder / "learn.lock", blocking=True):
        try:
            old = infer(prompt, store)
            if old:
                proof_path = folder / "proof.json"
                if proof_path.is_file():
                    proof = _read(proof_path)
                    if (
                        proof.get("job_id") == item["id"]
                        and proof.get("teacher_id") == item["teacher_id"]
                        and proof.get("source") == prompt
                        and proof.get("teacher") == identity
                        and proof.get("visible_sha256")
                        == sha256(item["teacher_answer"].encode()).hexdigest()
                    ):
                        for digest in old.get("used_language_extensions", []):
                            rec = store.lookup_id(digest)
                            if rec and rec["provenance"].get("proof") == contract_id(
                                proof
                            ):
                                return accepted(digest)
                return None
            learned = proposal(folder, prompt, item["teacher_answer"])
            if not learned:
                return None
            delta = learned["delta"]
            proof = dict(
                schema=VERSION,
                job_id=item["id"],
                teacher_id=item["teacher_id"],
                teacher=identity,
                source=prompt,
                visible_sha256=sha256(item["teacher_answer"].encode()).hexdigest(),
                lesson=learned,
                receipts={
                    f.name: _read(f)["native"]["id"]
                    for f in sorted(folder.glob("*.json"))
                    if f.name != "proof.json"
                },
            )
            _save(folder / "proof.json", proof)
            evidence = dict(
                source=VERSION,
                teacher_request_id=item["teacher_id"],
                teacher_answer_sha256=proof["visible_sha256"],
                proof=contract_id(proof),
                source_path=str(folder.relative_to(store.path)),
            )
            digest = publish(store, delta, evidence)
            if store.lookup_id(digest)["provenance"] != evidence:
                raise ValueError("An earlier observation already owns this language.")
            return accepted(digest)
        except (KeyError, ValueError) as exc:
            return dict(
                decision="withheld", rules=[], proposed_domain=guess, reason=str(exc)
            )


def applies(item, store):
    """Route only the two-fragment acquisition jobs beyond ordinary single-form updates."""
    from moc_event_update_teacher import segments
    from moc_event_updates import load_model
    from moc_event_scope import _bind_question

    prompt = item.get("prompt", "")
    cut = _split_request(prompt)
    if not cut:
        return False
    q, a, b = cut
    passage = prompt[a:b]
    if len(re.findall(r"\b[A-Z][a-z]{1,21}\b", passage)) < 2 or not re.search(
        r"\b(?:and|while|whereas)\b|, +with ", passage
    ):
        return False
    if (folder_for(store, item) / "proof.json").is_file():
        return True
    model = load_model(store)
    if model is None:
        return False
    simplified = segments(prompt)
    return not simplified or (
        not _bind_question(q, model)
        and any(form not in model["pred"] for form in simplified["pred"])
    )
