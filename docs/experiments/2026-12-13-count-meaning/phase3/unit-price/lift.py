"""Lift a teacher's literal linear equation to source ports and resolve repeated-value identities using interventions."""
import ast
import itertools
import re
from fractions import Fraction
from functools import partial
from moc_teacher_graph import FUNCTION,OPS

NUMBER=re.compile(r'(?<![\w.])\d+(?:\.\d+)?(?![\w]|\.\d)')
SYMBOL=re.compile(r'\d+(?:\.\d+)?|[A-Za-z]|[-+*/()=]')


def quantities(prompt):
    return [dict(start=m.start(),end=m.end(),literal=m[0],value=str(Fraction(m[0]))) for m in NUMBER.finditer(prompt)]


def equations(answer,symbol):
    for body in re.findall(r'\\\((.+?)\\\)|\$\$(.+?)\$\$',answer,flags=re.S):
        src=(body[0] or body[1]).strip().replace('\\times','*').replace('\\cdot','*').replace('×','*').replace('−','-')
        if src.count('=')!=1 or len(src)>256:continue
        atoms=SYMBOL.findall(src)
        if ''.join(atoms)!=re.sub(r'\s+','',src) or any(t.isalpha() and t!=symbol for t in atoms):continue
        explicit=[]
        for i,tok in enumerate(atoms):
            if i and (atoms[i-1][-1].isdigit() or atoms[i-1] in (symbol,')')) and (tok in (symbol,'(') or tok[0].isdigit()):
                explicit.append('*')
            explicit.append(tok)
        yield ''.join(explicit)


ZERO=('constant','0')
ONE=('constant','1')


def op(fn,a,b):
    if fn=='add':
        if a==ZERO:return b
        if b==ZERO:return a
    if fn=='subtract' and b==ZERO:return a
    if fn=='multiply':
        if ZERO in (a,b):return ZERO
        if a==ONE:return b
        if b==ONE:return a
    if fn=='divide':
        if b==ZERO:raise ValueError('identically zero divisor')
        if a==ZERO:return ZERO
        if b==ONE:return a
    return fn,a,b


def affine(tree):
    if tree[0]=='unknown':return ONE,ZERO
    if len(tree)<=2:return ZERO,tree
    f,a,b=tree;m,c=affine(a);n,d=affine(b)
    if f in ('add','subtract'):return op(f,m,n),op(f,c,d)
    if f=='multiply' and (m==ZERO or n==ZERO):return op('add',op(f,m,d),op(f,n,c)),op(f,c,d)
    if f=='divide' and n==ZERO:return op(f,m,d),op(f,c,d)
    raise ValueError('Nonlinear unknown')


def alternatives(answer,prompt,unknown):
    q=quantities(prompt)
    if not 1<=len(q)<=6:return []
    for eq in equations(answer,unknown):
        vals=[Fraction(t) for t in SYMBOL.findall(eq) if t[0].isdigit()]
        if sorted(vals)!=sorted(Fraction(p["value"]) for p in q):continue
        try:lhs,rhs=(ast.parse(t,mode='eval').body for t in eq.split('='))
        except SyntaxError:continue
        def bind(n,it):
            if isinstance(n,ast.Name) and n.id==unknown:return ('unknown',)
            if isinstance(n,ast.Constant) and type(n.value) in (int,float):return ('v'+str(next(it)),)
            if isinstance(n,ast.BinOp) and type(n.op) in OPS:return OPS[type(n.op)],bind(n.left,it),bind(n.right,it)
            raise ValueError('Invalid literal equation')
        candidates=[]
        for perm in itertools.permutations(range(len(q))):
            if not all(num==Fraction(q[idx]['value']) for num,idx in zip(vals,perm)):continue
            it=iter(perm)
            try:
                lcoef,loff=affine(bind(lhs,it));rcoef,roff=affine(bind(rhs,it))
                cand=op('divide',op('subtract',roff,loff),op('subtract',lcoef,rcoef))
                if cand not in candidates:candidates.append(cand)
            except ValueError:pass
        if candidates:return candidates
    return []


def evaluate(tree,values):
    if len(tree)==1:return Fraction(values[int(tree[0][1:])])
    if tree[0]=='constant':return Fraction(tree[1])
    return FUNCTION[tree[0]](evaluate(tree[1],values),evaluate(tree[2],values))


def rebind(source,values):
    slots=quantities(source)
    if len(slots)!=len(values):raise ValueError('Mismatched source ports')
    q=source
    for s,n in zip(reversed(slots),reversed(values)):
        q=q[:s["start"]]+str(n)+q[s["end"]:]
    return q


def encode(program):
    """One byte per postfix token; the upper four bits identify op vs source-port vs integer constant."""
    if len(program)==1:return bytes([int(program[0][1:])])
    if program[0]=='constant':return bytes([16+int(program[1])])
    return encode(program[1])+encode(program[2])+bytes([32+list(FUNCTION).index(program[0])])


def run(code,values):
    stk=[]
    for n in code:
        if 0<=n<len(values):stk.append(Fraction(values[n]))
        elif n in (16,17):stk.append(Fraction(n-16))
        elif 32<=n<36 and len(stk)>=2:
            b=stk.pop();a=stk.pop();stk.append(tuple(FUNCTION.values())[n-32](a,b))
        else:raise ValueError('Invalid or unbound packed operand')
    if len(stk)!=1:raise ValueError('Invalid packed result')
    return stk[0]
