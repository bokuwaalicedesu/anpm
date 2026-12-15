#pragma once
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/* ============================================================================
 * ANPM Layer 4A-1 Retail, Money Composition, Learned Order, Offer Scope,
 * Retail Context/Live, Fixed Price, Linear Factor & Goods Apps (libanpm_retail.so)
 *
 * Conventions:
 *  - Return  1 on ok / matched / completed decision (writes heap JSON string to
 *            out-parameter when non-NULL).
 *  - Return  0 on no-match / different domain / ineligible item (sets out
 *            pointer to NULL unless documented otherwise, e.g. reason_out).
 *  - Return -1 on error (sets thread-local anpm_retail_last_error()).
 *  - Every non-NULL heap string returned via `char **` out-parameters must be
 *    freed with `anpm_retail_free()`.
 * ============================================================================ */

const char *anpm_retail_last_error(void);
void anpm_retail_free(void *ptr);

/* ----------------------------------------------------------------------------
 * 1. Money Composition & Learned Order (src/money_order.cpp)
 *    Parity with: moc_money_composition.py, moc_money_learning.py,
 *                 moc_order_checkpoint.py, moc_learned_order.py
 * ---------------------------------------------------------------------------- */

/* Execute admitted monetary transformations in the order bound from `prompt`.
 * Returns 1 with result JSON (accepted true or abstention with reason/candidates),
 * 0 if `prompt` is in a different domain (`parse(prompt)` is None), -1 on error. */
int anpm_money_serve(const char *store_path, const char *prompt, char **json_out);

/* Compile and (when store_path is non-empty and compile_only is not set) admit
 * an observed monetary equation into `store_path` (moc_money_learning +
 * moc_money_composition.compile_job).
 * `req_json`: {"example": {...}, "response": {...}, "compile_only": false}.
 * Returns 1 with status JSON ("admitted"|"known"|"rejected"|"compiled"), -1 on error. */
int anpm_money_learn(const char *store_path, const char *req_json, char **json_out);

/* Load `<store_path>/routers/money-order-v1.json`.
 * Returns 1 with model JSON, 0 if checkpoint does not exist, -1 on corrupt/error. */
int anpm_order_checkpoint_load(const char *store_path, char **json_out);

/* Durably install `model_json` into `<store_path>/routers/money-order-v1.json`.
 * Preserves existing file inode/mtime when structurally equal (`changed: false`).
 * Returns 1 with {"changed", "path", "model_bytes"} (if json_out != NULL), -1 on error. */
int anpm_order_checkpoint_save(const char *store_path, const char *model_json, char **json_out);

/* Serve a two-adjustment monetary request via the learned order router at
 * `<store_path>/routers/money-order-v1.json`.
 * Returns 1 with result JSON (including `order_decision`), 0 if different domain,
 * -1 on error. */
int anpm_learned_order_serve(const char *store_path, const char *prompt, char **json_out);

/* Fit the selective order classifier from labeled rows or teacher observations.
 * `examples_json`: either a JSON array of rows ({features, label, mention_order}
 * or {prompt, teacher, expected_totals}) or an object
 * {"rows": [...], "training_sha256": "...", "require_both_directions": false,
 *  "include_counts": false}.
 * Returns 1 with `anpm.order-model.v1` JSON in `*model_json_out`, -1 on error. */
int anpm_learned_order_train(const char *examples_json, char **model_json_out);

/* ----------------------------------------------------------------------------
 * 2. Offer Scope & Retail Context / Phrasing / Live (src/retail_context.cpp)
 *    Parity with: moc_offer_scope.py, moc_retail_context.py,
 *                 moc_retail_phrasing.py, moc_retail_subcall.py,
 *                 moc_retail_live.py
 * ---------------------------------------------------------------------------- */

/* Parse a retail offer-scope prompt (moc_offer_scope.scene).
 * Returns 1 with scene JSON, 0 if unbound (reason in anpm_retail_last_error()),
 * -1 on invalid arguments. */
int anpm_offer_scope_parse(const char *prompt, char **json_out);

/* Evaluate `prompt` against an AOSC\x01 ScopeModel checkpoint (`store_path` may be
 * a direct `.bin` file or a store directory containing `scope.bin` or
 * `offer-scope/studies/.../scope.bin`; NULL/empty evaluates against empty model).
 * Returns 1 with prediction JSON, -1 on corrupt checkpoint or invalid arguments. */
int anpm_offer_scope_eval(const char *store_path, const char *prompt, char **json_out);

/* Canonicalize retail clause phrasing (moc_retail_phrasing.canonical_prompt) and
 * attempt moc_retail_context.read() on the canonical prompt.
 * Returns 1 with {"canonical_prompt", "changed", "parsed", "error"}, -1 on error. */
int anpm_retail_phrasing_parse(const char *prompt, char **json_out);

/* Predict retail scope applicability via ARSC\x01 RetailContextModel (or PhrasingModel
 * when loaded via `<store>/retail-context/active.json`). `store_path` may be a
 * `.bin` file, a store directory, or NULL/empty for an empty model.
 * Returns 1 with prediction JSON (including `trace`), -1 on corrupt checkpoint/error. */
int anpm_retail_context_lookup(const char *store_path, const char *prompt, char **json_out);

/* Compile an offer-scope (`AOSC\x01`) or retail-context (`ARSC\x01`) binary
 * checkpoint from teacher receipts/observations and optionally write it atomically.
 * Returns 1 with compilation summary JSON, -1 on validation or I/O error. */
int anpm_retail_context_compile(const char *req_json, char **json_out);

/* Serve a live retail request against `<store_path>/retail-context/active.json`,
 * verified typed context links, and the admitted `percentage_change`/`remaining`
 * numerical graph (moc_retail_live.handle + moc_retail_subcall.reviewed_trial).
 * `reference_iso` is optional (may be NULL).
 * `quote_json` is optional (may be NULL): when provided on deferral/fallback,
 * supplies a pre-fetched native/teacher completion JSON for offline/unit testing;
 * when NULL on deferral, calls native transport (`anpm_native_ask`) and captures
 * errors cleanly into the run JSON.
 * Returns 1 if handled (served or fallback/error), 0 if outside retail gate or
 * no active retail checkpoint, -1 on invalid arguments. */
int anpm_retail_live_serve(const char *store_path, const char *prompt,
                           const char *reference_iso, const char *quote_json,
                           char **json_out);

/* ----------------------------------------------------------------------------
 * 3. Fixed Price, Linear Factor & Goods Apps (src/fixed_linear_goods.cpp)
 *    Parity with: moc_fixed_price.py, moc_linear_factor.py, moc_goods_apps.py
 * ---------------------------------------------------------------------------- */

/* Serve a fixed written-factor price prompt via admitted `bind_fixed_factor`
 * reader and `total_of_related_prices` graph (moc_fixed_price.handle).
 * Returns 1 with run JSON, 0 if unmatched or unadmitted, -1 on error. */
int anpm_fixed_price_serve(const char *store_path, const char *prompt, char **json_out);

/* Qualify and admit a written-factor price binding (moc_fixed_price.qualify).
 * `req_json` provides `item`, `guess`, and optional `precomputed` teacher
 * receipts (or uses live `anpm_teacher_complete` via libanpm_transport.so).
 * Returns 1 with decision JSON ("admitted"|"withheld"), 0 if ineligible, -1 on error. */
int anpm_fixed_price_teach(const char *store_path, const char *req_json, char **json_out);

/* Serve a signed integer linear binomial factorization prompt via the admitted
 * `factor_integer_linear_binomial` graph (moc_linear_factor.handle).
 * Returns 1 with run JSON, 0 if unmatched or unadmitted, -1 on error. */
int anpm_linear_factor_serve(const char *store_path, const char *prompt, char **json_out);

/* Qualify and admit the linear integer binomial factoring graph
 * (moc_linear_factor.teach). `req_json` provides `item`, `guess`, and optional
 * `nominations` / `worked_probes` (or uses live teacher transport).
 * Returns 1 with decision JSON ("admitted"|"verified"|"withheld"), 0 if ineligible,
 * -1 on error. */
int anpm_linear_factor_teach(const char *store_path, const char *req_json, char **json_out);

/* Classify a goods component lesson prompt ("math" | "economics" | "python").
 * Returns 1 with kind string in `*kind_out`, 0 if not a lesson prompt, -1 on error. */
int anpm_goods_subject(const char *prompt, char **kind_out);

/* Bind a goods CLI application prompt to a validated Spec (moc_goods_apps.bind).
 * Returns 1 with spec JSON in `*spec_json_out` (`*reason_out = NULL`),
 * 0 if unbound (sets `*spec_json_out = NULL`; if recognized as a goods request
 * with an abstention reason, populates `*reason_out` when non-NULL), -1 on error. */
int anpm_goods_bind(const char *prompt, char **spec_json_out, char **reason_out);

/* Demand-driven link of verified math/economics/python components into an
 * emitted Python CLI program (moc_goods_apps.link using libanpm_store.so
 * anpm_goods_order_for_ports, anpm_goods_source_assignments, anpm_goods_cli_lines).
 * Returns 1 with {"code", "roots", "links", "filename", "ordered"}, -1 on error. */
int anpm_goods_link(const char *spec_json, const char *available_json,
                    char **result_json_out);

#ifdef __cplusplus
}
#endif
