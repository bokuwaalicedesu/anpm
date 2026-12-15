"""Score the formal graph conditions independently of any numerical answer."""
import argparse,json,os,re,resource,time
from itertools import islice
from pathlib import Path
import numpy as np
import onnxruntime as ort
from tokenizers import Tokenizer

HERE=Path(__file__).resolve().parent
MODEL=Path.home()/'.cache/anpm/research/count-entailment/model'
HYPOTHESES={
    'ordered': ('The individual positions are distinguishable.','Swapping two different entries can change the outcome.','Swapping two different entries always gives the same outcome.'),
    'filled': ('Each position gets exactly one entry.','Every place in a finished result is filled.','A completed result may have unused positions.'),
    'independent_reuse': ('The same choice can be used repeatedly.','All the options remain available at every position independently of earlier choices.','Choosing an option prevents it from being chosen again.'),
    'total_count': ('The user wants to know how many different complete results are possible.','The answer is a count of all possible arrangements.','The question asks for the probability of a particular result.'),
    'unrestricted': ('All combinations of the choices at the positions are valid.','There are no extra conditions on which complete results count.','An extra restriction rules out some combinations.'),
}
class Assessor:
    def __init__(self):
        self.tok=Tokenizer.from_file(str(MODEL/'tokenizer.json'))
        self.tok.enable_padding(pad_id=0,pad_token='[PAD]')
        self.tok.enable_truncation(max_length=256)
        cfg=ort.SessionOptions();cfg.intra_op_num_threads=4;cfg.inter_op_num_threads=1;cfg.enable_cpu_mem_arena=False
        self.session=ort.InferenceSession(str(MODEL/'model_quantized.onnx'),sess_options=cfg,providers=['CPUExecutionProvider'])
        self.keys=[x.name for x in self.session.get_inputs()]
    def scores(self,pairs):
        result=[]
        for i in range(0,len(pairs),8):
            batch=self.tok.encode_batch(pairs[i:i+8])
            ins={}
            for name,attr in (('input_ids','ids'),('attention_mask','attention_mask'),('token_type_ids','type_ids')):
                if name in self.keys:ins[name]=np.array([getattr(q,attr) for q in batch],dtype=np.int64)
            logits=self.session.run(None,ins)[0]
            exp=np.exp(logits-logits.max(axis=1,keepdims=True)); result.extend((exp/exp.sum(axis=1,keepdims=True)).tolist())
        return result
    def assess(self,text):
        pairs=[(text,h) for hypotheses in HYPOTHESES.values() for h in hypotheses]
        score=iter(self.scores(pairs))
        return {k:list(islice(score,len(v))) for k,v in HYPOTHESES.items()}
if __name__=='__main__':
    cli=argparse.ArgumentParser();cli.add_argument('source',type=Path);cli.add_argument('output',type=Path)
    args=cli.parse_args(); data=json.loads(args.source.read_bytes())
    engine=Assessor();begin=time.perf_counter();report=[]
    for row in data:
        tick=time.perf_counter();s=engine.assess(row['prompt'])
        report.append(dict(id=row['id'],qualified=row['qualified'],scores=s,elapsed=time.perf_counter()-tick))
        print(row['id'],row['qualified'],{k:[round(v[1],2) for v in triple] for k,triple in s.items()},flush=True)
        args.output.write_text(json.dumps(dict(rows=report,cpu_rss_kb=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,elapsed=time.perf_counter()-begin)))
