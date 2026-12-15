"""Typed receipt amounts, signed item references and source offsets.

A container's contents identify a price only with a second, matching
measure. No teaching or disk access occurs while normalizing a request.
"""
from fractions import Fraction
import re


def denominations(row):
    """Recover a written currency unit only from an exact, labelled value."""
    from moc_purchase_roles import number_value, stem
    units = {}
    for name in ('total', 'known_unit_price'):
        port = row['ports'][name]
        if 'unit_scale' not in port:
            continue
        expression = port['text']
        if expression.lstrip().startswith('$'):
            continue
        scale = port['unit_scale']
        observed = re.fullmatch(r'(.+?)\s+([A-Za-z]{1,20})', expression)
        if scale not in (1,100) or not observed:
            raise ValueError('Missing denomination or invalid currency scale.')
        amount = number_value(observed[1], False) or number_value(observed[1], True)
        if amount is None or Fraction(amount)/scale != Fraction(port['value']):
            raise ValueError('Currency literal disagrees with the signed dollars value.')
        unit = stem(observed[2].lower())
        if unit in units and units[unit]!=scale:
            raise ValueError('One currency name has conflicting scales.')
        units[unit] = scale
    return units


def intervene_amount(port, dollars):
    """Preserve the original written unit in changed-world qualification."""
    amount = port['text']
    if amount.startswith('$'):
        return '$'+str(dollars)
    if 'unit_scale' in port:
        return str(dollars*port['unit_scale'])+' '+amount.split()[-1]
    return str(dollars)


def normalize_money(ts, text, units):
    """A virtual symbol keeps the interval of a written amount intact."""
    from moc_purchase_roles import stem,number_value
    if not units:
        return ts
    result = []
    at = 0
    while at < len(ts):
        last = None
        if not result or result[-1][0]!='$':
            for stop in range(min(at+3,len(ts)-1),at,-1):
                scale = units.get(stem(ts[stop][0]))
                if not scale:
                    continue
                if ts[stop-1][2]==ts[stop][1]:
                    continue
                raw = text[ts[at][1]:ts[stop-1][2]]
                amount = number_value(raw,False) or number_value(raw,True)
                if amount is None:
                    continue
                cents = 100*Fraction(amount)/scale
                if cents.denominator!=1 or cents<=0:
                    continue
                value = int(cents)
                dollars = f"{value//100}.{value%100:02d}"
                start = ts[at][1]
                result.extend([('$',start,start),(dollars,start,ts[stop][2])])
                last = stop+1
                break
        if last is None:
            result.append(ts[at])
            at += 1
        else:
            at = last
    return result


def measures(ts, prompt):
    """Nonoverlapping currency and cardinal spans, including repeated counts."""
    from moc_purchase_roles import _fragment,number_value
    out = []
    i = 0
    while i<len(ts):
        if ts[i][0]=='$':
            if i+1<len(ts):
                val=number_value(ts[i+1][0],False)
                if val is not None and Fraction(val)>0:
                    out.append(('money',dict(_fragment(ts[i:i+2],prompt),value=val)))
            i+=2
            continue
        for n in range(min(3,len(ts)-i),0,-1):
            span=_fragment(ts[i:i+n],prompt)
            v=number_value(span['text'],True)
            if v is not None and v>0:
                out.append(('quantity',dict(span,value=v)))
                i+=n
                break
        else:
            i+=1
    return out


def lexical_atoms(text, inflections=None):
    from moc_purchase_roles import tokens,stem
    mapping=inflections or {}
    return tuple(stem(mapping.get(atom,atom)) for atom,_,_ in tokens(text))


def signed_reference(row,kind,left,right):
    """Return a licensed inflection or independently grounded compound unit."""
    from moc_purchase_roles import _span,tokens
    for item in row.get('referents',()):
        origin=item.get('source')
        target=item.get('target')
        if isinstance(origin,dict):
            origin=origin['text']
        if isinstance(target,dict):
            target=target['text']
        if (item.get('kind')!=kind or not isinstance(origin,str) or not isinstance(target,str)
            or origin.casefold()!=left.casefold() or target.casefold()!=right.casefold()
            or len(set(item.get('evidence',())))<2):
            continue
        if item.get('relation')=='inflection':
            # An exceptional inflection is licensed for the observed noun only.
            if not (re.fullmatch('[A-Za-z]+',left) and re.fullmatch('[A-Za-z]+',right)):
                raise ValueError('Inflection must identify two complete nouns.')
            return {'inflection':(left.lower(),right.lower())}
        if kind=='known' and item.get('relation')=='container_content':
            unit=item['container']
            _span(row['prompt'],unit)
            outer=lexical_atoms(unit['text'])
            inside=lexical_atoms(target)
            inventory=lexical_atoms(origin)
            if not outer or not inside or len(inventory)<=len(outer)+len(inside):
                raise ValueError('No separate packaging relationship was established.')
            link=inventory[len(outer):len(inventory)-len(inside)]
            if inventory!=outer+link+inside or len(link)>2:
                raise ValueError('Price basis and content do not identify the counted group.')
            occurrence=[(a,b) for _,a,b in tokens(row['prompt'])]
            if unit['start'] not in {a for a,_ in occurrence} or unit['end'] not in {b for _,b in occurrence}:
                raise ValueError('Incomplete packaging span.')
            return {'link':list(link),'container':unit}
    return None


def matches(left,right,container,model):
    from moc_purchase_roles import same_name
    mapping=model.get('item_inflections',{})
    if container is None:
        if same_name(left,right,model['relations']):
            return True
        if not mapping:
            return False
        # Preserve any separately learned head permutation or reduction
        # when the head has a witnessed exceptional plural spelling.
        from moc_purchase_roles import tokens
        left=" ".join(mapping.get(t,t) for t,_,_ in tokens(left))
        right=" ".join(mapping.get(t,t) for t,_,_ in tokens(right))
        return same_name(left,right,model["relations"])
    inventory=lexical_atoms(left,mapping)
    packaging=lexical_atoms(container,mapping)
    contents=lexical_atoms(right,mapping)
    return any(inventory==packaging+tuple(link)+contents
               for link in model.get('container_links',[]))
