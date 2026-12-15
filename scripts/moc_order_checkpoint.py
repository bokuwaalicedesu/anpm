"""Install a trained order checkpoint and measure the distinct objects it retains."""
import json
import sys
from moc_curriculum import write_durable


def install(path, model):
    try:
        existing = json.loads(path.read_bytes())
    except (FileNotFoundError, ValueError):
        existing = None
    if existing == model:
        return False
    write_durable(path, model)
    return True


def owned_bytes(model):
    if model is None:
        return 0
    sizes = {}
    def visit(value):
        key=id(value)
        if key not in sizes:
            sizes[key]=sys.getsizeof(value)
            if isinstance(value,dict):
                for k,v in value.items():
                    visit(k)
                    visit(v)
            elif isinstance(value,(list,tuple)):
                for child in value:
                    visit(child)
    visit(model)
    return sum(sizes.values())
