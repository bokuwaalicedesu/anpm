#pragma once

#include "anpm/arena.h"
#include "anpm/graph_codec.h"
#include "anpm/links.h"
#include "anpm/purchase.h"
#include "anpm/ram_guard.h"
#include "anpm/store.h"
#include "anpm/transport.h"

#include <nlohmann/json.hpp>

#include <array>
#include <cstdint>
#include <filesystem>
#include <functional>
#include <map>
#include <memory>
#include <optional>
#include <set>
#include <stdexcept>
#include <string>
#include <string_view>
#include <unordered_map>
#include <unordered_set>
#include <utility>
#include <vector>

namespace anpm::purchase_detail {

using json = nlohmann::json;
using Bytes = std::vector<uint8_t>;
using Digest = std::array<uint8_t, 32>;
namespace fs = std::filesystem;

/* ============================================================================
 * Error handling & heap allocation
 * ============================================================================ */

void clear_error();
void set_error(const std::string &msg);
const char *last_error();
char *dup_string(std::string_view sv);

/* ============================================================================
 * UTF-8 / codepoint offset utilities (matching Python str indexing)
 * ============================================================================ */

std::u32string utf8_to_u32(std::string_view s);
std::string u32_to_utf8(std::u32string_view s);
std::vector<size_t> utf8_cp_offsets(std::string_view s);
int utf8_cp_len(std::string_view s);
std::string cp_slice(std::string_view s, const std::vector<size_t> &offsets,
                     int cp_start, int cp_end);
std::string cp_slice(std::string_view s, int cp_start, int cp_end);
int byte_to_cp(const std::vector<size_t> &offsets, size_t byte_pos);
std::string ascii_lower(std::string_view s);
std::string utf8_casefold(std::string_view s);
std::string trim_ws(std::string_view s);
std::string collapse_ws(std::string_view s);
std::string strip_chars(std::string_view s, std::string_view chars);
std::string rstrip_chars(std::string_view s, std::string_view chars);
std::string lstrip_chars(std::string_view s, std::string_view chars);
bool is_ascii_str(std::string_view s);
bool is_ascii_alpha(std::string_view s);
bool is_ascii_digits(std::string_view s);
bool is_unicode_alpha_cp(char32_t c);
bool is_unicode_alnum_cp(char32_t c);
bool is_unicode_space_cp(char32_t c);
bool is_unicode_alpha_str(std::string_view s);
std::string capitalize_first(std::string_view s);
std::vector<std::string> split_ws(std::string_view s);
std::string join_vec(const std::vector<std::string> &v, std::string_view sep);
std::string replace_all(std::string_view s, std::string_view from, std::string_view to);
std::string replace_quotes_ascii(std::string_view s);

/* ============================================================================
 * Exact Rational Arithmetic (checked __int128 matching Python Fraction)
 * ============================================================================ */

struct Rat {
    __int128 num = 0;
    __int128 den = 1;

    Rat() = default;
    Rat(int64_t n);
    Rat(__int128 n, __int128 d);

    static Rat parse(std::string_view s);
    static Rat from_json(const json &v);

    void normalize();
    bool is_zero() const { return num == 0; }
    bool is_neg() const { return num < 0; }
    bool is_pos() const { return num > 0; }
    bool is_int() const { return den == 1; }
    int64_t to_int64() const;
    std::string num_str() const;
    std::string den_str() const;
    std::string to_string() const;

    Rat operator-() const;
    Rat operator+(const Rat &o) const;
    Rat operator-(const Rat &o) const;
    Rat operator*(const Rat &o) const;
    Rat operator/(const Rat &o) const;
    bool operator==(const Rat &o) const { return num == o.num && den == o.den; }
    bool operator!=(const Rat &o) const { return !(*this == o); }
    bool operator<(const Rat &o) const;
    bool operator<=(const Rat &o) const { return *this < o || *this == o; }
    bool operator>(const Rat &o) const { return o < *this; }
    bool operator>=(const Rat &o) const { return o <= *this; }
};

std::string i128_to_string(__int128 v);

/* ============================================================================
 * Hashing, JSON, Base85 (RFC 1924 / Python b85), Zlib
 * ============================================================================ */

Digest sha256_bytes(const void *data, size_t len);
std::string sha256_hex(std::string_view sv);
std::string sha256_hex_bytes(const Bytes &b);
std::string to_hex(const uint8_t *data, size_t len);
bool from_hex(std::string_view hex, Bytes &out);
bool is_hex64(std::string_view s);

void check_finite_json(const json &j);
std::string canonical_json(const json &j);
std::string py_json_dumps(const json &j, bool compact = false, bool ensure_ascii = true);
std::string contract_id_cpp(const json &contract);

std::string b85_encode(const uint8_t *data, size_t len);
Bytes b85_decode(std::string_view s);

Bytes zlib_compress_9(const uint8_t *data, size_t len);
Bytes zlib_decompress_exact(const uint8_t *data, size_t len, size_t max_len);

/* ============================================================================
 * Filesystem, Locking, Store & Teacher Client
 * ============================================================================ */

fs::path expand_and_resolve(std::string_view raw);
void ensure_dir(const fs::path &dir);
void fsync_dir(const fs::path &dir);
void atomic_write_bytes(const fs::path &target, const uint8_t *data, size_t len);
void save_json_atomic(const fs::path &target, const json &obj);
Bytes read_file_bytes(const fs::path &p, bool &found);
json read_json_file(const fs::path &p);

struct FileLock {
    int fd = -1;
    bool locked = false;
    explicit FileLock(const fs::path &lock_path, bool blocking = true);
    ~FileLock();
    FileLock(const FileLock &) = delete;
    FileLock &operator=(const FileLock &) = delete;
};

struct StoreGuard {
    anpm_store *handle = nullptr;
    fs::path dir;
    explicit StoreGuard(const fs::path &store_dir,
                        uint64_t budget_bytes = 64ULL * 1024 * 1024);
    ~StoreGuard();
    StoreGuard(const StoreGuard &) = delete;
    StoreGuard &operator=(const StoreGuard &) = delete;
};

std::optional<json> store_lookup_execution(anpm_store *store, const json &contract);
std::optional<json> store_lookup_execution_id(anpm_store *store, const std::string &hex_id);
json store_records(anpm_store *store, bool include_evidence = false);
json store_admit(anpm_store *store, const json &contract, const json &program,
                 const json &evidence);
void link_remember(const fs::path &store_dir, const json &parent_contract,
                   const std::string &role, const json &target_contract,
                   const std::string &input_type, const std::string &output_type);

void require_headroom_cpp();

/* Teaching claims reader (`teaching-v1/claims/<claim_id>/index.bin`) for
 * `moc_induced_teaching.active_records` parity without extra .so dependency. */
bool teaching_claim_active(const fs::path &store_dir, const std::string &domain,
                           const std::string &relation, const std::string &source_id);

/* Induced integer program evaluation (`moc_induced_program.evaluate`). */
int64_t induced_program_evaluate(const Bytes &program, int64_t value);

/* Active induced count records (`moc_induced_teaching.active_records`). */
std::vector<json> induced_active_records(const fs::path &store_dir, anpm_store *store);

struct TeacherClient {
    anpm_purchase_teacher_cb cb = nullptr;
    void *ctx = nullptr;
    std::optional<json> identity_override;
    bool skip_headroom = false;

    json teacher_configuration() const;
    json request_teacher(const json &messages, int max_tokens,
                         const std::optional<json> &response_schema = std::nullopt,
                         const std::string &kind = "text",
                         const std::string &folder = "",
                         const std::string &name = "") const;

    /* Port of moc_count_guard_language.call(folder, name, instruction, prompt, schema) */
    std::pair<std::string, json> guard_call(const fs::path &folder,
                                            const std::string &name,
                                            const std::string &instruction,
                                            const std::string &prompt,
                                            const json &schema) const;

    /* Port of moc_induced_teaching._observe(job, name, messages, schema, identity, ...) */
    json observe_structured(const fs::path &job, const std::string &name,
                            const json &messages, const json &schema,
                            const json &identity, bool existing_only = false) const;
};

json schema_obj(const std::vector<std::pair<std::string, json>> &props);
json schema_string();
json schema_integer();
json schema_enum(const std::vector<std::string> &values);

/* ============================================================================
 * Python difflib.SequenceMatcher & random.Random(int) exact parity
 * ============================================================================ */

struct MatchBlock {
    size_t a = 0;
    size_t b = 0;
    size_t size = 0;
};

std::vector<MatchBlock> sequence_matching_blocks(const std::vector<std::string> &a,
                                                 const std::vector<std::string> &b);

class PyRandom {
public:
    explicit PyRandom(uint32_t seed);
    uint32_t next_u32();
    size_t randbelow(size_t n);
    template <typename T>
    void shuffle(std::vector<T> &items) {
        if (items.size() <= 1) return;
        for (size_t i = items.size() - 1; i > 0; --i) {
            size_t j = randbelow(i + 1);
            std::swap(items[i], items[j]);
        }
    }

private:
    std::array<uint32_t, 624> mt_{};
    size_t idx_ = 624;
    void twist();
};

/* ============================================================================
 * Core Lexical & Span Primitives (src/purchase_lexicon.cpp)
 * ============================================================================ */

struct Token {
    std::string text;
    int start = 0; // Unicode codepoint offset
    int end = 0;   // Unicode codepoint offset
};

struct NumberSpan {
    int start = 0;
    int end = 0;
    std::string text;
    int64_t value = 0;
};

/* Word-to-number inventories */
const std::unordered_map<std::string, int64_t> &grounding_words_0_99();
const std::unordered_map<std::string, int64_t> &choice_role_words_0_39();

/* moc_purchase_roles lexical primitives */
std::vector<Token> pr_tokens(std::string_view s);
std::vector<std::string> pr_normalized(const std::vector<Token> &ts);
std::string pr_stem(std::string_view w);
std::pair<int, int> pr_check_span(std::string_view text, const json &span);
std::vector<std::pair<std::vector<Token>, bool>> pr_chunks(const std::vector<Token> &ts);
json pr_fragment(const std::vector<Token> &ts, std::string_view prompt,
                 const std::vector<size_t> &offsets);
json pr_fragment(const std::vector<Token> &ts, std::string_view prompt);

struct NumVal {
    bool ok = false;
    bool is_int = false;
    int64_t int_val = 0;
    std::string str_val;
};
NumVal pr_number_value(std::string_view text, bool quantity);

bool pr_same_name(std::string_view a, std::string_view b, const json &relations);
std::optional<json> pr_item_relation(std::string_view a, std::string_view b);
std::optional<json> pr_signed_head(const json &row, const std::string &kind,
                                   std::string_view a, std::string_view b);

/* moc_choice_role_forms.number_spans & moc_count_scope.lemma */
std::vector<NumberSpan> choice_number_spans(std::string_view prompt);
std::string count_scope_lemma(std::string_view word);

/* moc_purchase_units */
std::map<std::string, int> units_denominations(const json &row);
std::string units_intervene_amount(const json &port, int64_t dollars);
std::vector<Token> units_normalize_money(const std::vector<Token> &ts,
                                         std::string_view text,
                                         const std::map<std::string, int> &units);
std::vector<std::pair<std::string, json>> units_measures(const std::vector<Token> &ts,
                                                         std::string_view prompt);
std::vector<std::string> units_lexical_atoms(
    std::string_view text,
    const std::unordered_map<std::string, std::string> &inflections = {});
std::optional<json> units_signed_reference(const json &row, const std::string &kind,
                                           std::string_view left, std::string_view right);
bool units_matches(std::string_view left, std::string_view right,
                   const std::optional<std::string> &container, const json &model);

/* Forward declaration of Reader (implemented in src/purchase_semantics.cpp) */
class PurchaseReader;
class PurchaseVocabulary;

/* moc_purchase_types */
inline constexpr const char *kActorTypesVersion = "purchase-actor-types.v1";
inline constexpr int kWordNetGroup = 14;
inline constexpr int kWordNetPerson = 18;

json types_learn(const std::unordered_map<std::string, int> &words,
                 const std::unordered_map<int, std::tuple<int, std::string, std::vector<int>>> &nodes,
                 const std::vector<std::string> &anchors);
std::optional<json> types_acquire(const fs::path &store_dir, const std::vector<json> &rows,
                                  const json &semantics);

class BuyerTypes {
public:
    struct Category {
        std::string name;
        int root = 0;
        std::string nouns; // " word1 word2 "
    };

    explicit BuyerTypes(const json &model);

    bool subjects_agree(const PurchaseReader &reader,
                        const std::vector<std::pair<std::vector<Token>, bool>> &sections,
                        std::string_view text) const;
    std::optional<json> recognize(const std::vector<Token> &atoms,
                                  const std::vector<std::string> &following,
                                  std::string_view text) const;

    const std::string &evidence() const { return evidence_; }
    const std::vector<Category> &classes() const { return classes_; }

private:
    std::string evidence_;
    std::vector<Category> classes_;
    std::vector<std::pair<std::vector<std::string>, std::string>> actions_;
};

/* moc_purchase_fact_chart & moc_purchase_local_facts */
const std::unordered_set<std::string> &fc_coord();
const std::unordered_set<std::string> &fc_articles();
const std::unordered_set<std::string> &fc_copula();
const std::unordered_set<std::string> &fc_do();
const std::unordered_set<std::string> &fc_boundary();
const std::unordered_set<std::string> &lf_function();
const std::unordered_set<std::string> &lf_logic();

std::string fc_normalize(std::string_view x);
std::optional<std::set<std::string>> fc_facts(const std::vector<std::string> &seq);
std::vector<std::string> fc_localize(const std::vector<std::string> &seq);
std::vector<json> fc_fragments(const json &model);
std::string lf_lemma(std::string_view w);
std::set<std::string> lf_words(const std::vector<std::string> &seq);

struct FactCandidate {
    int end = 0;
    std::map<std::string, json> fields;
    std::vector<std::string> proofs;
};

struct SentenceParse {
    std::map<std::string, json> fields;
    std::vector<std::string> proofs;
};

class LocalFacts {
public:
    explicit LocalFacts(const json &model);
    std::vector<FactCandidate> events(const std::vector<Token> &ts,
                                      std::string_view text,
                                      const PurchaseReader &partial) const;
    std::vector<FactCandidate> goals(const std::vector<Token> &ts,
                                     std::string_view text,
                                     const PurchaseReader &partial) const;
    std::vector<FactCandidate> baskets(const std::vector<Token> &ts,
                                       std::string_view text,
                                       const PurchaseReader &partial) const;

private:
    std::vector<std::pair<std::vector<std::string>, std::vector<std::string>>> selectors_;
    std::vector<std::vector<std::string>> collectives_;
    std::unordered_set<std::string> basis_;
    std::unordered_map<std::string, std::vector<std::string>> properties_;
    std::unordered_map<std::string, std::unordered_set<std::string>> allowed_;
    std::unordered_map<std::string, std::unordered_set<std::string>> terms_;
    std::unordered_set<std::string> intents_;
    std::set<std::vector<std::string>> joins_;
    std::vector<std::pair<std::string, std::set<std::string>>> total_witnesses_;
    std::unordered_map<std::string, std::unordered_map<std::string, std::string>> proofs_;
    std::unordered_set<std::string> optional_actors_;
    std::unordered_map<std::string, std::set<std::vector<std::string>>> operators_;
    std::unordered_set<std::string> price_;
    std::unordered_set<std::string> total_;
    std::unordered_set<std::string> function_;
    std::unordered_set<std::string> vocab_;
};

class GoalMatcher {
public:
    explicit GoalMatcher(const std::vector<json> &rules);
    static std::vector<std::string> skeleton(const std::vector<std::string> &seq);
    std::vector<std::string> reduce(const std::vector<std::string> &shape) const;
    std::vector<FactCandidate> match(const std::vector<Token> &ts,
                                     std::string_view text,
                                     const PurchaseReader &partial) const;

private:
    std::map<std::vector<std::string>, std::string> keys_;
    std::unordered_map<std::string, std::pair<std::string, std::string>> optional_;
};

class FactChart {
public:
    explicit FactChart(const json &model);
    ~FactChart();
    std::vector<SentenceParse> parse(const std::vector<Token> &ts,
                                     bool is_question,
                                     std::string_view text) const;
    const std::unordered_map<std::string, std::vector<std::string>> &price_conditions() const {
        return price_conditions_;
    }

private:
    std::vector<SentenceParse> parse_inner(const std::vector<Token> &ts,
                                           bool is_question,
                                           std::string_view text) const;
    std::unique_ptr<PurchaseReader> partial_;
    std::unique_ptr<GoalMatcher> goals_;
    std::unique_ptr<LocalFacts> local_;
    std::unordered_map<std::string, std::vector<std::string>> price_conditions_;
};

/* Auxiliary acquisition functions in src/purchase_lexicon.cpp */
std::vector<json> actors_annotated(const fs::path &store_dir, const std::vector<json> &rows,
                                   const TeacherClient &tc, int limit = 8);
fs::path denominations_folder(const fs::path &store_dir, const TeacherClient &tc);
json denominations_acquire(const fs::path &store_dir, const TeacherClient &tc);
fs::path selectors_folder(const fs::path &store_dir, const TeacherClient &tc);
json selectors_acquire(const fs::path &store_dir, const TeacherClient &tc);
fs::path utterances_folder(const fs::path &store_dir, const TeacherClient &tc);
std::vector<json> utterances_prepare(const fs::path &store_dir, const TeacherClient &tc,
                                     int limit = 36);
std::vector<json> variation_vary(const fs::path &store_dir, const TeacherClient &tc);

/* ============================================================================
 * Purchase Semantics, Roles, Wording, Curriculum (src/purchase_semantics.cpp)
 * ============================================================================ */

inline constexpr const char *kPurchaseRolesVersion = "two-item-role-constructions.v1";
inline constexpr const char *kRelationTeacherVersion = "purchase-relation-meaning.v1";
inline constexpr const char *kOperatorLessonsVersion = "purchase-role-operators.v1";
inline constexpr const char *kCurriculumVersion = "purchase-role-natural-curriculum.v2";
inline constexpr const char *kWordingVersion = "purchase-wording-v1";
inline constexpr const char *kWordingFolder = "wording-induction-v1";

class PurchaseVocabulary {
public:
    explicit PurchaseVocabulary(const json &model);
    bool individual(const std::vector<std::string> &seq, const std::string &ref,
                    bool singleton = false) const;
    std::optional<std::set<std::string>> parse(const std::vector<std::string> &seq,
                                               const std::string &mode) const;

    std::vector<std::string> proofs;
    std::map<std::vector<std::string>, std::set<std::string>> terms;
    std::set<std::string> openers;
    std::set<std::vector<std::string>> amount_questions;
    std::map<std::string, std::set<std::string>> witnesses;
    std::set<std::string> same;
    std::set<std::string> actors;
    std::set<std::string> places;
    std::map<std::vector<std::string>, std::string> slots;
    std::set<std::vector<std::string>> nominal_totals;
    std::set<std::string> unit_prefixes;
    std::set<std::vector<std::string>> unit_suffixes;
    std::set<std::string> unit_properties;
    std::set<std::string> payment;
    std::set<std::string> collective;
    std::set<std::string> units;
    std::set<std::string> joins;
    std::set<std::string> closed;
    std::set<std::string> banned;
};

struct RoleResult {
    int64_t cents = 0;
    json binding;
};

class PurchaseReader {
public:
    explicit PurchaseReader(const json &model);
    ~PurchaseReader();

    std::vector<Token> tokenize(std::string_view prompt) const;
    std::vector<std::pair<std::string, json>> measures(std::string_view prompt) const;
    bool compatible_item(std::string_view name, std::string_view reference,
                         const std::optional<std::string> &container = std::nullopt) const;
    bool accept_item(const std::vector<Token> &ts) const;
    bool accept_actor(const std::vector<Token> &atoms, std::string_view prompt) const;

    std::vector<SentenceParse> parse_sentence(const std::vector<Token> &ts,
                                              bool question,
                                              std::string_view prompt) const;
    std::vector<FactCandidate> parse_sentence_prefix(const std::vector<Token> &ts,
                                                     bool question,
                                                     std::string_view prompt) const;
    std::optional<RoleResult> read(std::string_view prompt) const;
    std::optional<RoleResult> join_choices(
        const std::vector<std::vector<SentenceParse>> &choices, bool evaluate = true) const;

    const json &model() const { return model_; }
    const PurchaseVocabulary *semantics() const { return semantics_.get(); }
    const FactChart *chart() const { return chart_.get(); }
    const BuyerTypes *buyer_types() const { return buyer_types_.get(); }
    const std::unordered_set<std::string> &grammar() const { return grammar_; }

private:
    struct PatternGroup {
        std::vector<std::string> fields;
        // choices[i]: map from gap token sequence -> vector of witness IDs (1 or 2)
        std::vector<std::map<std::vector<std::string>, std::vector<std::string>>> choices;
    };

    json model_;
    std::map<bool, std::vector<PatternGroup>> patterns_;
    std::unordered_set<std::string> grammar_;
    json relations_;
    Bytes code_;
    std::vector<std::string> operand_order_;
    std::map<std::string, int> denominations_;
    std::set<std::vector<std::string>> actor_mentions_;
    std::unordered_set<std::string> actors_nouns_;
    std::vector<std::vector<std::string>> container_links_;
    int max_tokens_ = 170;

    std::unique_ptr<BuyerTypes> buyer_types_;
    std::unique_ptr<PurchaseVocabulary> semantics_;
    std::unique_ptr<FactChart> chart_;
};

std::shared_ptr<const PurchaseReader> purchase_roles_decode(std::string_view payload);
json purchase_roles_key(int generation = 0);
std::optional<std::pair<int, std::string>> purchase_roles_latest(anpm_store *store);
std::optional<RoleResult> purchase_roles_lookup_cpp(const fs::path &store_dir,
                                                    std::string_view prompt);
json purchase_roles_publish_cpp(const fs::path &store_dir,
                                const std::vector<json> &rows,
                                const std::vector<std::string> &controls,
                                const std::optional<json> &graph_key,
                                const TeacherClient &tc);

std::vector<SentenceParse> semantics_propose(const PurchaseReader &reader,
                                             const PurchaseVocabulary &vocab,
                                             std::string_view prompt);

/* Relationships (moc_purchase_relationships) */
json rel_currency(const json &span, const std::optional<std::string> &source = std::nullopt);
std::string rel_changed_amount(const json &span, std::string_view value);
json rel_scoped_quantities(const fs::path &folder, const json &obs, const TeacherClient &tc);
std::optional<std::pair<json, json>> rel_package_link(std::string_view q, const json &count,
                                                      const json &price_clause);
bool rel_inflection(std::string_view src, std::string_view dst);
std::vector<std::string> rel_labels(const json &ref);
std::vector<json> rel_check_inflection(const fs::path &folder, const json &ref,
                                       const TeacherClient &tc);
std::vector<json> rel_check_package(const fs::path &folder, const json &row, const json &ref,
                                    const TeacherClient &tc);
std::vector<std::pair<int, int>> rel_usd_finditer(std::string_view text);
std::string rel_usd_mask(std::string_view text, char fill = ' ');

/* Curriculum, Operator Lessons, Relation Teacher (src/purchase_semantics.cpp) */
fs::path curriculum_folder(const fs::path &store_dir, const TeacherClient &tc);
std::optional<json> curriculum_ground(const std::string &author, const std::string &k,
                                      const std::string &u, const std::string &text,
                                      int index, const TeacherClient &tc,
                                      bool allow_imperative = false);
bool curriculum_verify(const fs::path &root, json &row, const TeacherClient &tc);
std::string curriculum_change(const json &row, const std::map<std::string, int64_t> &world);
std::string curriculum_example(const json &row, const std::string &k, const std::string &u);
std::vector<json> curriculum_acquire(const fs::path &store_dir, const TeacherClient &tc,
                                     int limit = 24);
std::vector<json> curriculum_paraphrases(const fs::path &store_dir,
                                         const std::vector<json> &rows,
                                         const TeacherClient &tc, int per_source = 5);
std::vector<json> curriculum_training_rows(const fs::path &store_dir,
                                           const std::vector<json> &seed_rows,
                                           const TeacherClient &tc);

fs::path operator_lessons_folder(const fs::path &store_dir, const TeacherClient &tc);
std::vector<json> operator_lessons_author(const fs::path &d, const std::string &role, int i,
                                          const TeacherClient &tc);
json operator_lessons_check(const fs::path &d, const json &row, const TeacherClient &tc);
std::vector<json> operator_lessons_acquire(const fs::path &store_dir, const TeacherClient &tc);

fs::path relation_teacher_directory(const fs::path &store_dir, const TeacherClient &tc);
json relation_teacher_acquire(const fs::path &store_dir, anpm_store *store,
                              const TeacherClient &tc);

/* Wording & Wording Teach (src/purchase_semantics.cpp) */
std::optional<std::pair<json, std::vector<std::string>>> wording_signature(
    std::string_view prompt, const std::vector<std::string> &aliases);
json wording_build_patterns(const std::vector<std::vector<std::string>> &rows);
std::optional<std::string> wording_matches(const std::vector<std::string> &segments,
                                           const json &patterns);
std::optional<json> wording_learned_binding(const fs::path &store_dir, std::string_view prompt);
json wording_teach_cpp(const fs::path &store_dir, const json &req, const TeacherClient &tc);

/* ============================================================================
 * Receipt Engine (src/receipt_engine.cpp)
 * ============================================================================ */

inline constexpr const char *kReceiptEquationVersion = "two-item-receipt-equation.v1";
inline constexpr const char *kReceiptClarificationVersion = "receipt-total-scope.v1";

/* Algebra */
std::vector<json> receipt_quantities(std::string_view prompt);
std::vector<std::string> receipt_equations(std::string_view answer, std::string_view symbol);
std::vector<json> receipt_alternatives(std::string_view answer, std::string_view prompt,
                                       std::string_view unknown);
Rat receipt_evaluate_tree(const json &tree, const std::vector<Rat> &values);
std::string receipt_rebind(std::string_view source, const std::vector<std::string> &values);
Bytes receipt_encode_tree(const json &program);
Rat receipt_run_postfix(const Bytes &code, const std::vector<Rat> &values);

/* Ports */
std::optional<json> receipt_compile_frame(std::string_view prompt, const json &ground,
                                          const Bytes &program, std::string_view symbol);
std::optional<int64_t> receipt_interpret(const json &frame, std::string_view prompt);

/* Observations */
std::pair<std::optional<std::string>, std::optional<int64_t>> receipt_money(
    const fs::path &folder, const std::string &name, const std::string &question,
    const TeacherClient &tc);

/* Role Teacher Helpers (shared with moc_purchase_relationships & clarification) */
json rt_location(std::string_view q, int start, int end);
std::optional<json> rt_quoted(std::string_view q, std::string_view text,
                              const std::optional<json> &within = std::nullopt);
std::optional<json> rt_sentence(std::string_view q, const json &span);
std::vector<std::string> rt_keys(std::string_view phrase);
std::optional<json> rt_noun(std::string_view q, std::string_view claim,
                            const json &around,
                            const std::optional<json> &extra = std::nullopt);
std::optional<std::string> rt_item_head(std::string_view text);
std::vector<json> rt_matching_heads(const json &items,
                                    const std::optional<json> &packaged = std::nullopt);
std::optional<json> rt_literal_referent(std::string_view q, std::string_view claim,
                                        const json &clause);
std::string rt_rebuild(std::string_view q,
                       const std::vector<std::pair<json, std::string>> &substitutions);
json rt_observation(const fs::path &folder, const std::string &prompt, const TeacherClient &tc);
json rt_ground(const json &obs);
json rt_repair_item_ownership(const fs::path &folder, const json &obs, const TeacherClient &tc);
std::vector<json> rt_check_relationships(const json &row, const fs::path &folder,
                                         const TeacherClient &tc);
json rt_finalize(const json &obs, const std::vector<json> &checks, anpm_store *store,
                 const TeacherClient &tc);
bool rt_applicable(const json &item);
bool rt_foreground_agrees(std::string_view answer, int64_t cents);
bool rt_nominated(const fs::path &folder, const std::string &prompt, const TeacherClient &tc);

} // namespace anpm::purchase_detail
