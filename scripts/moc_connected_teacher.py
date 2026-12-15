"""A single text-lesson request contract for the instrumented engine and external teachers."""
from contextvars import ContextVar
from hashlib import sha256
from importlib import import_module
import json
import os
from pathlib import Path
from time import perf_counter

LESSON_TEACHER = ContextVar("anpm_lesson_teacher", default=None)


class IncompleteStructuredResponse(ValueError):
    """A teacher completed a call without producing a complete structured lesson."""

    def __init__(self, receipt):
        super().__init__("Structured teacher response was empty or incomplete")
        self.receipt = receipt


def adapter_id():
    return os.environ.get("ANPM_TEACHER_ADAPTER") or "native"


def teacher_configuration():
    """Comparable public identity at the start of a lesson. Keys and URLs stay in the process."""
    key=adapter_id()
    if key=="http":
        from moc_teacher_http import config
        return config()[-1]
    if key=="native":
        from path_native_client import ALIAS, DEFAULT_URL
        endpoint=os.getenv("ANPM_NATIVE_URL",DEFAULT_URL).rstrip("/")
        return {"adapter":"native","model":ALIAS,"endpoint_sha256":sha256(endpoint.encode()).hexdigest(),"revision":None}
    return {"adapter":key,"model":os.getenv("ANPM_TEACHER_MODEL") or None,
            "endpoint_sha256":None,"revision":None}


def capabilities():
    key=adapter_id()
    if key=="http":
        from moc_teacher_http import config
        settings=config()
        mode,gbnf=settings[5:7]
    else:
        mode,gbnf=("json_grammar_and_local_schema","on") if key=="native" else ("prompt","adapter")
    return {"input":["text"],"output":["text"],"structured":mode,"choice_validation":"local",
            "gbnf":gbnf,"usage":"native_positions" if key=="native" else
            "provider_tokens_if_reported" if key=="http" else "adapter_reported"}


def valid_meter(result):
    """API usage may be absent. Native observations still require actual decoder counts."""
    p,d=result.get("prompt_rows"),result.get("decode_rows")
    if result.get("teacher_adapter")=="http":
        usage=result.get("usage") or {}
        if p is not None or d is not None or usage.get("kind") not in ("provider_tokens","unavailable"):
            return False
        return all(v is None or (type(v) is int and v>=0) for v in (usage.get("input"),usage.get("output"),usage.get("total")))
    return type(p) is int and p>0 and type(d) is int and d>=0


def _plugin(key):
    module,separator,name=key.partition(":")
    if not separator or not name.isidentifier() or not all(p.isidentifier() for p in module.split(".")):
        raise ValueError("ANPM_TEACHER_ADAPTER must name native, http or a Python module:function")
    try:
        return getattr(import_module(module),name)
    except (ImportError,AttributeError) as exc:
        raise RuntimeError(f"Could not load the configured teacher adapter {key}") from exc


def _validator(schema):
    # Lesson schemas are small, local contracts. Prevent a schema from resolving any
    # network or filesystem resources. Local JSON pointers work within this schema.
    from jsonschema import Draft202012Validator
    from jsonschema.exceptions import SchemaError
    def local(obj):
        if isinstance(obj,dict):
            for k,v in obj.items():
                if k in ("$ref","$dynamicRef") and (not isinstance(v,str) or not v.startswith("#")):
                    raise ValueError("Teacher schemas permit only local references")
                if k=="$id" and (not isinstance(v,str) or not v.startswith("#")):
                    raise ValueError("External schema identifiers are unsupported")
                local(v)
        elif isinstance(obj,list):
            for element in obj:
                local(element)
    if not isinstance(schema,dict) or len(json.dumps(schema,allow_nan=False))>32768:
        raise ValueError("Invalid or oversized teacher response schema")
    local(schema)
    try:
        Draft202012Validator.check_schema(schema)
    except SchemaError:
        raise ValueError("Invalid teacher response schema") from None
    return Draft202012Validator(schema)


def validate_structured(value,schema):
    """Enforce the same local JSON Schema contract during teaching, import and replay."""
    try:
        json.dumps(value,allow_nan=False)
    except (TypeError,ValueError,RecursionError):
        raise ValueError("Teacher values must be finite JSON data") from None
    if not _validator(schema).is_valid(value):
        raise ValueError("Teacher JSON did not satisfy the supplied schema")
    return value


def _native_grammar(schema):
    # The pinned observer accepts an explicit grammar. For closed required-field objects
    # guide field order and JSON types. The schema validator covers all other constraints.
    grammar=Path(__file__).with_name("moc_teacher_json.gbnf").read_text()
    props=schema.get("properties",{})
    if (schema.get("type")=="object" and schema.get("additionalProperties") is False and
            set(props)==set(schema.get("required",()))):
        names=[]
        for key,field in props.items():
            typ=field.get("type") if isinstance(field,dict) else None
            rule=typ if typ in ("object","array","string","number","integer","boolean","null") else "value"
            names.append(json.dumps(json.dumps(key))+' ws ":" ws '+rule)
        body='"{" ws '+' "," ws '.join(names)+' "}"'
        return grammar.replace("root ::= value","root ::= "+body,1)
    return grammar


def _complete(messages, *, max_tokens, choices, grammar, response_schema):
    from moc_teacher_http import strict_json
    key=adapter_id()
    identity=teacher_configuration()
    expected=LESSON_TEACHER.get()
    if expected is not None and (expected[0]!=key or (
            key=="http" and expected[1]!=identity["model"])):
        raise ValueError("The connected teacher changed since the source definition.")
    if max_tokens is None:
        max_tokens=512
    if type(max_tokens) is not int or not 0<max_tokens<=131072:
        raise ValueError("Teacher token budget must be an integer from 1 to 131072")
    if (not isinstance(messages,(tuple,list)) or (not messages and key in ("native","http")) or
            any(not isinstance(m,dict) or set(m)!={"role","content"} or
                m["role"] not in ("system","user","assistant") or not isinstance(m["content"],str) for m in messages)):
        raise ValueError("Teacher transport accepts text messages with role and content")
    choices=tuple(choices or ())
    if choices and (any(not isinstance(c,str) or not c.strip() for c in choices) or len(set(choices))!=len(choices)):
        raise ValueError("Teacher choices must be distinct nonempty strings")
    if response_schema is not None and (choices or grammar):
        raise ValueError("A structured response must use a single response contract")
    validate = _validator(response_schema) if response_schema is not None else None
    if validate:
        instruction="Return only one JSON value matching this schema. Use actual values, without a Markdown fence. Schema: "
        messages=[{"role":"system","content":instruction+json.dumps(response_schema,ensure_ascii=False)},*messages]
    started=perf_counter()
    if key=="native":
        from path_native_client import ask, continue_visible_answer
        prompt=next((m["content"] for m in reversed(messages) if m["role"]=="user"),"")
        if not prompt:
            raise ValueError("Native lessons require a user message")
        if choices:
            grammar="root ::= "+" | ".join(json.dumps(v) for v in choices)
        constraints={}
        if grammar is not None:
            constraints["output_grammar"]=grammar
        if response_schema is not None:
            constraints["output_grammar"]=_native_grammar(response_schema)
        with continue_visible_answer(prompt,"\n"):
            result=ask(prompt,namespace="anpm-portable-teaching",mode="control",messages=messages,
                       save=False,pieces=False,max_tokens=max_tokens,**constraints)
        if result.get("response_model")!=identity["model"]:
            raise ValueError("The native response model differs from the instrumented Inkling alias")
        result={**result,"model":identity["model"]}
    elif key=="http":
        from moc_teacher_http import complete as http
        result=http(messages,max_tokens=max_tokens,choices=choices,grammar=grammar,response_schema=response_schema)
        if result.get("teacher_identity")!=identity:
            raise ValueError("The configured teacher changed while the request was being prepared")
    else:
        result=_plugin(key)(messages=list(messages), max_tokens=max_tokens, choices=choices,grammar=grammar)
    if not isinstance(result,dict) or any(not isinstance(result.get(k),str) or not result[k].strip()
                                        for k in ("id","finish_reason","model")):
        raise ValueError("Teacher receipt requires a request ID, model identity and stop reason")
    model=result["model"]
    if key!="native" and expected is not None and (key,model)!=expected:
        raise ValueError("The connected teacher changed since the source definition.")
    if identity["model"] is not None and identity["model"]!=model:
        raise ValueError("Teacher returned a different model from its configuration")
    identity={**identity,"model":model}
    answer=result.get("answer")
    if not isinstance(answer,str):
        raise ValueError("Teacher receipt requires visible text")
    stop=result["finish_reason"]
    finish="eos" if stop in ("eos","stop") else stop
    if choices and finish=="eos" and answer.strip() not in choices:
        raise ValueError("Teacher answer is outside the allowed choices")
    if validate:
        if not answer.strip() or finish!="eos":
            receipt = {k:result.get(k) for k in ("id","prompt_rows","decode_rows","usage","finish_reason")}
            receipt.update(teacher_identity=identity, elapsed_ms=(perf_counter()-started)*1000)
            raise IncompleteStructuredResponse(receipt)
        structured=strict_json(answer)
        if not validate.is_valid(structured):
            raise ValueError("Teacher JSON did not satisfy the supplied schema")
    else:
        structured=None
    if key=="http":
        usage=result["usage"]
    else:
        counts=(result.get("prompt_rows"),result.get("decode_rows"))
        if any(type(n) is not int for n in counts) or counts[0]<1 or counts[1]<0:
            raise ValueError("Invalid teacher position counts")
        usage={"kind":"native_positions" if key=="native" else "adapter_reported",
               "input":counts[0],"output":counts[1],"total":sum(counts)}
    return {**result,"mode":"control","route":"inkling" if key=="native" else "teacher",
            "teacher_provider":"Inkling 2 Mini" if key=="native" else model,"teacher_adapter":key,
            "teacher_identity":identity,"usage":usage,"structured":structured,
            "provider_finish_reason":stop,"finish_reason":finish,"elapsed_ms":(perf_counter()-started)*1000,
            "engine_timings":result.get("engine_timings") or {}}


def complete(messages, *, max_tokens, choices=(), grammar=None):
    """Compatibility entry point for the existing foreground and background teaching loops."""
    return _complete(messages,max_tokens=max_tokens,choices=choices,grammar=grammar,response_schema=None)


def request_teacher(messages, *, max_tokens=512, choices=(), response_schema=None):
    """Obtain a locally validated response and provider-scoped measurement for one lesson."""
    if not messages:
        raise ValueError("At least one text teacher message is required")
    return _complete(messages,max_tokens=max_tokens,choices=choices,grammar=None,response_schema=response_schema)
