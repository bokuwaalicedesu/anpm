"""Publish the cost study for the desktop from the deduplicated ID ledger."""
from pathlib import Path
import json

folder=Path(__file__).resolve().parent
stats=json.loads((folder/'audit.json').read_text())
total=stats['study_known']
measurements=[dict(label='Inkling research calls',value=f"{total['calls']:,}",
                   scope=f"{total['prefill']:,} prefill + {total['decode']:,} decode = {total['positions']:,} recorded positions."),
    dict(label='Timing controls outside training',value=str(stats['inference_controls']['calls']),
         scope='Independent bypass measurements use the same prompt and are excluded from the research call total.'),
    dict(label='Native calls without a matching study receipt',value=str(stats['unattributed_service_requests']),
         scope='Concurrent service traffic cannot be assigned to this study using wall time alone.'),
    dict(label='Completed at the native token cap',value=str(stats['known_completed'].get('limit',0)),
         scope='Attributable capped requests count even when a later attempt succeeded.')]
for label,row in stats['per_family'].items():
    measurements.append(dict(label=label,value=f"{row['calls']:,} requests",
                             scope=f"{row['prefill']:,} prefill and {row['decode']:,} decode positions."))
overview=dict(
    purpose='Measure the teacher work used to investigate and repair counting-language failures, including attempts later rejected.',
    architecture='Receipts from teaching workers and the personal store are matched to native route, token and finish events by request identifier.',
    baseline='The service window begins at the capture of the original 81-record store.',
    candidate='Deduplicated research calls attributed to this experiment by the end of the recorded clock window.',
    method='Count every native identifier once, assigning overlapping evidence to one documented family. Meter matched bypasses separately.',
    result=f"{total['calls']:,} attributable research calls used {total['positions']:,} prompt and decode positions. This figure includes unsuccessful trials.",
    limits='No receipt establishes that unrelated service traffic belonged to a particular lesson. These are positions and calls, not measured FLOPs or GPU seconds.')
doc=dict(schema='anpm.desktop-study.v1',iteration='count-meaning',title='How much Inkling work went into this counting study?',
         description='Deduplicated teacher training and qualification calls, including rejected attempts.',overview=overview,
         metrics=measurements,cases=[],method=[dict(label='Reconciliation',value=overview['method'])],sources=['README.md','audit.json','known-calls.jsonl.gz','unattributed-events.jsonl.gz','audit.py','publish.py'])
(folder/'desktop-study.json').write_text(json.dumps(doc,indent=2,ensure_ascii=False)+'\n')
