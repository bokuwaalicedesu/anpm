#pragma once

#include "anpm/workers.h"

#include <nlohmann/json.hpp>

#include <array>
#include <cstdint>
#include <filesystem>
#include <functional>
#include <optional>
#include <stdexcept>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace anpm::workers_detail {

using json = nlohmann::json;
namespace fs = std::filesystem;
using Bytes = std::vector<uint8_t>;
using Digest = std::array<uint8_t, 32>;

inline constexpr const char *kRouterFolder = "router-teaching-v1";
inline constexpr const char *kRouterSchema = "anpm.router.rules.v1";
inline constexpr const char *kRouterTextVersion = "router-text.v1";
inline constexpr const char *kBankMagic = "ARTR1";
inline constexpr size_t kMaxBankBytes = 64u * 1024u * 1024u;
inline constexpr const char *kExplanationsDir = "explanations-v1";
inline constexpr const char *kConceptMarker = "concept-facet-v1";

/* Archive review versions (exact parity with moc_router_cycle.py) */
inline constexpr const char *kConceptReviewVersion = "explanation-review-scoped-v2";
inline constexpr const char *kQuantityReviewVersion = "part-quantity-review-v1";
inline constexpr const char *kScalarReviewVersion = "scalar-worked-review-v2";
inline constexpr const char *kScopeReviewVersion = "part-quantity-scoped-review-v7";
inline constexpr const char *kEventReviewVersion = "missing-equal-daily-events-v3";
inline constexpr const char *kChoiceSymbolicVersion = "choice-role-symbolic-permission-v1";
inline constexpr const char *kChoiceProofReviewVersion = "choice-role-complete-interventions-v1";
inline constexpr const char *kChoiceRoleReviewVersion = "choice-role-source-review-v4";
inline constexpr const char *kChoiceRoleReadyVersion = "choice-role-after-counting-admission-v1";
inline constexpr const char *kChoiceReviewVersion = "ordered-repeated-choice-review-v1";
inline constexpr const char *kChoiceClauseVersion = "choice-clause-equivalence-v1";
inline constexpr const char *kMissingSlotReview = "named-slot-source-clarification-v5";
inline constexpr const char *kCountClarificationReview = "count-clarification-membership-witness-v6";
inline constexpr const char *kFactorReviewVersion = "integer-linear-factor-review-v6";

struct OsError : std::runtime_error {
    int err;
    OsError(int e, const std::string &msg) : std::runtime_error(msg), err(e) {}
};

struct LowMemoryError : std::runtime_error {
    json snapshot;
    explicit LowMemoryError(const std::string &msg, json snap = json::object())
        : std::runtime_error(msg), snapshot(std::move(snap)) {}
};

/* Error and heap helpers */
void clear_error();
void set_error(const std::string &msg, int err = 0);
const char *last_error();
int last_errno();
char *dup_string(std::string_view sv);
void assign_out(char **out, std::string_view sv);
void assign_json(char **out, const json &j);

/* Time helpers */
double now_unix_s();
int64_t monotonic_ns();
double elapsed_ms_since(int64_t start_ns);
std::string utc_iso8601();

/* String, JSON, crypto, base64 helpers */
std::string trim_ascii(std::string_view sv);
std::string to_lower_ascii(std::string_view sv);
std::string to_upper_ascii(std::string_view sv);
std::string collapse_spaces_lower(std::string_view sv);
bool is_hex64(std::string_view sv);
std::string to_hex(const uint8_t *data, size_t len);
std::string to_hex(const Digest &d);
bool from_hex(std::string_view hex, Bytes &out);

void check_finite_json(const json &j);
std::string canonical_json(const json &j);
Digest sha256_bytes(const void *data, size_t len);
std::string sha256_hex(std::string_view sv);
std::string digest_json(const json &j);

std::string base64_encode(const uint8_t *data, size_t len);
bool base64_decode(std::string_view in, Bytes &out);

/* Filesystem, atomic writes, locks */
fs::path resolve_path(const std::string &raw);
fs::path default_store_path();
fs::path journal_dir(const std::string &store_path);
void ensure_dir(const fs::path &dir);
void fsync_dir(const fs::path &dir);
Bytes read_bytes_file(const fs::path &p);
json read_json_file(const fs::path &p);
void write_bytes_atomic(const fs::path &dest, const uint8_t *data, size_t len);
void write_json_durable(const fs::path &dest, const json &j);
bool unlink_and_sync(const fs::path &p);

class FlockGuard {
public:
    FlockGuard() = default;
    ~FlockGuard();
    FlockGuard(const FlockGuard &) = delete;
    FlockGuard &operator=(const FlockGuard &) = delete;
    FlockGuard(FlockGuard &&other) noexcept;
    FlockGuard &operator=(FlockGuard &&other) noexcept;

    bool acquire(const fs::path &lock_path, bool blocking = true);
    void release();
    bool locked() const { return fd_ >= 0; }
    int fd() const { return fd_; }

private:
    int fd_ = -1;
};

/* Zlib helpers */
Bytes zlib_compress_bytes(const uint8_t *data, size_t len, int level);
Bytes zlib_decompress_strict(const uint8_t *data, size_t len, size_t max_bytes);
uint32_t crc32_bytes(const uint8_t *data, size_t len);

/* Apple Binary Plist v00 (bplist00) codec matching Python plistlib.FMT_BINARY */
Bytes bplist_encode(const json &root);
json bplist_decode(const uint8_t *data, size_t len);

/* Router bank ARTR1 pack/unpack */
json router_empty_model();
Bytes router_bank_pack(const json &model);
json router_bank_unpack(const uint8_t *data, size_t len);
json router_load_bank(const std::string &store_path);
void router_publish_bank(const fs::path &root, const json &model);

/* Policy & RAM guard */
struct RouterPolicy {
    std::string mode;
    int batch = 8;
    double max_wait = 12.0;
    double retry = 60.0;
    double reserve = 10.0;
    json to_json() const;
};

RouterPolicy router_policy(const std::string &store_path);
bool router_enabled(const std::string &store_path);
bool is_wsl();
void check_ram_reserve(double reserve_pct);
std::string env_str(const char *name, const char *fallback = "");

/* Connected teacher & native transport helpers */
std::string current_adapter_id();
json current_teacher_config();
std::optional<json> extract_teacher_data(const json &native);
json call_native_teacher(const std::string &query,
                         const std::optional<std::vector<std::string>> &labels,
                         anpm_worker_teacher_cb teacher_cb,
                         void *teacher_ctx);
json call_general_teacher(const std::string &prompt,
                          int max_tokens,
                          const std::optional<std::string> &system_policy,
                          const std::optional<std::vector<std::string>> &choices,
                          const std::optional<std::string> &grammar,
                          const std::optional<std::string> &endpoint_override,
                          const std::string &ns,
                          const std::optional<std::pair<std::string, std::string>> &expected_teacher,
                          anpm_worker_teacher_cb teacher_cb,
                          void *teacher_ctx);

/* Router cycle internals shared with agenda & curriculum */
json router_enqueue_internal(const std::string &store_path, const json &item, bool kick);
json router_nomination_internal(const fs::path &root,
                                const json &item,
                                const std::string &query,
                                const std::optional<std::vector<std::string>> &labels,
                                anpm_worker_teacher_cb teacher_cb,
                                void *teacher_ctx,
                                std::vector<json> *receipts_out,
                                double reserve_pct = 10.0,
                                bool skip_ram = false);
std::pair<json, bool> router_merge_models(const json &model, const std::vector<json> &prepared);
json router_receipt_summary(const json &data);
std::vector<fs::path> router_pending_markers(const fs::path &root);

/* Router text helpers (moc_router_text.py parity) */
std::vector<std::string> router_text_signatures(const std::string &text);
json router_text_make_rule(const std::string &use_kind,
                           const json &key_val,
                           const std::string &label,
                           const json &extra = json::object());
std::optional<std::pair<std::string, std::string>> router_text_frame(const std::string &prompt);
std::pair<std::string, std::vector<std::string>>
router_text_domain_question(const json &item,
                            const std::string &store_path,
                            const std::vector<std::string> &extra = {});
bool router_text_agreed(const std::string &answer,
                        const std::string &expected,
                        const std::string &core,
                        const std::string &domain);
std::vector<std::string> router_text_changed_measurements(const std::string &prompt,
                                                          const std::string &domain);
std::optional<json> router_text_nomination_score(const std::string &prompt, const json &rules);
std::optional<json> router_text_serve_internal(const std::string &store_path,
                                               const std::string &prompt,
                                               const std::string &reference_iso,
                                               const std::string &default_zone);

/* Concept explanation & explanation memory (moc_concept_explanation.py + moc_explanation_memory.py) */
struct ConceptRequest {
    std::string subject;
    std::string facet;
    std::string refinement;
    std::string setting;

    std::string key() const;
    std::string root_id() const;
    std::string relation() const;
    std::string graph_id() const;
};

std::string concept_question_for(const std::string &subject, const std::string &facet);
std::optional<ConceptRequest> concept_parse(const std::string &prompt,
                                            const std::string &context = "");

struct ExplanationTopic {
    std::string topic;
    json routing;
    std::vector<std::array<uint8_t, 3>> edges;
};

struct ExplanationStored {
    json explained;
    json claim_status;
    std::string source_id;
};

std::vector<ExplanationTopic> explanation_catalog(const std::string &store_path);
std::optional<json> explanation_explain(const std::string &store_path,
                                        const std::vector<int> &roots,
                                        const std::string &topic,
                                        const std::vector<std::vector<int>> &groups);
json explanation_admit(const std::string &store_path,
                       const std::map<int, std::string> &clauses,
                       const std::vector<std::array<uint8_t, 3>> &edges,
                       const json &evidence);
std::optional<ExplanationStored> concept_stored(const std::string &store_path,
                                                const ConceptRequest &frame);
bool explanation_verify_state_bin(const fs::path &explanations_dir,
                                  json &report_out,
                                  std::vector<std::string> &errors_out);

/* Capacity lesson binder & evaluator (moc_capacity_lesson.py parity for boundary curriculum) */
struct CapacityFrame {
    std::string resource;
    double capacity_units = 0.0; /* exact rational/decimal represented cleanly */
    double demand_units = 0.0;
    int64_t capacity_num = 0;    /* scaled integer in base unit (bytes or count * 10^6) */
    int64_t demand_num = 0;
    int64_t scale_denom = 1;
    std::string unit;            /* "count", "KB", "MB", "GB", "TB", "KiB", "MiB", "GiB", "TiB" */
    std::string basis = "available";

    std::string label() const;
    json contract() const;
    std::string contract_id() const;
    int rank() const;
    std::string show_value(int64_t scaled_bytes) const;
};

std::optional<CapacityFrame> capacity_bind(const std::string &prompt);
struct CapacityEvalResult {
    std::string state; /* SHORTAGE | EXACT | SPARE */
    std::string delta;
    std::string answer;
};
CapacityEvalResult capacity_evaluate(const CapacityFrame &frame, const json &program);

/* Teaching agenda internal entrypoints (implemented in teaching_agenda.cpp) */
bool &agenda_background_ref();
std::string agenda_review_issue_internal(const json &item, const json &result);
json agenda_enqueue_inquiry_internal(const std::string &store_path,
                                     const json &item,
                                     const json &result);
json agenda_study_inquiry_internal(const json &item,
                                   anpm_worker_teacher_cb teacher_cb,
                                   void *teacher_ctx);
json agenda_study_facet_internal(const std::string &store_path,
                                 const json &item,
                                 anpm_worker_teacher_cb teacher_cb,
                                 void *teacher_ctx);
std::optional<json> agenda_teach_concept_wording_internal(const std::string &store_path,
                                                          const json &item,
                                                          anpm_worker_teacher_cb teacher_cb,
                                                          void *teacher_ctx,
                                                          std::vector<json> *probes_out);
json agenda_coverage_internal(const std::string &store_path);

/* Component & Boundary curriculum internal entrypoints (implemented in curriculum_worker.cpp) */
json component_curriculum_study_internal(const std::string &store_path,
                                         const json &item,
                                         anpm_worker_teacher_cb teacher_cb,
                                         void *teacher_ctx);
json boundary_curriculum_study_internal(const std::string &store_path,
                                        const json &item,
                                        anpm_worker_teacher_cb teacher_cb,
                                        void *teacher_ctx);

/* Thread-local active probe collector used during router_cycle_run_once */
extern thread_local std::vector<json> *g_active_probes;
extern thread_local double g_active_reserve;
extern thread_local bool g_active_skip_ram;

} // namespace anpm::workers_detail
