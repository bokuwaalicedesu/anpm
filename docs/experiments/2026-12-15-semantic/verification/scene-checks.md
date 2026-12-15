# Scene admission boundary

The renderer now asks a C++ gate in libanpm_grounded to prepare a module from ASG1 bytes, verify the independent reconstruction, and recheck the artifacts before publishing into the caller's live store. Reusing the live handle preserves its memory budget, admission hooks and checkpoint policy. The native gate checks the teacher route, finish reason, request ID, positive prompt count, actual module digest, geometry, render success, backend, Three.js revision, scene description and both PNG digests. The renderer invokes the existing sandbox separately. The gate rejects a different reconstruction module or a changed original, including modifications made after the first check. If the new ABI is unavailable the caller withholds the lesson. The Python scene bridge also now supplies the C++ gate's expected submitted_prompt field. Previously run_prompt silently bypassed its prompt check.

The remaining Python components include the renderer harness, JavaScript-to-ASG1 frontend, authoring and revision workflow, and specialized material-link supervision. Native code now derives the scene binding and verifies the proposed link against the current graph, mesh and material before publishing. The renderer is still an external dependency. This path is not fully migrated.

## Verification

[Final Release run](scene-final.log) passed all 12 tests in an isolated network namespace. The [intermediate run](scenes-final.log) passed 11 of 12. [Previous library](scenes-legacy-controls.log) results preserve the original admission failure. The prompt-mismatch test now passes unchanged. The final failing check expected a fixed 1,024 tokens on the general-text fallback even when Auto was selected. The test now checks the unset explicit budget, the live context size, actual template estimate and eight reserved positions. The mock permits 4,096 − 210 − 8 = 3,878 output positions. The fallback budget policy itself was unchanged.

The two added [native boundary tests](scenes-admission.log) use an archived Inkling scene, a temporary store and an injected render result. The positive test blocks the old Python publisher and binding learner, verifies that the same live store sees the admitted program and looks up a changed color. Negative cases alter the reconstructed module, teacher source, backend, resolution and renderer revision. The pre-existing tests cover changed pixels and incomplete generations. These tests verify the gate and its wiring. No new image was rendered, no GPU or connected teacher was used, and the tests did not publish any record to personal memory.

After rebuilding the shared Release library, run the same tests in WSL from the checkout.

~~~bash
export ANPM_ROUTER_TEACHING=off ANPM_AUTO_SLEEP=off
export ANPM_CHECKPOINT_DIR="$(mktemp -d)"
bash scripts/dev.sh run env PYTHONPATH="$PWD/scripts:$PWD/research/scene-renderer:$PWD/research/scene-renderer/tests" \
  unshare -Urn python -m unittest -v test_scene_pathways test_scene_inference
~~~
