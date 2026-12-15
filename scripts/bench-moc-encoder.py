"""Post-primary compact encoder comparator for the frozen calendar composition study."""
import argparse
import base64
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import statistics
import time

import numpy as np

from moc_core import (CalendarMoC, HEADS, LABELS, NgramRouter, _head_features,
                      normalize_text, training_rows)

ROOT = Path(__file__).resolve().parents[1]
SEED = 1729
WIDTH = 16
EPOCHS = 100
RATE = .02
FINGERPRINT = "ea92334268dc15905cdd5356fdc5490c91d7f79d5493202903be2b7bfebfccee"


def quantize(matrix):
    scale = np.float32(np.max(np.abs(matrix)) / 127) or np.float32(1)
    return np.rint(matrix / scale).clip(-127, 127).astype(np.int8), scale


class PooledEncoder:
    """One learned mean-pooled embedding table and output projection per factor."""
    min_scores = NgramRouter.min_scores
    min_margins = NgramRouter.min_margins

    def __init__(self, rows):
        rng = np.random.default_rng(SEED)
        self.tables = {}
        for head in HEADS:
            labels = LABELS[head]
            samples = sorted({(normalize_text(r["text" if head == "domain" else head+"_span"]), r[head])
                              for r in rows if r[head] is not None})
            features = [_head_features(text, head) for text, _ in samples]
            vocab = {w:i for i,w in enumerate(sorted(set().union(*features)))}
            hot = np.zeros((len(samples), len(vocab)), dtype=np.float32)
            targets = np.zeros((len(samples), len(labels)), dtype=np.float32)
            counts = Counter(c for _,c in samples)
            sample_weights = []
            for i, ((text, target), known) in enumerate(zip(samples, features)):
                for word in known:
                    hot[i, vocab[word]] = 1 / len(known)
                targets[i, labels.index(target)] = 1
                sample_weights.append(1 / (len(labels) * counts[target]))
            weights = np.asarray(sample_weights, dtype=np.float32)[:,None]
            embedding = rng.normal(0, .1, (len(vocab), WIDTH)).astype(np.float32)
            output = rng.normal(0, .1, (WIDTH, len(labels))).astype(np.float32)
            bias = np.zeros(len(labels), dtype=np.float32)
            params = (embedding, output, bias)
            first = [np.zeros_like(v) for v in params]
            second = [np.zeros_like(v) for v in params]
            for step in range(1, EPOCHS+1):
                hidden = np.tanh(hot @ embedding)
                logits = hidden @ output + bias
                exp = np.exp(logits - logits.max(axis=1, keepdims=True))
                error = (exp / exp.sum(axis=1, keepdims=True) - targets) * weights
                grads = (hot.T @ ((error @ output.T) * (1-hidden**2)), hidden.T @ error, error.sum(axis=0))
                for p,m,v,g in zip(params,first,second,grads):
                    m *= .9
                    m += .1*g
                    v *= .999
                    v += .001*g*g
                    p -= RATE * (m/(1-.9**step)) / (np.sqrt(v/(1-.999**step)) + 1e-8)
            qemb, emb_scale = quantize(embedding)
            qout, out_scale = quantize(output)
            self.tables[head] = (vocab, qemb, emb_scale, qout, out_scale, bias.copy())

    def predict(self, text):
        scores = {}
        pool_terms = 0
        macs = 0
        for h in HEADS:
            vocab, qemb, emb_scale, qout, out_scale, bias = self.tables[h]
            indices = [vocab[x] for x in sorted(_head_features(text,h)) if x in vocab]
            if indices:
                summed = qemb[indices].sum(axis=0, dtype=np.int32)
                hidden = np.tanh(summed.astype(np.float32) * (emb_scale / len(indices)))
            else:
                hidden = np.zeros(WIDTH, dtype=np.float32)
            logits = (hidden @ qout) * out_scale + bias
            exp = np.exp(logits - logits.max())
            scores[h] = {k:float(v) for k,v in zip(LABELS[h],exp/exp.sum())}
            pool_terms += len(indices)*WIDTH
            macs += WIDTH*len(LABELS[h])
        return scores, {"router":"pooled_encoder_int8_weights", "projection_macs":macs,
                        "embedding_elements_summed":pool_terms, "tanh_elements":WIDTH*len(HEADS),
                        "softmax_exp":sum(map(len,LABELS.values()))}

    def manifest(self):
        heads = {}
        def packed(a):
            return {"shape":list(a.shape),"int8_base64":base64.b64encode(a.tobytes()).decode("ascii")}
        for h in HEADS:
            v, e, es, o, oscale, b = self.tables[h]
            heads[h] = {"vocab": list(v), "labels": list(LABELS[h]), "embedding":packed(e),
                        "output":packed(o), "embedding_scale":float(es), "output_scale":float(oscale),
                        "bias": b.tolist()}
        return {"kind":"tiny_pooled_encoder","heads":heads,"min_scores":self.min_scores,"min_margins":self.min_margins}

    def parameter_bytes(self):
        return sum(e.nbytes + es.nbytes + o.nbytes + oscale.nbytes + b.nbytes
                   for _,e,es,o,oscale,b in self.tables.values())


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--output",type=Path,required=True)
    args=ap.parse_args()
    fixture = ROOT / "benchmarks/moc-calendar-v1.json"
    if hashlib.sha256(fixture.read_bytes()).hexdigest() != FINGERPRINT:
        raise ValueError("fixture differs from the frozen primary study")
    cases = json.loads(fixture.read_text())["cases"]
    from datetime import datetime
    with args.output.open("x") as f:
        start=time.perf_counter_ns()
        predictor = PooledEncoder(training_rows())
        engine=CalendarMoC(predictor=predictor)
        train_ms=(time.perf_counter_ns()-start)/1e6
        fingerprint=engine.fingerprint
        results=[]
        for c in cases:
            result=engine.run(c["prompt"],datetime.fromisoformat(c["instant"]))
            correct=bool(result["accepted"] and c["expected"] is not None and result["answer"]==c["expected"])
            results.append({"id":c["id"],"split":c["split"],"expected":c["expected"],"graph_correct":correct,
                            "wrong_accept":bool(result["accepted"] and not correct),"run":result})
        times=[]
        for trial in range(12):
            offset=trial%len(cases)
            for c in cases[offset:]+cases[:offset]:
                instant=datetime.fromisoformat(c["instant"])
                start=time.perf_counter_ns()
                engine.run(c["prompt"],instant)
                times.append((time.perf_counter_ns()-start)/1e6)
        summary={}
        for split in ("heldout","known","reject","all"):
            rows=[r for r in results if split=="all" or r["split"]==split]
            summary[split]={"n":len(rows),"accepted":sum(r["run"]["accepted"] for r in rows),
                            "correct_graph":sum(r["graph_correct"] for r in rows),"wrong_accept":sum(r["wrong_accept"] for r in rows)}
        data={"study":"Post-primary single compact encoder run; the two anchors and primary results were known when this comparator was chosen. No parameter selection against test cases.",
              "seed":SEED,"width":WIDTH,"epochs":EPOCHS,"adam_learning_rate":RATE,"adam_betas":[.9,.999], "batch_policy":"balanced full-batch per head; distinct span/label pairs. The three heads have separate embedding tables.",
              "quantization":"post-training, per weight matrix, symmetric signed int8. Embedding pool sums use int32. Lookup scales, hidden activations, bias and output scores use float32. NumPy implementation on CPU.",
              "numpy_version":np.__version__,"fixture_sha256":FINGERPRINT,"script_sha256":hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
              "encoder_parameter_bytes":predictor.parameter_bytes(),"model_manifest":engine.manifest(),"adapter_weights":predictor.manifest(),
              "fingerprint_pretask":fingerprint,"fingerprint_posttask":engine.fingerprint,"train_and_construct_ms":train_ms,"summary":summary,"per_case":results,
              "warm_240_wall_ms":times,"median_ms":statistics.median(times),"p95_ms":sorted(times)[math.ceil(.95*len(times))-1]}
        json.dump(data,f,ensure_ascii=False,indent=2);f.write("\n")
        print(json.dumps({k:data[k] for k in ("encoder_parameter_bytes","train_and_construct_ms","summary","median_ms","p95_ms")},indent=2))


if __name__ == "__main__":
    main()
