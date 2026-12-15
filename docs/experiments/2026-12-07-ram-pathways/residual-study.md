# One internal calculation behind a percentage teaching request

During the ordinary Inkling teaching request `bfe48d2ae0364d4c939e11f35a8a588c`, the checkpoint answered “20 litres” and gave the equation `200 * 0.10 = 20 litres`. We measured the residual addition in physical layer 1 while Inkling consumed the final “20” in that equation. The measurement comes from an instrumented re-execution of the tokens in the native observer journal.

## Capture and result

The journal supplied 161 original prompt IDs and 193 subsequently generated IDs before the selected token. The probe fed those 354 IDs to the pristine pinned llama.cpp engine, then consumed token ID 68020 at zero-based position 354. Greedy predictions agreed with the journal at both boundaries, including the following token 152255. The ordinary and reference runs used the same GGUF SHA-256 (`b24188e516ddd88913cb3c7c2079cc5a52c1c860037499b15b2741de13e8e699`).

The three actual CUDA0 tensors were `ffn_inp-1`, `ffn_out-1` and `l_out-1`. Each provided 2,304 FP32 channels. The probe copied each operand when its producer finished and verified that the output ADD consumed those very tensor nodes. An independent verifier then added the two captured inputs, rounded to FP32 and compared all 2,304 output bit patterns. All matched. Maximum absolute error was zero. Coordinate 0 illustrates the rounding.

| Channel | Feed-forward input | Feed-forward contribution | Observed sum |
| --- | ---: | ---: | ---: |
| 0 | −0.17630073428153992 | −0.09600759297609329 | −0.2723083198070526 |

The three vectors occupy 27,648 bytes. The binary header adds 12 bytes, giving a 27,660-byte diagnostic payload. This evidence is on disk and contributes zero bytes to the learned graph's reported resident footprint. Observing this addition establishes which operands produce one residual for one exact prefix. Cross-prompt reuse of this operation, compatibility of downstream model state and saved inference work would require a separate intervention. The active percentage pathway derives its graph edges from the teacher's visible equation. Probe latency includes synchronization and tensor copies and is excluded from the serving benchmark.

## Reproduction

From the WSL checkout, with the GPU available for a separate model instance, use fresh output filenames.

```sh
study=docs/experiments/2026-12-07-ram-pathways
bash scripts/run-moc-probe.sh "$study/residual-input.json" /tmp/anpm-new-reference.json --residual decode 1
python3 scripts/verify-residual-add.py "$study/residual-capture.json"
```

The archived capture, payload and verification summary are siblings of this file. Payload SHA-256 is `b9e3d1a5f6eb4713c72966f30dcf12f2e646a3275b8fe07436edc0dc2c7b4c4e`. The raw request ID can be matched to the ordinary teacher ID under the first primer's admission in `runtime.json`. Its outer hybrid request has a separate ID.
