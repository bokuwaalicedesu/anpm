#pragma once
#include "anpm/graph_codec.h"
#include "anpm/grounded.h"
#include "anpm/links.h"
#include "anpm/store.h"

#include <nlohmann/json.hpp>

#include <array>
#include <cstdint>
#include <filesystem>
#include <map>
#include <optional>
#include <stdexcept>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace anpm::grounded_detail {

using json = nlohmann::json;
using Bytes = std::vector<uint8_t>;
using Digest = std::array<uint8_t, 32>;

/* Error & allocation helpers (implemented in grounded_ops.cpp) */
void clear_error();
void set_error(const std::string &msg);
const char *last_error();
char *dup_string(std::string_view s);

/* Guard exception for policy/domain rejections (distinguished from -1 internal/parse errors) */
struct GuardError : std::runtime_error {
    explicit GuardError(const std::string &msg) : std::runtime_error(msg) {}
};

/* Crypto / encoding / filesystem helpers */
Digest sha256_bytes(const void *data, size_t len);
Digest sha256_sv(std::string_view sv);
std::string to_hex(const uint8_t *data, size_t len);
std::string to_hex(const Digest &d);
bool from_hex(std::string_view hex, Bytes &out);
bool is_hex64(std::string_view s);
uint32_t crc32_bytes(const uint8_t *data, size_t len);
Bytes zlib_compress_default(const uint8_t *data, size_t len);
Bytes zlib_decompress_exact(const uint8_t *data, size_t len, size_t max_bytes);
Bytes read_file_bounded(const std::filesystem::path &p, size_t max_bytes);
void fsync_dir_cpp(const std::filesystem::path &dir);
void ensure_dir_synced(const std::filesystem::path &dir);
void atomic_packed_write(const std::filesystem::path &path, const Bytes &data,
                         const char *conflict_msg);

/* Store wrappers around libanpm_store.so C ABI */
struct StoreHandle {
    anpm_store *ptr = nullptr;
    std::filesystem::path path;
    StoreHandle() = default;
    explicit StoreHandle(const std::filesystem::path &dir,
                         uint64_t budget = 64ULL << 20);
    ~StoreHandle();
    StoreHandle(const StoreHandle &) = delete;
    StoreHandle &operator=(const StoreHandle &) = delete;
    StoreHandle(StoreHandle &&other) noexcept;
    StoreHandle &operator=(StoreHandle &&other) noexcept;
};

std::string canonical_json_cpp(const json &j);
std::string contract_id_cpp(const json &contract);
std::optional<json> store_lookup_execution_cpp(anpm_store *store, const json &contract);
std::optional<json> store_lookup_id_cpp(anpm_store *store, const std::string &hex_id,
                                        bool include_evidence = false);
json store_records_cpp(anpm_store *store, bool include_evidence = false);
json store_admit_cpp(anpm_store *store, const json &contract, const json &program,
                     const json &evidence, const json *graph = nullptr);

/* Exact 128-bit integer, decimal, and rational arithmetic */
std::string i128_to_string(__int128 v);
std::string u128_to_string(unsigned __int128 v);
__int128 i128_abs(__int128 v);
__int128 i128_gcd(__int128 a, __int128 b);

struct ExactRat {
    __int128 num = 0;
    __int128 den = 1;

    ExactRat() = default;
    ExactRat(__int128 n, __int128 d = 1);

    static ExactRat parse(std::string_view s);
    bool operator==(const ExactRat &o) const { return num == o.num && den == o.den; }
    bool operator!=(const ExactRat &o) const { return !(*this == o); }
    bool operator<(const ExactRat &o) const { return num * o.den < o.num * den; }
    bool operator<=(const ExactRat &o) const { return num * o.den <= o.num * den; }
    bool operator>(const ExactRat &o) const { return o < *this; }
    bool operator>=(const ExactRat &o) const { return o <= *this; }
    ExactRat operator-() const { return ExactRat(-num, den); }
    ExactRat operator+(const ExactRat &o) const;
    ExactRat operator-(const ExactRat &o) const;
    ExactRat operator*(const ExactRat &o) const;
    ExactRat operator/(const ExactRat &o) const;
    ExactRat abs() const { return ExactRat(i128_abs(num), den); }
    std::string frac_string() const;
    std::string display_string() const; /* moc_temperature.display */
};

struct ExactDec {
    __int128 coeff = 0;
    int scale = 0; /* value = coeff * 10^(-scale), scale >= 0 */

    ExactDec() = default;
    ExactDec(__int128 c, int s) : coeff(c), scale(s) {}

    static ExactDec parse(std::string_view s);
    ExactRat to_rat() const;
    ExactDec add(const ExactDec &o) const;
    ExactDec sub(const ExactDec &o) const;
    ExactDec mul_int(int64_t k) const;
    ExactDec mul_nine_div_five() const;
    std::string to_string() const;
    std::string to_fixed_2() const;
    bool value_equals(const ExactDec &o) const { return to_rat() == o.to_rat(); }
};

/* String / UTF-8 utilities */
bool is_ascii_space(char c);
bool is_ascii_digit(char c);
bool is_ascii_alpha(char c);
bool is_ascii_alnum(char c);
bool is_ascii_hex(char c);
char ascii_tolower_char(char c);
std::string ascii_lower(std::string_view s);
std::string ascii_upper(std::string_view s);
std::string trim_ws(std::string_view s);
std::string rtrim_ws(std::string_view s);
std::string collapse_ws(std::string_view s);
std::string strip_chars(std::string_view s, std::string_view chars);
std::string rstrip_chars(std::string_view s, std::string_view chars);
std::string replace_all(std::string_view s, std::string_view from, std::string_view to);
std::vector<std::string> split_ws(std::string_view s);
std::string html_escape(std::string_view s);
std::string normalized_teacher(std::string_view txt);
bool contains_word_ci(std::string_view haystack, std::string_view word);
bool has_number_with_unit(std::string_view text, const ExactRat &value,
                          std::string_view unit_mode);
std::string utf8_prefix_chars(std::string_view s, size_t max_chars);

/* Civil date & timezone utilities */
struct CivilDate {
    int64_t year = 1970;
    int month = 1;
    int day = 1;
    std::string iso() const;
};

int64_t parse_iso_instant_tz(std::string_view iso); /* returns UTC epoch seconds; throws GuardError if naive/invalid */
CivilDate iana_local_date(int64_t epoch_sec, std::string_view iana_zone);
CivilDate civil_add_days(CivilDate d, int64_t delta);
std::string civil_weekday_name(CivilDate d);

/* Vision / OCR / Museum perception types and functions (implemented in grounded_vision.cpp) */
struct OcrLine {
    std::string text;
    int left = 0;
    int right = 0;
    int top = 0;
    int bottom = 0;
    double middle() const { return (static_cast<double>(left) + static_cast<double>(right)) / 2.0; }
};

struct OcrWordRow {
    OcrLine line;
    std::vector<OcrLine> words;
};

struct RgbImage {
    int width = 0;
    int height = 0;
    std::vector<uint8_t> rgb; /* width * height * 3 */
};

struct ImageInput {
    bool present = false;
    std::string path;
    bool has_inline_ocr = false;
    std::vector<OcrLine> inline_ocr;
    std::optional<json> quote;
    bool qualification = false;
    bool allow_direct = false;
};

ImageInput parse_image_json(const char *image_json);
std::vector<OcrLine> parse_ocr_lines_json(const json &j);
json ocr_lines_to_json(const std::vector<OcrLine> &lines);
std::vector<OcrWordRow> read_ocr_word_rows_cpp(const std::filesystem::path &image_path);
std::vector<OcrLine> read_ocr_cpp(const std::filesystem::path &image_path);
std::vector<OcrLine> read_ocr_from_input(const ImageInput &img);
RgbImage decode_png_rgb(const std::filesystem::path &image_path);

std::pair<ExactDec, ExactDec> oven_readout_cpp(const std::vector<OcrLine> &lines);
struct TunerReadout {
    std::string a_label;
    ExactDec a_val;
    std::string b_label;
    ExactDec b_val;
};
TunerReadout tuner_readouts_cpp(const std::vector<OcrLine> &lines);
struct SketchTab {
    std::string label;
    std::string heading;
    std::string body;
};
struct SketchTabs {
    std::string title;
    std::vector<SketchTab> tabs;
};
SketchTabs sketch_tabs_cpp(const std::vector<OcrLine> &lines);

bool right_arrow_cpp(const std::vector<std::pair<int, int>> &pixels);
std::vector<OcrLine> spatial_ocr_cpp(const std::vector<OcrWordRow> &rows,
                                     const RgbImage &picture,
                                     json &diagnostics_out);

/* Grounded Ops, Temperature, Linear Factor, Repeated Choices (implemented in grounded_ops.cpp) */
struct GroundedOpSig {
    const char *name;
    std::vector<const char *> inputs;
    const char *output;
    bool in_core_30;
};

const std::vector<GroundedOpSig> &all_grounded_ops();
const GroundedOpSig *find_grounded_op(std::string_view name, bool core_only = false);

constexpr const char *GROUNDED_SCHEMA = "anpm.grounded-dag.v1";
constexpr const char *CLARIFICATION_SCHEMA = "anpm.clarification-dag.v1";
constexpr const char *GROUNDED_POLICY = "grounded-typed-v1";
constexpr const char *CLARIFICATION_POLICY = "checked-clarification-v1";

std::optional<json> temperature_bind_cpp(std::string_view prompt);
ExactRat temperature_oracle_cpp(std::string_view source_unit, const ExactRat &x);
void temperature_check_teacher_cpp(std::string_view answer, const json &bindings,
                                   const ExactRat &expected);

std::optional<json> linear_factor_bind_cpp(std::string_view prompt);
json linear_factor_program_cpp(std::string_view divisor, std::string_view ordering);
std::string linear_factor_render_cpp(int64_t a, const std::string &x, int64_t b,
                                     int64_t g, int64_t left, int64_t right);

std::optional<json> repeated_choices_bind_cpp(std::string_view prompt);
json repeated_choices_graph_cpp();

std::optional<json> grounded_bind_cpp(std::string_view prompt, bool include_extensions = true);
std::optional<json> grounded_contract_cpp(const json &binding);
void grounded_validate_dag_cpp(const json &graph, const std::string &target,
                               bool allow_extended_38 = false);

struct EvalResult {
    json answer;
    json outputs;
    json trace;
    json contract;
    std::vector<OcrLine> last_ocr_lines;
    std::map<std::string, ExactRat> rat_outputs;
    std::map<std::string, ExactDec> dec_outputs;
    std::optional<std::pair<ExactDec, ExactDec>> oven_pair;
    std::optional<TunerReadout> tuner_pair;
    std::optional<SketchTabs> tabs_spec;
    std::optional<std::string> weekday_str;
};

EvalResult grounded_execute_cpp(const json &graph, const json &binding, const json &evidence,
                                std::optional<int> output_node = std::nullopt,
                                bool timed = false,
                                const ImageInput *img_override = nullptr);
EvalResult grounded_agreement_cpp(const json &binding, const json &graph,
                                  const json &evidence, std::string_view teacher_answer,
                                  const ImageInput *img_override = nullptr);
std::pair<std::optional<EvalResult>, std::string> grounded_try_serve_cpp(
    anpm_store *store, const json &binding, const json &evidence,
    const ImageInput *img_override = nullptr);

/* Clarification helpers (implemented in grounded_vision.cpp) */
struct ClarificationObs {
    std::string reason;
    std::string value;
    json contract() const;
};

std::optional<ClarificationObs> clarification_oven_observation(
    const std::optional<std::string> &target, bool has_image,
    const std::vector<OcrLine> *lines);
std::optional<ClarificationObs> clarification_percentage_observation(std::string_view prompt);
bool clarification_absent_image_reply(std::string_view answer);
json clarification_graph_for(std::string_view reason);
std::string clarification_render(std::string_view action, std::string_view value);

/* Oven Composition helpers (implemented in oven_scene.cpp) */
std::optional<std::string> oven_bind_cpp(std::string_view prompt);
json oven_contract_cpp();
struct OvenRef {
    json parent;
    std::string role;
    json child;
    std::string input_type;
    std::string output_type;
};
OvenRef oven_reference_cpp(std::string_view source);
std::map<std::string, std::string> oven_displayed_cpp(const std::vector<OcrLine> &lines);
int oven_unique_op_cpp(const json &graph, std::string_view name);
std::pair<int, int> oven_ports_cpp(const json &oven_graph, const json &temp_graph,
                                   std::string_view source);
struct OvenComposeOut {
    std::optional<std::string> answer;
    json trace;
    bool has_lines = false;
    std::vector<OcrLine> lines;
    std::string reason;
};
OvenComposeOut oven_compose_cpp(anpm_store *store, const std::filesystem::path &store_dir,
                                const ImageInput &img, std::string_view target,
                                bool qualification = false, bool allow_direct = false);

/* Scene Edit Intent / Memory / Bridge helpers (implemented in oven_scene.cpp) */
bool scene_is_edit_request_cpp(std::string_view prompt);

} // namespace anpm::grounded_detail
