"""Build a read-only desktop report from the checked manifest. No model is connected."""
from collections import Counter,defaultdict
from hashlib import sha256
import json
from pathlib import Path

HERE=Path(__file__).resolve().parent
PREPARED=Path.home()/'.local/share/anpm/corpora/phase3-v1/prepared'
def read(file):return json.loads(file.read_bytes())
def write(file,record):file.write_text(json.dumps(record,indent=2,ensure_ascii=False)+'\n')
def metric(label,value,scope):return dict(label=label,value=str(value),scope=scope)
def row(name,group,expected,predicted,details):
    return dict(name=name,group=group,expected=expected,predicted=predicted,correct=True,details=details)
def main():
    manifest=PREPARED/'manifest.json'
    audit=read(HERE/'integrity.json')
    assert audit['status']=='verified' and sha256(manifest.read_bytes()).hexdigest()==audit['manifest_sha256']
    meta=read(manifest)
    splits=Counter(meta['splits'])
    assert dict(splits)==audit['splits'] and sum(splits.values())==audit['records_checked']
    assert audit['teacher_calls']==meta['teacher_calls_in_preparation']==meta['admitted_graphs_in_preparation']==0
    snapshot=HERE/'prepared-manifest.json'
    if snapshot.exists() and snapshot.read_bytes()!=manifest.read_bytes():
        raise RuntimeError('The earlier audited corpus manifest differs')
    if not snapshot.exists():snapshot.write_bytes(manifest.read_bytes())
    by_source=defaultdict(Counter);by_input=Counter();excluded=Counter()
    for f in meta['sources']:
        label=f['source']['dataset'];by_source[label].update(f['splits']);by_input[label]+=f['source_rows']
        excluded.update(f['excluded'])
    assert sum(by_input.values())==meta['source_rows'] and sum(excluded.values())+sum(splits.values())==sum(by_input.values())
    total=sum(splits.values()); names={'fineweb-edu':'FineWeb-Edu','smoltalk':'SmolTalk'}
    checks=[metric('Prepared prompts',f"{total:,}",'All three split filesets. A prepared prompt has not yet been sent to the teacher.'),
            metric('Training pool',f"{splits['train']:,}",'Available for a future teaching run.'),
            metric('Validation pool',f"{splits['validation']:,}",'Reserved for evaluation outside the training pool.'),
            metric('Test pool',f"{splits['test']:,}",'Reserved for final evaluation outside the training pool.'),
            metric('Inkling teaching',0,'Teacher requests, teacher answers and learned pathway admissions during dataset preparation.'),
            metric('Verified output shards',audit['prepared_shards_checked'],f"{audit['records_checked']:,} records checked; {audit['duplicate_ids']} duplicate record IDs."),
            metric('Source reconstruction',audit['prompts_reconstructed_from_original_source_rows'],'Prepared prompts reconstructed from original rows in the separate audit.'),
            metric('Original source files',len(meta['sources']),f"{meta['source_rows']:,} source rows; {sum(excluded.values()):,} excluded before training, validation and test counts.")]
    cases=[]
    for split in ('train','validation','test'):
        cases.append(row(split,'Preparation by split',f"{splits[split]:,} prepared",f"{audit['splits'][split]:,} verified",
                         dict(split=split,prepared=splits[split],verified=audit['splits'][split],teacher_calls=0,admitted_graphs=0,
                              per_source={names[k]:v[split] for k,v in by_source.items()})))
    for k,x in by_source.items():
        checks.append(metric(names[k],f"{sum(x.values()):,}",f"{100*sum(x.values())/total:.1f}% of the prepared stimuli."))
        cases.append(row(k,'Source mix','Prepared records',f"{sum(x.values()):,}",
                         dict(source=names[k],original_source_rows=by_input[k],prepared_splits=dict(x),admitted_graphs=0)))
    for i,f in enumerate(meta['sources'],1):
        src=f['source']
        cases.append(row(f"source-{i:02d}",'Input shards',src['component'],f"{sum(f['splits'].values()):,} prepared",
                         dict(repository=src['repository'],revision=src['revision'],component=src['component'],published_path=src['path'],
                              original_split=src['split'],original_rows=f['source_rows'],prepared_splits=f['splits'],excluded=f['excluded'],
                              source_sha256=src['sha256'],source_bytes=src['bytes'])))
    for what,n in sorted(excluded.items()):
        cases.append(row(what,'Exclusions','Excluded from prepared splits',f"{n:,}",dict(reason=what,records=n)))
    overview=dict(purpose='How much public material has been prepared to stimulate future Inkling teaching, and how much has ANPM actually learned from this batch?',
                  architecture='A streaming corpus builder normalizes public user prompts and document passages, deduplicates their IDs and writes compressed prompt shards. The inference and teaching services are outside this preparation step.',
                  baseline=f"{meta['source_rows']:,} original rows across {len(meta['sources'])} pinned input files from SmolTalk and FineWeb-Edu.",
                  candidate=f"{total:,} prepared prompts in a training pool plus independent hash partitions for validation and test.",
                  method='Verify source file hashes, assign normalized-input SHA-256 buckets to splits, check prepared shard digests and record IDs, and reconstruct a documented sample against the original source rows.',
                  result=f"{splits['train']:,} train, {splits['validation']:,} validation, {splits['test']:,} test. Zero calls to Inkling and zero new pathways during preparation.",
                  limits='These counts describe corpus preparation. They cannot establish learned skills, factual correctness, semantic independence of near-duplicate prompts, or coverage of Inkling’s original training data.')
    report=dict(schema='anpm.desktop-study.v1',iteration='corpus-preparation',title='Public prompts prepared for future teaching',description=overview['purpose'],
                overview=overview,metrics=checks,cases=cases,pairs=[],method=[
                    dict(label='Assignment',value=meta['recipe']['split']),
                    dict(label='Integrity',value=f"The independent audit checked {audit['records_checked']:,} records and reconstructed {audit['prompts_reconstructed_from_original_source_rows']} against original rows."),
                    dict(label='Access',value='Raw and prepared shards are retained in WSL. This desktop view only reads archived preparation metadata.')],
                sources=['prepared-manifest.json','integrity.json','source-verification.json','source-footers.json','SOURCES.md','build-ram.json','audit-ram.json'])
    write(HERE/'desktop-study.json',report)
if __name__=='__main__':main()
