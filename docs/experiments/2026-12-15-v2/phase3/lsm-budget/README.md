# Longer inputs and bounded LSM work

Ordinal 198 (email rewrite), 199 (article summary) and 200 (passage explanation) failed before routing in the first eight-request run. Their text was within 4,096 bytes. The existing encoder stopped after 128 tokens. The three prompts contain 234, 400 and 246 **LSM tokens**. These counts use the native linguistic tokenizer. Inkling uses a different tokenizer and a separate budget.

## Controlled experiment

I built three separate shared libraries on this machine using GCC 13, C++20 and -O2. The serving branch and the training stores were held fixed. All three read the same base model. [The measurement program](measure.cpp) warms each input once and records 41 further calls to the public model predictor, excluding I/O for prompt loading and report formatting. The predictor checks the model file generation on each call. Runs were sequential, with other work on the workstation. The figures are descriptive and are not full request latencies.

| Input | [Original 128](128.json) | [512, original scan](512.json) | [512, indexed](fast.json) |
| --- | ---: | ---: | ---: |
| 128 distinct tokens | 931 µs | 983 µs | 483 µs |
| 512 distinct tokens | refused | 8,755 µs | 1,976 µs |
| 198 | refused | 2,630 µs | 1,407 µs |
| 199 | refused | 4,604 µs to refusal | 1,904 µs to refusal |
| 200 | refused | 3,052 µs | 1,534 µs |

The previous code searched every other word to learn whether a related occurrence appeared earlier or later. The new code indexes the first occurrence of every normalized stem in one pass. It marks this occurrence as having a later repeat and any subsequent occurrence as having a previous repeat. This preserves the original preference for the first matching index. We changed no learned coefficient, operation name or language rule. The two 512-token builds produced equal prediction digests on all 16 inputs. The test reports the whole-process peak RSS. It cannot separate allocator effects from incremental memory for the temporary index.

The [full isolated replay](isolated-routes.json) used the same untrained snapshot as the first eight-request experiment. Raising the cap let the rewrite and passage explanation reach the model, which had no supported interpretation for them. The 400-token article still required more than 32 retained spans. In each case ANPM deferred. The change improved reach and speed in this test, with no coverage gain.

## Guard checks and release

The [patch](isolated.patch) records the exact isolated change, including tests, now also applied in the source tree. It holds the byte cap at 4,096 and the retained-span cap at 32. A 4,097-byte input and 513-token probe both stopped before a forward pass. The span overflow probe produced no usable spans or links. Exactly 512 tokens passed tokenization. The [native bound test](limit-test.log) also exercised byte offsets, corrupt model rejection, concurrent replacement and the first-occurrence rule.

The artifact-generation commands below assume the three prebuilt libraries are in independent subdirectories of a scratch build directory. On a tree containing the release change, reverse the patch only in a disposable source copy to obtain the original. For the middle build change only the numeric limit in that original copy.

```bash
for variant in 128 512 fast
do
  bound=512
  if test "$variant" = 128
  then
    bound=128
  fi
  LD_LIBRARY_PATH="$LAB/$variant" unshare -Urn "$LAB/measure" \
    "$HOME/.cache/anpm/semantic-v1/base.lsm" "$P/training.json" "$bound" > "$LAB/$variant.json"
done
diff <(grep prediction_digest "$LAB/512.json") <(grep prediction_digest "$LAB/fast.json")
```

The independently run paired experiment kept the original 128-token limit while diagnosing the result-type failure. See the [main study](../README.md) for the separation between that comparison and the release rerun.
