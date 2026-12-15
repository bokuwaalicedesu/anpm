"""Refute an objection about order only when swapped records and altered inputs settle it."""
from math import comb
import re
from moc_count_scope import GUARDS,_literal,enforce_asserted_scope


def review(store,item,report):
    from moc_count_scope_teacher import _messages,_json_schema
    from moc_choice_role_teaching import _read_or_ask
    from moc_count_scope_recheck import formula_matches
    cache=[];out=[]
    num={"type":"integer"};text={"type":"string"}
    def ask(system,prompt,schema):
        r=_read_or_ask(item,_messages(system,prompt),_json_schema(schema),cache)
        return r['structured']
    for original in report['examples']:
        row=dict(original);out.append(row)
        audit=row.get('referent_audit',{})
        identity=audit.get('identity',{})
        a=row['annotation'];c,s=a['choices'],a['slots']
        source=row['prompt']
        if (row['qualified'] or source!=item['prompt'] or enforce_asserted_scope(dict(row,qualified=True)).get('unasserted_scope')
                or not 2<=c<=32 or not 2<=s<=16 or not all(a[k] for k in GUARDS)
                or not audit.get('assignment',{}).get('complete_without_another_choice')
                or audit.get('kind_check',{}).get('count_kind')!='RECORDED_VALUES'
                or not identity.get('count_depends_on_missing_identity')
                or row.get('neutral_check',{}).get('final_answer')!=str(c**s)):
            continue
        cited={int(v) for v in re.findall(r'(?<!\w)\d+(?!\w)',identity['two_possible_counts'])}
        if not {c**s,comb(c+s-1,s)}<=cited:continue
        anchor=row.get('spans',{}).get('choices')
        if not anchor or row.get('fixed',{}).get('choices',True):continue
        check=ask("Classify the objection and find its exact source support. Does the objection compare only an ordered record with a record that forgets order? Copy the shortest exact original word sequence expressly telling the reader whether order is recorded. Leave the quote empty if it is merely typical, uncertain or implicit.",
              source+'\nObjection: '+identity['missing_distinction'],
              dict(only_order={"type":"boolean"},quote=text))
        located=_literal(source,check['quote'])
        evidence=dict(quote=check['quote'],only_order=check['only_order'],source_checks=[])
        row['order_intervention']=evidence
        if not check['only_order'] or not located:continue
        question="Two complete recordings differ only by exchanging two DIFFERENT possible entries. Read the user's words. Are these different counted outputs? Return DIFFERENT, SAME or UNDETERMINED. Do not assume default counting conventions."
        schema=dict(relation={"type":"string","enum":["DIFFERENT","SAME","UNDETERMINED"]})
        same_problem=(source[:located[0]]+' disregarding the order in which values appeared '+source[located[1]:]+
            ' For this revised count, exchanging entries leaves one visible record.')
        values=[ask(question,q,schema)['relation'] for q in (source,same_problem)]
        evidence['swap']=values
        if values!=['DIFFERENT','SAME']:
            # Two recordings of a trial can be physically different even when
            # a recorder serializes them identically. Ask for the actual count
            # with each observation policy to disambiguate the referee's answer.
            altered_goal=("Perform the experiment in the problem below, with the same choices and replacement rules. "
                          "Change only what is recorded: the recording device sorts every completed collection of values "
                          "before saving it. Two sorted lists containing exactly the same entries count once. "
                          "Compute the number of different saved records under this new policy.\nExperiment: "+source)
            counts=[ask("Solve the requested counting problem. Give the final number, or -1 if information is missing.",
                     task,dict(count=num))['count'] for task in (source,altered_goal)]
            evidence['numerical_contrast']=counts
            if counts!=[c**s,comb(c+s-1,s)]:
                # In this final check the teacher selects a representation. The
                # two representations' cardinalities are computed externally.
                cards={"A":"saves first the earlier event and then the later event; XY and YX are separate entries",
                       "B":"saves just the inventory of values; XY and YX leave the same entry"}
                fields=dict(recorder={"type":"string","enum":["A","B","NEITHER_OR_UNKNOWN"]})
                first=ask("Which recorder implements EXACTLY the quoted recording instruction? Use NEITHER_OR_UNKNOWN if the quote leaves it open. Judge only the instruction.",
                          f"A {cards['A']}. B {cards['B']}. Recording instruction: "+check['quote'],fields)
                inverse=ask("Read the recording instruction and then choose the recorder that implements it exactly. Give NEITHER_OR_UNKNOWN if the instruction does not decide.",
                         f"A {cards['A']}. B {cards['B']}. Recording instruction: discard the chronological order and record only how many of each value appeared.",fields)
                evidence['recorder_contrast']=[first['recorder'],inverse['recorder']]
                if evidence['recorder_contrast']!=['A','B']:continue
        k=next(i for i in (4,3,5,2) if i not in (c,s))
        altered=source[:anchor['start']]+str(k)+source[anchor['end']:]
        for task,count in ((source,c),(altered,k)):
            result=ask('Solve the full counting problem. Give a mathematical expression using only integers and operations for the final requested total. Return UNKNOWN if it cannot be determined.',task,dict(expression=text))
            expr=result['expression']
            evidence['source_checks'].append(dict(expression=expr,matched=formula_matches(expr,count,s)))
        if all(r['matched'] for r in evidence['source_checks']):
            row['qualified']=True
    return {**report,'examples':out,'order_referee_ids':[r['id'] for r in cache]}
