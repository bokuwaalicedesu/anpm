#include "induced_internal.hpp"

#include <openssl/sha.h>

#include <algorithm>
#include <array>
#include <cctype>
#include <cerrno>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fcntl.h>
#include <fstream>
#include <limits>
#include <map>
#include <regex>
#include <set>
#include <sstream>
#include <sys/file.h>
#include <sys/stat.h>
#include <unistd.h>
#include <unordered_map>
#include <unordered_set>

namespace anpm::induced_detail {

namespace {

thread_local std::string g_induced_error;
thread_local int g_induced_errno = 0;

/* WordNet 3.0 container.n.01 hyponyms (571 sorted lowercase ASCII heads),
 * identical to scripts/data/wordnet-3-container-heads.txt. */
constexpr std::array<std::string_view, 571> kContainerHeads = {
    "aerosol", "airbrush", "airmailer", "alembic", "ambulance", "amphibian", "amphora",
    "ampoule", "ampul", "ampule", "ampulla", "angledozer", "applecart", "aquarium",
    "argyle", "argyll", "ashbin", "ashcan", "ashtray", "aspersorium", "atomiser",
    "atomizer", "attache", "audiocassette", "auto", "autoclave", "automobile",
    "backpack", "bag", "baggage", "bale", "bandbox", "bandwagon", "bank", "baptistery",
    "baptistry", "barouche", "barrel", "barrow", "basin", "basket", "bassinet", "bath",
    "bathtub", "beaker", "beanbag", "bedpan", "beehive", "bellarmine", "berlin",
    "bicycle", "bidet", "bier", "bike", "billfold", "bin", "birdbath", "bladder",
    "bloodmobile", "boat", "boiler", "boneshaker", "bookmobile", "bota", "bottle",
    "bowl", "box", "boxcar", "breadbasket", "breadbox", "briefcase", "brougham",
    "buckboard", "bucket", "buggy", "bulldozer", "bumper", "bundle", "bunk", "bunker",
    "bus", "butt", "cab", "caboose", "cabriolet", "caddy", "caisson", "calabash",
    "caldron", "camion", "camper", "can", "canister", "cannikin", "cannister", "canteen",
    "capsule", "car", "carafe", "caravan", "carboy", "cardcase", "caroche", "carpetbag",
    "carriage", "carrier", "carryall", "cart", "carton", "case", "cashbox", "cask",
    "casket", "casserole", "cassette", "cast", "caster", "castor", "cat", "catchall",
    "cauldron", "censer", "cesspit", "cesspool", "chaise", "chalice", "chamberpot",
    "chariot", "cheeseboard", "chest", "churn", "cistern", "clamshell", "clarence",
    "clutch", "coach", "coalbin", "coalhole", "cocotte", "coffeepot", "coffer", "coffin",
    "compact", "container", "convertible", "coquille", "corncrib", "coupe", "cradle",
    "crate", "creamer", "creel", "crewet", "crib", "crock", "crucible", "cruet",
    "cruiser", "cruse", "cup", "cupel", "cuspidor", "cycle", "cylinder", "cylix",
    "decanter", "deck", "deedbox", "demijohn", "demitasse", "digester", "dime", "diner",
    "dinkey", "dinky", "dipper", "dish", "dishpan", "dispenser", "dixie", "dogcart",
    "doodlebug", "dozer", "drawer", "dray", "droshky", "drosky", "drum", "duffel",
    "duffle", "dumpcart", "dumper", "dustbin", "dustcart", "dustpan", "electric",
    "empty", "engine", "envelope", "equipage", "etui", "ewer", "eyebath", "eyecup",
    "faggot", "fagot", "feedbag", "finisher", "firkin", "fishbowl", "flagon", "flask",
    "flat", "flatbed", "flatcar", "flowerpot", "flute", "fob", "font", "footbath",
    "footlocker", "forklift", "form", "frail", "gamebag", "garbage", "gasbag",
    "gasometer", "gharry", "gig", "glass", "goblet", "golfcart", "gondola", "gourd",
    "grapple", "greybeard", "grip", "gripsack", "gunnysack", "hack", "hackney", "hamper",
    "handbag", "handbasin", "handbasket", "handcar", "handcart", "hansom", "hardtop",
    "hatbox", "hatchback", "haversack", "heap", "hearse", "hipflask", "hive", "hod",
    "hogshead", "holdall", "hopper", "horsecar", "icetray", "imperial", "inhalator",
    "inhaler", "inkpot", "inkstand", "inkwell", "jalopy", "jamjar", "jampot", "jar",
    "jeep", "jeroboam", "jigger", "jinrikisha", "jorum", "jug", "keg", "kettle",
    "kibble", "kit", "kitbag", "knapsack", "kylix", "ladle", "landau", "landrover",
    "lavabo", "laver", "limber", "limo", "limousine", "litterbin", "loaner", "lockbox",
    "locker", "locket", "locomotive", "longbeard", "lorry", "lota", "luggage", "machine",
    "magnum", "mailbag", "mailbox", "mailer", "manger", "marmite", "matchbox", "matrix",
    "mazer", "measure", "milkwagon", "minibike", "minicab", "minicar", "minivan", "mold",
    "moneybag", "monocycle", "monstrance", "moped", "mortar", "motorbike", "motorcar",
    "motorcycle", "motortruck", "mould", "mug", "muller", "nebuchadnezzar", "nebuliser",
    "nebulizer", "nonsmoker", "nosebag", "notecase", "oilcan", "ordinary", "ossuary",
    "ostensorium", "overnighter", "oxcart", "pack", "package", "packet", "packsack",
    "pail", "paintball", "paintbox", "pan", "pannier", "pannikin", "pantechnicon",
    "panzer", "parcel", "pedicab", "perambulator", "percolator", "phaeton", "phial",
    "pickup", "pig", "pillbox", "pitcher", "pix", "planter", "plate", "playbox",
    "poacher", "pocket", "pocketbook", "pod", "poke", "pony", "ponycart", "porringer",
    "portfolio", "portmanteau", "postbag", "pot", "pottle", "potty", "pouch", "pram",
    "punnet", "purse", "pushcart", "pushchair", "pusher", "pyx", "pyxis", "quiver",
    "racer", "ragbag", "railcar", "ramekin", "ramequin", "receptacle", "register",
    "reliquary", "remise", "reservoir", "reticule", "retort", "ricksha", "rickshaw",
    "rig", "roadster", "rocker", "rucksack", "rummer", "runabout", "sachet", "sack",
    "saddlebag", "safe", "saloon", "saltcellar", "saltshaker", "salver", "samovar",
    "sandbag", "sandbox", "sarcophagus", "satchel", "sauceboat", "saucepot", "schoolbag",
    "schooner", "scoop", "scooter", "scrambler", "scuttle", "scyphus", "seabag", "sedan",
    "seidel", "semi", "shaker", "shay", "sheaf", "shoe", "shoebox", "shook", "showcase",
    "shunter", "sickbag", "sink", "sixpack", "skateboard", "skep", "skidder", "skin",
    "sleeper", "sleeve", "smoker", "snifter", "snowmobile", "snowplough", "snowplow",
    "snuffbox", "soapbox", "socket", "soupspoon", "spittoon", "spoon", "sporran",
    "spray", "sprayer", "stage", "stagecoach", "stanhope", "steeper", "stein",
    "steriliser", "sterilizer", "stockcar", "stockpot", "stoop", "stoup", "streetcar",
    "stroller", "strongbox", "subcompact", "suitcase", "sulky", "sump", "surrey", "swag",
    "tablespoon", "tandem", "tank", "tankard", "taxi", "taxicab", "teacart", "teacup",
    "teakettle", "teapot", "teaspoon", "technical", "tender", "thermos", "thimble",
    "thurible", "tidy", "till", "tin", "tinderbox", "tipper", "toby", "toolbox", "tote",
    "tourer", "tractor", "trailer", "tram", "tramcar", "transporter", "trap", "tray",
    "tricycle", "trike", "troika", "trolley", "trough", "truck", "trunk", "tub",
    "tumbler", "tumbrel", "tumbril", "tun", "tureen", "turntable", "unicycle", "urceole",
    "urn", "valise", "van", "vase", "vat", "velocipede", "vessel", "vial",
    "videocassette", "vitrine", "voider", "waggon", "wagon", "wain", "wallet",
    "washbasin", "washbowl", "washtub", "wastebasket", "wastebin", "waterskin",
    "weekender", "well", "wheel", "wheelbarrow", "wineglass", "wineskin", "workbag",
    "workbasket", "workbox", "wrecker",
};

std::string regex_escape(std::string_view s) {
    std::string out;
    out.reserve(s.size() * 2);
    for (char c : s) {
        switch (c) {
        case '\\': case '.': case '^': case '$': case '|': case '?': case '*':
        case '+': case '(': case ')': case '[': case ']': case '{': case '}':
            out.push_back('\\');
            out.push_back(c);
            break;
        default:
            out.push_back(c);
            break;
        }
    }
    return out;
}

void append_utf8(std::string &out, char32_t cp) {
    if (cp <= 0x7F) {
        out.push_back(static_cast<char>(cp));
    } else if (cp <= 0x7FF) {
        out.push_back(static_cast<char>(0xC0 | ((cp >> 6) & 0x1F)));
        out.push_back(static_cast<char>(0x80 | (cp & 0x3F)));
    } else if (cp <= 0xFFFF) {
        out.push_back(static_cast<char>(0xE0 | ((cp >> 12) & 0x0F)));
        out.push_back(static_cast<char>(0x80 | ((cp >> 6) & 0x3F)));
        out.push_back(static_cast<char>(0x80 | (cp & 0x3F)));
    } else {
        out.push_back(static_cast<char>(0xF0 | ((cp >> 18) & 0x07)));
        out.push_back(static_cast<char>(0x80 | ((cp >> 12) & 0x3F)));
        out.push_back(static_cast<char>(0x80 | ((cp >> 6) & 0x3F)));
        out.push_back(static_cast<char>(0x80 | (cp & 0x3F)));
    }
}

std::string format_money(int64_t cents) {
    int64_t dollars = cents / 100;
    int64_t rem = cents % 100;
    if (rem < 0) {
        rem += 100;
        dollars -= 1;
    }
    char buf[64];
    std::snprintf(buf, sizeof(buf), "$%lld.%02lld",
                  static_cast<long long>(dollars), static_cast<long long>(rem));
    return std::string(buf);
}

json make_defer(const std::string &reason) {
    return json{
        {"status", "deferred"},
        {"answer", nullptr},
        {"reason", reason},
        {"outputs", json::object()},
        {"pathways", json::array()},
        {"connections", json::array()},
        {"teacher_calls", 0},
    };
}

} // namespace

/* ---------- Error & allocation helpers ---------- */

void clear_error() {
    g_induced_error.clear();
    g_induced_errno = 0;
}

void set_error(const std::string &msg, int err) {
    g_induced_error = msg;
    g_induced_errno = err;
}

const char *last_error() { return g_induced_error.c_str(); }
int last_errno() { return g_induced_errno; }

char *dup_string(std::string_view s) {
    char *p = static_cast<char *>(std::malloc(s.size() + 1));
    if (!p) throw std::bad_alloc();
    if (!s.empty()) std::memcpy(p, s.data(), s.size());
    p[s.size()] = '\0';
    return p;
}

/* ---------- UTF-8 / Unicode helpers ---------- */

Utf8View::Utf8View(std::string_view s) : raw(s) {
    cps.reserve(s.size());
    byte_pos.reserve(s.size() + 1);
    size_t i = 0;
    while (i < s.size()) {
        byte_pos.push_back(i);
        unsigned char c = static_cast<unsigned char>(s[i]);
        char32_t cp = 0;
        size_t adv = 1;
        if (c < 0x80) {
            cp = c;
            adv = 1;
        } else if ((c & 0xE0) == 0xC0 && i + 1 < s.size()) {
            cp = ((c & 0x1F) << 6) | (static_cast<unsigned char>(s[i + 1]) & 0x3F);
            adv = 2;
        } else if ((c & 0xF0) == 0xE0 && i + 2 < s.size()) {
            cp = ((c & 0x0F) << 12) |
                 ((static_cast<unsigned char>(s[i + 1]) & 0x3F) << 6) |
                 (static_cast<unsigned char>(s[i + 2]) & 0x3F);
            adv = 3;
        } else if ((c & 0xF8) == 0xF0 && i + 3 < s.size()) {
            cp = ((c & 0x07) << 18) |
                 ((static_cast<unsigned char>(s[i + 1]) & 0x3F) << 12) |
                 ((static_cast<unsigned char>(s[i + 2]) & 0x3F) << 6) |
                 (static_cast<unsigned char>(s[i + 3]) & 0x3F);
            adv = 4;
        } else {
            cp = c;
            adv = 1;
        }
        cps.push_back(cp);
        i += adv;
    }
    byte_pos.push_back(s.size());
}

std::string Utf8View::slice(size_t cp_start, size_t cp_end) const {
    if (cp_start >= cps.size() || cp_start >= cp_end) return {};
    if (cp_end > cps.size()) cp_end = cps.size();
    return raw.substr(byte_pos[cp_start], byte_pos[cp_end] - byte_pos[cp_start]);
}

size_t Utf8View::byte_to_cp(size_t byte_idx) const {
    auto it = std::lower_bound(byte_pos.begin(), byte_pos.end(), byte_idx);
    if (it == byte_pos.end()) return cps.size();
    return static_cast<size_t>(it - byte_pos.begin());
}

size_t utf8_codepoints(std::string_view s) {
    size_t count = 0;
    for (unsigned char c : s) {
        if ((c & 0xC0) != 0x80) ++count;
    }
    return count;
}

bool is_ascii_str(std::string_view s) {
    for (unsigned char c : s) {
        if (c >= 0x80) return false;
    }
    return true;
}

bool is_unicode_digit_cp(char32_t cp) {
    return (cp >= U'0' && cp <= U'9');
}

bool is_unicode_alpha_cp(char32_t cp) {
    if ((cp >= U'A' && cp <= U'Z') || (cp >= U'a' && cp <= U'z')) return true;
    // Latin-1 Supplement letters
    if ((cp >= 0x00C0 && cp <= 0x00D6) || (cp >= 0x00D8 && cp <= 0x00F6) ||
        (cp >= 0x00F8 && cp <= 0x024F)) return true;
    // Greek, Cyrillic
    if ((cp >= 0x0370 && cp <= 0x03FF) || (cp >= 0x0400 && cp <= 0x04FF)) return true;
    return false;
}

bool is_unicode_word_cp(char32_t cp) {
    return cp == U'_' || is_unicode_digit_cp(cp) || is_unicode_alpha_cp(cp);
}

bool is_unicode_space_cp(char32_t cp) {
    return cp == U' ' || cp == U'\t' || cp == U'\n' || cp == U'\r' ||
           cp == U'\f' || cp == U'\v' || cp == 0x00A0 ||
           (cp >= 0x2000 && cp <= 0x200A) || cp == 0x202F || cp == 0x205F || cp == 0x3000;
}

bool is_unicode_printable_str(std::string_view s) {
    Utf8View v(s);
    for (char32_t cp : v.cps) {
        if (cp < 0x20 || (cp >= 0x7F && cp <= 0x9F) || (cp >= 0xD800 && cp <= 0xDFFF)) {
            return false;
        }
    }
    return true;
}

char32_t unicode_casefold_cp(char32_t cp) {
    if (cp >= U'A' && cp <= U'Z') return cp + 32;
    if ((cp >= 0x00C0 && cp <= 0x00D6) || (cp >= 0x00D8 && cp <= 0x00DE)) return cp + 32;
    if (cp >= 0x0391 && cp <= 0x03AB && cp != 0x03A2) return cp + 32;
    if (cp >= 0x0410 && cp <= 0x042F) return cp + 32;
    return cp;
}

std::string unicode_casefold(std::string_view s) {
    Utf8View v(s);
    std::string out;
    out.reserve(s.size());
    for (char32_t cp : v.cps) {
        if (cp == 0x00DF) {
            out += "ss";
        } else {
            append_utf8(out, unicode_casefold_cp(cp));
        }
    }
    return out;
}

std::string ascii_lower(std::string_view s) {
    std::string out;
    out.reserve(s.size());
    for (unsigned char c : s) {
        out.push_back(static_cast<char>((c >= 'A' && c <= 'Z') ? (c + 32) : c));
    }
    return out;
}

std::string collapse_ws(std::string_view s) {
    Utf8View v(s);
    std::string out;
    out.reserve(s.size());
    bool in_ws = true;
    for (size_t i = 0; i < v.len(); ++i) {
        if (is_unicode_space_cp(v.cps[i])) {
            if (!in_ws) {
                out.push_back(' ');
                in_ws = true;
            }
        } else {
            out.append(v.raw, v.byte_pos[i], v.byte_pos[i + 1] - v.byte_pos[i]);
            in_ws = false;
        }
    }
    if (!out.empty() && out.back() == ' ') out.pop_back();
    return out;
}

std::string trim_ws(std::string_view s) {
    Utf8View v(s);
    size_t a = 0;
    while (a < v.len() && is_unicode_space_cp(v.cps[a])) ++a;
    size_t b = v.len();
    while (b > a && is_unicode_space_cp(v.cps[b - 1])) --b;
    return v.slice(a, b);
}

bool has_non_space(std::string_view s) {
    return !trim_ws(s).empty();
}

/* ---------- 128-bit unsigned arithmetic ---------- */

u128 u128_pow(uint64_t base, uint64_t exp) {
    u128 result = 1;
    u128 b = base;
    uint64_t e = exp;
    while (e > 0) {
        if (e & 1ULL) result *= b;
        e >>= 1;
        if (e > 0) b *= b;
    }
    return result;
}

std::string u128_to_string(u128 v) {
    if (v == 0) return "0";
    std::string s;
    while (v > 0) {
        s.push_back(static_cast<char>('0' + static_cast<int>(v % 10)));
        v /= 10;
    }
    std::reverse(s.begin(), s.end());
    return s;
}

std::optional<u128> parse_u128(std::string_view s) {
    if (s.empty() || s.size() > 38) return std::nullopt;
    u128 v = 0;
    for (char c : s) {
        if (c < '0' || c > '9') return std::nullopt;
        v = v * 10 + static_cast<unsigned>(c - '0');
    }
    return v;
}

/* ---------- Hashing, hex & JSON helpers ---------- */

Digest sha256_bytes(const void *data, size_t len) {
    Digest d{};
    if (!SHA256(static_cast<const unsigned char *>(data), len, d.data()))
        throw std::runtime_error("SHA-256 failed");
    return d;
}

Digest sha256_sv(std::string_view sv) { return sha256_bytes(sv.data(), sv.size()); }

std::string to_hex(const uint8_t *data, size_t len) {
    static constexpr char kHex[] = "0123456789abcdef";
    std::string out;
    out.reserve(len * 2);
    for (size_t i = 0; i < len; ++i) {
        out.push_back(kHex[data[i] >> 4]);
        out.push_back(kHex[data[i] & 0x0f]);
    }
    return out;
}

std::string to_hex(const Digest &d) { return to_hex(d.data(), d.size()); }
std::string to_hex(const Bytes &b) { return to_hex(b.data(), b.size()); }

bool is_hex64(std::string_view s) {
    return s.size() == 64 && s.find_first_not_of("0123456789abcdef") == std::string_view::npos;
}

bool from_hex(std::string_view hex, Bytes &out) {
    if (hex.size() % 2 != 0) return false;
    out.clear();
    out.reserve(hex.size() / 2);
    auto nib = [](char c) -> int {
        if (c >= '0' && c <= '9') return c - '0';
        if (c >= 'a' && c <= 'f') return c - 'a' + 10;
        if (c >= 'A' && c <= 'F') return c - 'A' + 10;
        return -1;
    };
    for (size_t i = 0; i < hex.size(); i += 2) {
        int hi = nib(hex[i]);
        int lo = nib(hex[i + 1]);
        if (hi < 0 || lo < 0) return false;
        out.push_back(static_cast<uint8_t>((hi << 4) | lo));
    }
    return true;
}

void check_finite_json(const json &j) {
    if (j.is_number_float()) {
        double d = j.get<double>();
        if (!std::isfinite(d))
            throw std::invalid_argument("Out of range float values are not JSON compliant");
    } else if (j.is_array()) {
        for (const auto &v : j) check_finite_json(v);
    } else if (j.is_object()) {
        for (auto it = j.begin(); it != j.end(); ++it) check_finite_json(it.value());
    }
}

std::string canonical_json(const json &j) {
    check_finite_json(j);
    return j.dump(-1, ' ', true);
}

std::string json_digest(const json &j) { return to_hex(sha256_sv(canonical_json(j))); }

bool json_same(const json &a, const json &b) {
    return canonical_json(a) == canonical_json(b);
}

json strict_json_parse(std::string_view raw) {
    char *out = nullptr;
    if (anpm_http_strict_json(raw.data(), raw.size(), &out) != 1) {
        const char *msg = anpm_transport_last_error();
        throw std::invalid_argument(msg && *msg ? msg : "Invalid strict JSON");
    }
    std::string s(out);
    anpm_transport_free(out);
    return json::parse(s);
}

std::string py_json_escape(std::string_view s, bool ensure_ascii) {
    json j(s);
    return j.dump(-1, ' ', ensure_ascii);
}

std::string py_json_dumps(const json &j, bool /*sort_keys*/, bool ensure_ascii) {
    check_finite_json(j);
    if (j.is_null()) return "null";
    if (j.is_boolean()) return j.get<bool>() ? "true" : "false";
    if (j.is_number_integer()) return std::to_string(j.get<int64_t>());
    if (j.is_number_unsigned()) return std::to_string(j.get<uint64_t>());
    if (j.is_number_float()) return j.dump(-1, ' ', ensure_ascii);
    if (j.is_string()) return j.dump(-1, ' ', ensure_ascii);
    if (j.is_array()) {
        std::string out = "[";
        for (size_t i = 0; i < j.size(); ++i) {
            if (i) out += ", ";
            out += py_json_dumps(j[i], true, ensure_ascii);
        }
        out += "]";
        return out;
    }
    if (j.is_object()) {
        std::string out = "{";
        bool first = true;
        for (auto it = j.begin(); it != j.end(); ++it) {
            if (!first) out += ", ";
            first = false;
            out += py_json_escape(it.key(), ensure_ascii);
            out += ": ";
            out += py_json_dumps(it.value(), true, ensure_ascii);
        }
        out += "}";
        return out;
    }
    return j.dump(-1, ' ', ensure_ascii);
}

std::string py_json_dumps_ordered_obj(
    const std::vector<std::pair<std::string, json>> &fields, bool ensure_ascii) {
    std::string out = "{";
    for (size_t i = 0; i < fields.size(); ++i) {
        if (i) out += ", ";
        out += py_json_escape(fields[i].first, ensure_ascii);
        out += ": ";
        out += py_json_dumps(fields[i].second, false, ensure_ascii);
    }
    out += "}";
    return out;
}

std::string py_repr_str(std::string_view s) {
    bool has_single = s.find('\'') != std::string_view::npos;
    bool has_double = s.find('"') != std::string_view::npos;
    char quote = (has_single && !has_double) ? '"' : '\'';
    std::string out;
    out.reserve(s.size() + 2);
    out.push_back(quote);
    for (char c : s) {
        if (c == '\\') out += "\\\\";
        else if (c == quote) { out.push_back('\\'); out.push_back(quote); }
        else if (c == '\n') out += "\\n";
        else if (c == '\r') out += "\\r";
        else if (c == '\t') out += "\\t";
        else out.push_back(c);
    }
    out.push_back(quote);
    return out;
}

bool is_strict_int(const json &v) {
    return !v.is_boolean() && (v.is_number_integer() || v.is_number_unsigned());
}

bool is_strict_int64(const json &v, int64_t &out) {
    if (!is_strict_int(v)) return false;
    if (v.is_number_unsigned()) {
        uint64_t u = v.get<uint64_t>();
        if (u > static_cast<uint64_t>(std::numeric_limits<int64_t>::max())) return false;
        out = static_cast<int64_t>(u);
        return true;
    }
    out = v.get<int64_t>();
    return true;
}

/* ---------- Filesystem, locking & RAM guard ---------- */

fs::path expand_and_resolve(std::string_view raw) {
    std::string s(raw);
    if (!s.empty() && s[0] == '~' && (s.size() == 1 || s[1] == '/')) {
        const char *home = std::getenv("HOME");
        if (home && *home) {
            s = std::string(home) + s.substr(1);
        }
    }
    fs::path p(s);
    std::error_code ec;
    fs::path res = fs::weakly_canonical(p, ec);
    if (ec) res = fs::absolute(p, ec);
    return res;
}

void fsync_dir(const fs::path &dir) {
    int fd = ::open(dir.c_str(), O_RDONLY | O_DIRECTORY);
    if (fd < 0) return;
    ::fsync(fd);
    ::close(fd);
}

void ensure_dir_synced(const fs::path &p) {
    if (p.empty()) return;
    std::error_code ec;
    if (fs::is_directory(p, ec)) return;
    if (!fs::create_directories(p, ec) && ec) {
        throw OsError(ec.value(), "Failed to create directory: " + p.string());
    }
    fsync_dir(p.parent_path());
    fsync_dir(p);
}

void save_json_atomic(const fs::path &target, const json &obj) {
    ensure_dir_synced(target.parent_path());
    std::string payload = obj.dump(2) + "\n";
    std::string tmpl = (target.parent_path() / (".tmp-" + target.filename().string() + "-XXXXXX")).string();
    std::vector<char> buf(tmpl.begin(), tmpl.end());
    buf.push_back('\0');
    int fd = ::mkstemp(buf.data());
    if (fd < 0) throw OsError(errno, "Failed to create temp file for " + target.string());
    std::string tmp_path(buf.data());
    size_t written = 0;
    while (written < payload.size()) {
        ssize_t n = ::write(fd, payload.data() + written, payload.size() - written);
        if (n < 0) {
            if (errno == EINTR) continue;
            int e = errno;
            ::close(fd);
            ::unlink(tmp_path.c_str());
            throw OsError(e, "Failed to write temp file for " + target.string());
        }
        written += static_cast<size_t>(n);
    }
    if (::fsync(fd) != 0) {
        int e = errno;
        ::close(fd);
        ::unlink(tmp_path.c_str());
        throw OsError(e, "Failed to fsync temp file for " + target.string());
    }
    ::close(fd);
    if (::rename(tmp_path.c_str(), target.c_str()) != 0) {
        int e = errno;
        ::unlink(tmp_path.c_str());
        throw OsError(e, "Failed to rename temp file to " + target.string());
    }
    fsync_dir(target.parent_path());
}

json read_json_file(const fs::path &p) {
    std::ifstream in(p, std::ios::binary);
    if (!in) throw OsError(errno ? errno : ENOENT, "Failed to read file: " + p.string());
    std::ostringstream ss;
    ss << in.rdbuf();
    return json::parse(ss.str());
}

void check_ram_headroom(int floor_percent) {
    char *out = nullptr;
    int rc = anpm_ram_require_headroom(floor_percent, 1, &out);
    if (rc == 1) {
        if (out) anpm_store_free(out);
        return;
    }
    std::string msg = "Available RAM reached headroom floor";
    if (out) {
        try {
            json j = json::parse(out);
            if (j.is_object() && j.contains("message") && j["message"].is_string()) {
                msg = j["message"].get<std::string>();
            }
        } catch (...) {
            msg = out;
        }
        anpm_store_free(out);
    } else if (rc < 0) {
        const char *err = anpm_store_last_error();
        if (err && *err) msg = err;
    }
    throw std::runtime_error(msg);
}

FileLock::FileLock(const fs::path &lock_path) {
    ensure_dir_synced(lock_path.parent_path());
    fd = ::open(lock_path.c_str(), O_CREAT | O_WRONLY | O_APPEND, 0644);
    if (fd < 0) throw OsError(errno, "Failed to open lock file: " + lock_path.string());
    while (::flock(fd, LOCK_EX) != 0) {
        if (errno == EINTR) continue;
        int e = errno;
        ::close(fd);
        fd = -1;
        throw OsError(e, "Failed to lock file: " + lock_path.string());
    }
}

FileLock::~FileLock() {
    if (fd >= 0) {
        ::flock(fd, LOCK_UN);
        ::close(fd);
    }
}

StoreGuard::StoreGuard(const fs::path &store_dir, uint64_t budget_bytes) : dir(store_dir) {
    handle = anpm_store_open(store_dir.c_str(), budget_bytes, "always", 16, nullptr, nullptr);
    if (!handle) {
        int e = anpm_store_last_errno();
        const char *msg = anpm_store_last_error();
        if (e) throw OsError(e, msg && *msg ? msg : "Failed to open store");
        throw std::runtime_error(msg && *msg ? msg : "Failed to open store");
    }
}

StoreGuard::~StoreGuard() {
    if (handle) anpm_store_close(handle);
}

/* ---------- Store / claims / goods / transport wrappers ---------- */

std::string contract_id_cpp(const json &contract) {
    char hex[65] = {};
    std::string raw = canonical_json(contract);
    if (anpm_contract_id(raw.c_str(), hex) != 1) {
        const char *msg = anpm_store_last_error();
        throw std::invalid_argument(msg && *msg ? msg : "contract_id failed");
    }
    return std::string(hex);
}

std::optional<json> store_lookup_cpp(anpm_store *store, const json &contract) {
    char *out = nullptr;
    int rc = anpm_store_lookup(store, canonical_json(contract).c_str(), &out);
    if (rc < 0) {
        int e = anpm_store_last_errno();
        const char *msg = anpm_store_last_error();
        if (e) throw OsError(e, msg ? msg : "store lookup failed");
        throw std::runtime_error(msg ? msg : "store lookup failed");
    }
    if (rc == 0 || !out) return std::nullopt;
    std::string s(out);
    anpm_store_free(out);
    return json::parse(s);
}

std::optional<json> store_lookup_execution_cpp(anpm_store *store, const json &contract) {
    char *out = nullptr;
    int rc = anpm_store_lookup_execution(store, canonical_json(contract).c_str(), &out);
    if (rc < 0) {
        int e = anpm_store_last_errno();
        const char *msg = anpm_store_last_error();
        if (e) throw OsError(e, msg ? msg : "store lookup_execution failed");
        throw std::runtime_error(msg ? msg : "store lookup_execution failed");
    }
    if (rc == 0 || !out) return std::nullopt;
    std::string s(out);
    anpm_store_free(out);
    return json::parse(s);
}

std::optional<json> store_lookup_execution_id_cpp(anpm_store *store, const std::string &hex_id) {
    char *out = nullptr;
    int rc = anpm_store_lookup_execution_id(store, hex_id.c_str(), &out);
    if (rc < 0) {
        int e = anpm_store_last_errno();
        const char *msg = anpm_store_last_error();
        if (e) throw OsError(e, msg ? msg : "store lookup_execution_id failed");
        throw std::runtime_error(msg ? msg : "store lookup_execution_id failed");
    }
    if (rc == 0 || !out) return std::nullopt;
    std::string s(out);
    anpm_store_free(out);
    return json::parse(s);
}

json store_admit_cpp(anpm_store *store, const json &contract, const json &program,
                     const json &evidence, const json *graph) {
    char *out = nullptr;
    std::string c = canonical_json(contract);
    std::string p = canonical_json(program);
    std::string ev = canonical_json(evidence);
    std::string g_str;
    const char *g_ptr = nullptr;
    if (graph) {
        g_str = canonical_json(*graph);
        g_ptr = g_str.c_str();
    }
    int rc = anpm_store_admit(store, c.c_str(), p.c_str(), ev.c_str(), g_ptr, &out);
    if (rc != 1) {
        int e = anpm_store_last_errno();
        const char *msg = anpm_store_last_error();
        if (e) throw OsError(e, msg ? msg : "store admit failed");
        throw std::runtime_error(msg ? msg : "store admit failed");
    }
    json res = json::object();
    if (out) {
        res = json::parse(out);
        anpm_store_free(out);
    }
    return res;
}

void store_flush_cpp(anpm_store *store, const json &contract) {
    std::string c = canonical_json(contract);
    int flushed = 0;
    if (anpm_store_flush(store, c.c_str(), &flushed) != 1) {
        int e = anpm_store_last_errno();
        const char *msg = anpm_store_last_error();
        if (e) throw OsError(e, msg ? msg : "store flush failed");
        throw std::runtime_error(msg ? msg : "store flush failed");
    }
}

void link_remember_cpp(const fs::path &store_dir, const json &parent_contract,
                       const std::string &role, const json &target_contract,
                       const std::string &input_type, const std::string &output_type) {
    char *out = nullptr;
    int rc = anpm_link_remember(store_dir.c_str(), canonical_json(parent_contract).c_str(),
                                role.c_str(), canonical_json(target_contract).c_str(),
                                input_type.c_str(), output_type.c_str(),
                                nullptr, nullptr, nullptr, &out);
    if (out) anpm_store_free(out);
    if (rc != 1) {
        int e = anpm_store_last_errno();
        const char *msg = anpm_store_last_error();
        if (e) throw OsError(e, msg ? msg : "link remember failed");
        throw std::runtime_error(msg ? msg : "link remember failed");
    }
}

std::pair<std::string, fs::path> claims_where_cpp(const fs::path &store_dir,
                                                  const std::string &domain,
                                                  const std::string &relation) {
    char *cid = nullptr;
    char *dir = nullptr;
    if (anpm_claims_where(store_dir.c_str(), domain.c_str(), relation.c_str(), &cid, &dir) != 1) {
        int e = anpm_claims_last_errno();
        const char *msg = anpm_claims_last_error();
        if (e) throw OsError(e, msg ? msg : "claims_where failed");
        throw std::invalid_argument(msg ? msg : "claims_where failed");
    }
    std::string s_cid(cid ? cid : "");
    fs::path p_dir(dir ? dir : "");
    if (cid) anpm_claims_free(cid);
    if (dir) anpm_claims_free(dir);
    return {s_cid, p_dir};
}

json claims_status_cpp(const fs::path &store_dir, const std::string &domain,
                       const std::string &relation, const std::string &source_id) {
    char *out = nullptr;
    if (anpm_claims_status(store_dir.c_str(), domain.c_str(), relation.c_str(),
                           source_id.c_str(), &out) != 1) {
        int e = anpm_claims_last_errno();
        const char *msg = anpm_claims_last_error();
        if (e) throw OsError(e, msg ? msg : "claims_status failed");
        throw std::invalid_argument(msg ? msg : "claims_status failed");
    }
    std::string s(out);
    anpm_claims_free(out);
    return json::parse(s);
}

json claims_record_trial_cpp(const fs::path &store_dir, const json &trial) {
    char *out = nullptr;
    if (anpm_claims_record_trial(store_dir.c_str(), canonical_json(trial).c_str(), &out) != 1) {
        int e = anpm_claims_last_errno();
        const char *msg = anpm_claims_last_error();
        if (e) throw OsError(e, msg ? msg : "claims_record_trial failed");
        throw std::invalid_argument(msg ? msg : "claims_record_trial failed");
    }
    std::string s(out);
    anpm_claims_free(out);
    return json::parse(s);
}

std::optional<LoadedGoodsComponent> load_goods_component(const fs::path &store_dir,
                                                         anpm_store *store,
                                                         const std::string &kind) {
    json ctx;
    uint32_t out_count = 0;
    if (kind == "math") {
        ctx = json{{"domain", "basic_math"}, {"operation", "extend_units"}, {"policy", "typed-component-v1"}};
        out_count = 1;
    } else if (kind == "economics") {
        ctx = json{{"domain", "basic_economics"}, {"operation", "exclusive_transaction_levy"}, {"policy", "typed-component-v1"}};
        out_count = 2;
    } else if (kind == "python") {
        ctx = json{{"domain", "python_coding"}, {"operation", "positional_integer_cli"}, {"policy", "typed-component-v1"}};
    } else {
        return std::nullopt;
    }
    std::string key = json_digest(ctx);
    auto record = store_lookup_execution_id_cpp(store, key);
    if (!record.has_value()) return std::nullopt;
    if (!record->contains("program") || !(*record)["program"].is_array() ||
        (*record)["program"].size() != 2 || !(*record)["program"][0].is_string() ||
        !(*record)["program"][1].is_string()) {
        throw std::invalid_argument("Invalid component checkpoint");
    }
    std::string source = (*record)["program"][0].get<std::string>();
    std::string code_hex = (*record)["program"][1].get<std::string>();
    json status = claims_status_cpp(store_dir, "goods_app_component", key, source);
    if (!status.value("active", false)) return std::nullopt;
    Bytes blob;
    if (!from_hex(code_hex, blob))
        throw std::invalid_argument("Invalid component checkpoint");
    json receipt = {
        {"root", kind},
        {"graph_id", key},
        {"claim_id", status.at("claim_id")},
        {"source_id", source},
    };
    if (out_count > 0) {
        char *ir_raw = nullptr;
        if (anpm_goods_decode_integer(blob.data(), blob.size(), out_count, &ir_raw) != 1) {
            const char *msg = anpm_store_last_error();
            throw std::invalid_argument(msg && *msg ? msg : "decode_integer failed");
        }
        std::string ir_s(ir_raw);
        anpm_store_free(ir_raw);
        json ir = json::parse(ir_s);
        receipt["arithmetic_sharing"] = json{
            {"code_bytes", blob.size()},
            {"operations", ir.at("operations")},
            {"references", ir.at("references")},
        };
    }
    return LoadedGoodsComponent{std::move(blob), std::move(receipt)};
}

std::vector<int64_t> eval_goods_integer(const Bytes &blob, int64_t a0, int64_t a1,
                                        uint32_t output_count) {
    char *raw = nullptr;
    if (anpm_goods_eval_integer(blob.data(), blob.size(), a0, a1, output_count, &raw) != 1) {
        const char *msg = anpm_store_last_error();
        throw std::invalid_argument(msg && *msg ? msg : "eval_integer failed");
    }
    std::string s(raw);
    anpm_store_free(raw);
    json arr = json::parse(s);
    if (!arr.is_array() || arr.size() != output_count)
        throw std::invalid_argument("Unexpected integer evaluation output count");
    std::vector<int64_t> out;
    out.reserve(output_count);
    for (const auto &el : arr) {
        if (el.is_number_integer()) out.push_back(el.get<int64_t>());
        else if (el.is_string()) out.push_back(std::stoll(el.get_ref<const std::string &>()));
        else throw std::invalid_argument("Unexpected non-integer evaluation result");
    }
    return out;
}

json teacher_configuration_cpp() {
    char *out = nullptr;
    if (anpm_teacher_configuration(&out) != 1) {
        const char *msg = anpm_transport_last_error();
        throw std::invalid_argument(msg && *msg ? msg : "Failed to read teacher configuration");
    }
    std::string s(out);
    anpm_transport_free(out);
    return json::parse(s);
}

bool teacher_valid_meter_cpp(const json &receipt) {
    int rc = anpm_teacher_valid_meter(receipt.dump().c_str());
    return rc == 1;
}

void teacher_validate_structured_cpp(const json &value, const json &schema) {
    int rc = anpm_teacher_validate_structured(value.dump().c_str(), schema.dump().c_str());
    if (rc != 1) {
        const char *msg = anpm_transport_last_error();
        throw std::invalid_argument(msg && *msg ? msg : "Structured teacher output failed schema validation");
    }
}

json call_teacher_cpp(const json &messages, const json *schema, int max_tokens,
                      anpm_induced_teacher_cb cb, void *ctx) {
    if (cb) {
        std::string msg_s = messages.dump();
        std::string sch_s = schema ? schema->dump() : std::string();
        char *out = nullptr;
        int rc = cb(msg_s.c_str(), schema ? sch_s.c_str() : nullptr, max_tokens, ctx, &out);
        if (rc == -2) {
            json inc = json::object();
            if (out) {
                try { inc = json::parse(out); } catch (...) {}
                std::free(out);
            }
            throw IncompleteProbeError("Teacher response was incomplete", std::move(inc));
        }
        if (rc != 1 || !out) {
            std::string err = "Teacher callback failed";
            if (out) {
                err = out;
                std::free(out);
            }
            throw std::invalid_argument(err);
        }
        std::string res_s(out);
        std::free(out);
        return json::parse(res_s);
    }
    json req = {
        {"messages", messages},
        {"max_tokens", max_tokens},
        {"require_messages", true},
    };
    if (schema) req["response_schema"] = *schema;
    char *resp_out = nullptr;
    char *inc_out = nullptr;
    int rc = anpm_teacher_complete(req.dump().c_str(), nullptr, nullptr, &resp_out, &inc_out);
    if (rc == -2) {
        json inc = json::object();
        if (inc_out) {
            try { inc = json::parse(inc_out); } catch (...) {}
            anpm_transport_free(inc_out);
        }
        if (resp_out) anpm_transport_free(resp_out);
        const char *msg = anpm_transport_last_error();
        throw IncompleteProbeError(msg && *msg ? msg : "Incomplete structured response", std::move(inc));
    }
    if (inc_out) anpm_transport_free(inc_out);
    if (rc != 1 || !resp_out) {
        if (resp_out) anpm_transport_free(resp_out);
        const char *msg = anpm_transport_last_error();
        throw std::invalid_argument(msg && *msg ? msg : "Teacher completion failed");
    }
    std::string s(resp_out);
    anpm_transport_free(resp_out);
    return json::parse(s);
}

/* ============================================================================
 * 1. moc_induced_program.py
 * ============================================================================ */

namespace {

constexpr uint8_t kProgVersion = 0x10;
constexpr uint8_t kOpIdentity = 0;
constexpr uint8_t kOpConstant = 1;
constexpr uint8_t kOpAffine = 2;
constexpr uint8_t kOpFloor = 3;
constexpr uint8_t kOpCeil = 4;
constexpr uint8_t kHasOffset = 8;
constexpr std::array<const char *, 5> kOpNames = {
    "identity", "constant", "affine", "floor_divide", "ceil_divide"
};

bool is_prog_value(int64_t v) { return v >= 0 && v <= kProgramLimit; }

void check_prog_domain(int64_t minimum, int64_t maximum) {
    if (!is_prog_value(minimum) || !is_prog_value(maximum) ||
        maximum < minimum ||
        maximum - minimum + 1 < 5 || maximum - minimum + 1 > kProgramMaxDomain) {
        throw InductionError("Expected a domain of 5..4096 consecutive unsigned 31-bit integers");
    }
}

void append_varuint(Bytes &out, uint64_t value) {
    while (value >= 128) {
        out.push_back(static_cast<uint8_t>((value & 127) | 128));
        value >>= 7;
    }
    out.push_back(static_cast<uint8_t>(value));
}

uint64_t zigzag_enc(int64_t v) {
    return v >= 0 ? static_cast<uint64_t>(v) * 2ULL
                  : static_cast<uint64_t>(-v) * 2ULL - 1ULL;
}

int64_t zigzag_dec(uint64_t v) {
    return (v & 1ULL) ? -static_cast<int64_t>(v / 2ULL) - 1
                      : static_cast<int64_t>(v / 2ULL);
}

std::pair<uint64_t, size_t> read_varuint(const Bytes &data, size_t pos) {
    uint64_t value = 0;
    for (unsigned shift = 0; shift < 35; shift += 7) {
        if (pos == data.size()) break;
        uint8_t octet = data[pos++];
        value |= static_cast<uint64_t>(octet & 127U) << shift;
        if (!(octet & 128U)) {
            if ((shift && !octet) || value > 2ULL * static_cast<uint64_t>(kProgramLimit))
                break;
            return {value, pos};
        }
    }
    throw InductionError("Truncated or noncanonical integer in induced program");
}

struct ProgRule {
    uint8_t operation = kOpAffine;
    int64_t factor = 0;
    int64_t offset = 0;

    bool operator==(const ProgRule &) const = default;

    int64_t apply(int64_t x) const {
        if (operation == kOpFloor) return x / factor + offset;
        if (operation == kOpCeil) return (x + factor - 1) / factor + offset;
        return x * factor + offset;
    }

    Bytes pack(int64_t low, int64_t high) const {
        uint8_t op = operation;
        if (op == kOpAffine && factor == 0) op = kOpConstant;
        else if (op == kOpAffine && factor == 1 && offset == 0) op = kOpIdentity;
        bool shift = (op == kOpAffine || op == kOpFloor || op == kOpCeil) && offset != 0;
        Bytes encoded;
        encoded.push_back(static_cast<uint8_t>(kProgVersion | op | (shift ? kHasOffset : 0)));
        append_varuint(encoded, static_cast<uint64_t>(low));
        append_varuint(encoded, static_cast<uint64_t>(high - low));
        if (op == kOpConstant) {
            append_varuint(encoded, static_cast<uint64_t>(offset));
        } else if (op != kOpIdentity) {
            append_varuint(encoded, op == kOpAffine ? zigzag_enc(factor)
                                                    : static_cast<uint64_t>(factor));
            if (shift) append_varuint(encoded, zigzag_enc(offset));
        }
        return encoded;
    }
};

struct DecodedProg {
    uint8_t opcode = 0;
    int64_t low = 0;
    int64_t high = 0;
    ProgRule rule;
};

DecodedProg decode_prog(const Bytes &data) {
    if (data.size() < 3 || data.size() > 18)
        throw InductionError("An induced program must be between 3 and 18 packed bytes");
    if ((data[0] >> 4) != 1)
        throw InductionError("Unsupported or damaged induced program");
    uint8_t opcode = data[0] & 7U;
    bool shifted = (data[0] & kHasOffset) != 0;
    auto [low_u, pos1] = read_varuint(data, 1);
    auto [span_u, pos] = read_varuint(data, pos1);
    if (low_u > static_cast<uint64_t>(kProgramLimit) ||
        span_u > static_cast<uint64_t>(kProgramLimit)) {
        throw InductionError("Expected a domain of 5..4096 consecutive unsigned 31-bit integers");
    }
    int64_t low = static_cast<int64_t>(low_u);
    int64_t high = low + static_cast<int64_t>(span_u);
    check_prog_domain(low, high);

    ProgRule rule;
    if (opcode == kOpIdentity) {
        rule = {kOpAffine, 1, 0};
    } else if (opcode == kOpConstant) {
        auto [val_u, next_pos] = read_varuint(data, pos);
        pos = next_pos;
        rule = {kOpAffine, 0, static_cast<int64_t>(val_u)};
    } else if (opcode == kOpAffine || opcode == kOpFloor || opcode == kOpCeil) {
        auto [fac_u, next_pos] = read_varuint(data, pos);
        pos = next_pos;
        int64_t factor = 0;
        if (opcode == kOpAffine) {
            factor = zigzag_dec(fac_u);
            if (factor < -kProgramMaxParam || factor > kProgramMaxParam)
                throw InductionError("Invalid multiplier in induced program");
        } else {
            if (fac_u < 2 || fac_u > static_cast<uint64_t>(kProgramMaxParam))
                throw InductionError("Invalid divisor in induced program");
            factor = static_cast<int64_t>(fac_u);
        }
        int64_t offset = 0;
        if (shifted) {
            auto [raw_u, off_pos] = read_varuint(data, pos);
            pos = off_pos;
            offset = zigzag_dec(raw_u);
        }
        rule = {opcode, factor, offset};
    } else {
        throw InductionError("Unknown induced opcode");
    }

    if (pos != data.size() || !is_prog_value(rule.apply(low)) ||
        !is_prog_value(rule.apply(high)) || rule.pack(low, high) != data) {
        throw InductionError("Noncanonical or out-of-range induced program");
    }
    return DecodedProg{opcode, low, high, rule};
}

std::map<int64_t, int64_t> parse_samples(const json &pairs, int64_t minimum, int64_t maximum,
                                         const json &stats) {
    if (!pairs.is_array())
        throw InductionError("Expected a collection of integer observation pairs", stats);
    std::map<int64_t, int64_t> rows;
    for (const auto &pair : pairs) {
        const json *jx = nullptr;
        const json *jy = nullptr;
        if (pair.is_object() && pair.size() == 2 && pair.contains("input") && pair.contains("output")) {
            jx = &pair["input"];
            jy = &pair["output"];
        } else if (pair.is_array() && pair.size() == 2) {
            jx = &pair[0];
            jy = &pair[1];
        } else {
            throw InductionError("Expected an integer input and output for each example", stats);
        }
        int64_t x = 0, y = 0;
        if (!is_strict_int64(*jx, x) || !is_strict_int64(*jy, y) ||
            !is_prog_value(x) || x < minimum || x > maximum || !is_prog_value(y)) {
            throw InductionError("Invalid observation or input outside the declared domain", stats);
        }
        if (rows.count(x))
            throw InductionError("Repeated observation input", stats);
        if (rows.size() == kProgramMaxSamples)
            throw InductionError("Too many observations", stats);
        rows.emplace(x, y);
    }
    return rows;
}

} // namespace

json describe_program_cpp(const Bytes &program) {
    auto d = decode_prog(program);
    return json{
        {"operation", kOpNames[d.opcode]},
        {"minimum", d.low},
        {"maximum", d.high},
        {"factor", d.rule.factor},
        {"offset", d.rule.offset},
    };
}

int64_t evaluate_program_cpp(const Bytes &program, int64_t value) {
    auto d = decode_prog(program);
    if (!is_prog_value(value) || value < d.low || value > d.high)
        throw InductionError("Input outside the verified integer domain");
    return d.rule.apply(value);
}

std::pair<Bytes, json> synthesize_program_cpp(const json &demonstrations,
                                              const json &challenges,
                                              int64_t minimum, int64_t maximum) {
    check_prog_domain(minimum, maximum);
    json stats = {
        {"domain_points", maximum - minimum + 1},
        {"candidate_count", 0},
        {"in_range_candidates", 0},
        {"demo_survivors", 0},
        {"challenge_survivors", 0},
    };
    auto training = parse_samples(demonstrations, minimum, maximum, stats);
    stats["demonstrations"] = training.size();
    if (training.size() < 3)
        throw InductionError("At least three distinct demonstrations are required", stats);

    auto [x0, y0] = *training.begin();
    std::vector<std::pair<Bytes, ProgRule>> fits;
    auto try_rule = [&](uint8_t op, int64_t factor) {
        ProgRule base{op, factor, 0};
        int64_t offset = y0 - base.apply(x0);
        if (std::abs(offset) > kProgramLimit) return;
        ProgRule rule{op, factor, offset};
        stats["candidate_count"] = stats["candidate_count"].get<int64_t>() + 1;
        if (!is_prog_value(rule.apply(minimum)) || !is_prog_value(rule.apply(maximum))) return;
        stats["in_range_candidates"] = stats["in_range_candidates"].get<int64_t>() + 1;
        for (const auto &[arg, val] : training) {
            if (rule.apply(arg) != val) return;
        }
        fits.emplace_back(rule.pack(minimum, maximum), rule);
    };
    for (int64_t f = -kProgramMaxParam; f <= kProgramMaxParam; ++f) try_rule(kOpAffine, f);
    for (int64_t f = 2; f <= kProgramMaxParam; ++f) try_rule(kOpFloor, f);
    for (int64_t f = 2; f <= kProgramMaxParam; ++f) try_rule(kOpCeil, f);

    stats["demo_survivors"] = fits.size();
    if (fits.empty())
        throw InductionError("No bounded integer rule fits the demonstrations", stats);

    std::sort(fits.begin(), fits.end(), [](const auto &a, const auto &b) {
        if (a.first.size() != b.first.size()) return a.first.size() < b.first.size();
        return a.first < b.first;
    });
    Bytes program = fits[0].first;
    ProgRule chosen = fits[0].second;
    stats["demo_candidate"] = describe_program_cpp(program);

    auto evidence = parse_samples(challenges, minimum, maximum, stats);
    stats["challenges"] = evidence.size();
    bool overlaps = false;
    for (const auto &[k, _] : evidence) {
        if (training.count(k)) { overlaps = true; break; }
    }
    if (evidence.size() < 2 || overlaps)
        throw InductionError("At least two disjoint fresh challenges are required", stats);

    int64_t first = std::min(training.begin()->first, evidence.begin()->first);
    int64_t last = std::max(training.rbegin()->first, evidence.rbegin()->first);
    if (2 * (last - first) < maximum - minimum ||
        !(2 * first < minimum + maximum && minimum + maximum < 2 * last)) {
        throw InductionError(
            "Examples must span half the interval and cover both sides of its midpoint", stats);
    }

    std::vector<ProgRule> survivors;
    for (const auto &[_, rule] : fits) {
        bool ok = true;
        for (const auto &[arg, val] : evidence) {
            if (rule.apply(arg) != val) { ok = false; break; }
        }
        if (ok) survivors.push_back(rule);
    }
    stats["challenge_survivors"] = survivors.size();
    if (std::find(survivors.begin(), survivors.end(), chosen) == survivors.end())
        throw InductionError("Independent challenges refuted the frozen demonstration candidate", stats);

    for (const auto &other : survivors) {
        if (other == chosen) continue;
        for (int64_t arg = minimum; arg <= maximum; ++arg) {
            if (chosen.apply(arg) != other.apply(arg)) {
                stats["disagreement_input"] = arg;
                throw InductionError("Surviving rules disagree inside the declared domain", stats);
            }
        }
    }
    stats["program_bytes"] = program.size();
    return {std::move(program), std::move(stats)};
}

Bytes parse_program_arg(std::string_view program_json) {
    Bytes out;
    auto from_json_val = [&](const json &j) -> bool {
        if (j.is_string()) {
            return from_hex(j.get_ref<const std::string &>(), out);
        }
        if (j.is_array()) {
            if (j.size() == 2 && j[0].is_string() && j[1].is_string()) {
                return from_hex(j[1].get_ref<const std::string &>(), out);
            }
            out.clear();
            for (const auto &el : j) {
                int64_t b = 0;
                if (!is_strict_int64(el, b) || b < 0 || b > 255) return false;
                out.push_back(static_cast<uint8_t>(b));
            }
            return true;
        }
        if (j.is_object()) {
            for (const char *k : {"program_hex", "program", "bytes"}) {
                if (j.contains(k)) {
                    const auto &v = j[k];
                    if (v.is_string()) return from_hex(v.get_ref<const std::string &>(), out);
                    if (v.is_array()) {
                        if (v.size() == 2 && v[0].is_string() && v[1].is_string())
                            return from_hex(v[1].get_ref<const std::string &>(), out);
                        out.clear();
                        for (const auto &el : v) {
                            int64_t b = 0;
                            if (!is_strict_int64(el, b) || b < 0 || b > 255) return false;
                            out.push_back(static_cast<uint8_t>(b));
                        }
                        return true;
                    }
                }
            }
        }
        return false;
    };

    try {
        json j = json::parse(program_json);
        if (from_json_val(j)) return out;
    } catch (...) {
        if (from_hex(trim_ws(program_json), out)) return out;
    }
    throw InductionError("An induced program must be between 3 and 18 packed bytes");
}

/* ============================================================================
 * 2. moc_induced_scope.py
 * ============================================================================ */

bool is_container_head(std::string_view lower_word) {
    return std::binary_search(kContainerHeads.begin(), kContainerHeads.end(), lower_word);
}

namespace {

bool is_sentence_end_cp(char32_t cp) {
    return cp == U'.' || cp == U'!' || cp == U'?' || cp == U';' || cp == U'\n';
}

bool has_unsupported_scope(std::string_view lesson) {
    static const std::regex kUnsupportedWords(
        R"(\b(?:no|not|never|without|excluding|exclude[ds]?|minus|negative|deduct(?:ed|s)?|)"
        R"(subtract(?:ed|s)?|remov(?:e|ed|es|al)|take[sn]? away|withhold[s]?|withheld|fewer|)"
        R"(leav(?:e|es|ing) out|skip(?:s|ped)?|los(?:e|es|t)|with the exception of|may|might|)"
        R"(less|shortage|instead|unless|except(?:ion)?s?|if|depending|sometimes|occasionally|)"
        R"(up to|at (?:most|least)|only when|first|every other|alternat(?:e|ing)|whichever|or else)\b)",
        std::regex::ECMAScript | std::regex::icase);
    std::string s(lesson);
    if (std::regex_search(s, kUnsupportedWords)) return true;

    // [−–+\-]\s*\d | (?<!\w)[−–+\-]\s*(?=\w)
    Utf8View v(lesson);
    for (size_t i = 0; i < v.len(); ++i) {
        char32_t c = v.cps[i];
        if (c == 0x2212 || c == 0x2013 || c == U'+' || c == U'-') {
            size_t j = i + 1;
            while (j < v.len() && is_unicode_space_cp(v.cps[j])) ++j;
            if (j < v.len() && is_unicode_digit_cp(v.cps[j])) return true;
            bool prev_word = (i > 0 && is_unicode_word_cp(v.cps[i - 1]));
            if (!prev_word && j < v.len() && is_unicode_word_cp(v.cps[j])) return true;
        }
    }
    return false;
}

std::pair<size_t, size_t> locate_quote_bytes(const std::string &text, std::string_view quote) {
    size_t qlen = utf8_codepoints(quote);
    if (qlen < 1 || qlen > 512)
        throw std::invalid_argument("A count role needs a short exact quotation");
    Utf8View tv(text);
    Utf8View qv(quote);
    for (char32_t c : qv.cps) {
        if (is_sentence_end_cp(c))
            throw std::invalid_argument("A count quotation must occur once within a single clause");
    }
    std::vector<std::pair<size_t, size_t>> matches;
    size_t pos = 0;
    while (pos + quote.size() <= text.size()) {
        size_t found = text.find(quote, pos);
        if (found == std::string::npos) break;
        size_t cp_start = tv.byte_to_cp(found);
        size_t cp_end = tv.byte_to_cp(found + quote.size());
        bool left_bad = (cp_start > 0 && (is_unicode_word_cp(tv.cps[cp_start - 1]) || tv.cps[cp_start - 1] == U'-'));
        bool right_bad = (cp_end < tv.len() && (is_unicode_word_cp(tv.cps[cp_end]) || tv.cps[cp_end] == U'-'));
        if (!left_bad && !right_bad) {
            matches.emplace_back(found, found + quote.size());
        }
        pos = found + 1;
    }
    if (matches.size() != 1)
        throw std::invalid_argument("A count quotation must occur once within a single clause");
    return matches[0];
}

std::pair<size_t, size_t> sentence_bounds_bytes(const std::string &text, std::pair<size_t, size_t> span) {
    size_t left = 0;
    for (size_t i = 0; i < span.first; ++i) {
        char c = text[i];
        if (c == '.' || c == '!' || c == '?' || c == ';' || c == '\n') left = i + 1;
    }
    size_t right = text.size();
    for (size_t i = span.second; i < text.size(); ++i) {
        char c = text[i];
        if (c == '.' || c == '!' || c == '?' || c == ';' || c == '\n') { right = i; break; }
    }
    return {left, right};
}

} // namespace

void validate_scope_cpp(std::string_view lesson_sv, std::string_view per_unit_quote,
                        std::string_view once_per_order_quote) {
    size_t llen = utf8_codepoints(lesson_sv);
    if (llen < 1 || llen > 4000)
        throw std::invalid_argument("Invalid count-source text");
    if (has_unsupported_scope(lesson_sv))
        throw std::invalid_argument("Signed, subtractive or conditional count scope is unsupported");

    std::string lesson(lesson_sv);
    auto unit = locate_quote_bytes(lesson, per_unit_quote);
    std::optional<std::pair<size_t, size_t>> order;
    if (!once_per_order_quote.empty())
        order = locate_quote_bytes(lesson, once_per_order_quote);

    static const std::regex kJoinRe(R"(\b(?:and|but|whereas|while|plus|with)\b|,)",
                                    std::regex::ECMAScript | std::regex::icase);
    static const std::regex kClauseCutRe(
        R"(\b(?:but|whereas|while)\b|(?:\band\s+|,\s*)(?=(?:the|an?|they|it|we)\s+))",
        std::regex::ECMAScript | std::regex::icase);

    static const std::string kOrderPat = "(?:order|purchase|transaction|shipment|delivery|invoice)";
    static const std::regex kOrderScopeRe(
        "\\b(?:(?:per|an?|each|every|the (?:whole|entire|complete))\\s+(?:(?:single|individual)\\s+)?" +
            kOrderPat + "\\b|" + kOrderPat + "\\s+(?:as a whole|itself)\\b|order[- ]wide\\b)",
        std::regex::ECMAScript | std::regex::icase);
    static const std::string kNonUnitPat =
        "(?:" + kOrderPat + "|customer|buyer|person|month|week|day|hour|cent|dollar)s?\\b";
    static const std::regex kPerUnitRe(
        "\\b(?:per|(?:inside|within|in|for)\\s+(?:each|every))\\s+(?!(?:the\\s+)?" +
            kNonUnitPat + ")[a-z][\\w-]*",
        std::regex::ECMAScript | std::regex::icase);
    static const std::regex kUnitPredRe(
        R"(\b(?:contains?|holds?|includes?|comprises?|consists?\s+of|consisting\s+of|)"
        R"(comes?\s+with|containing|holding|carries|suppl(?:y|ies)|provides?|yields?|has|have|means?|represents?|)"
        R"((?:is|are)\s+(?:(?:a|an)\s+)?(?:unit|group|bundle|set|pack|container)\s+of)\b)",
        std::regex::ECMAScript | std::regex::icase);
    static const std::regex kUnitSubjRe(
        "\\b(?:each|every|one|an?)\\s+(?!" + kNonUnitPat + ")[a-z][\\w-]*\\b",
        std::regex::ECMAScript | std::regex::icase);
    static const std::regex kUnitDefRe(
        R"(\b(?:is|means|denotes|represents)\s+(?:(?:a|an)\s+)?(?:unit|group|bundle|set|pack|container)\s+of\s*$)",
        std::regex::ECMAScript | std::regex::icase);
    static const std::regex kCopularHeadRe(
        R"(\b(?:is|means|denotes|represents)\s+an?\s+([a-z]+)\s+of\s*$)",
        std::regex::ECMAScript | std::regex::icase);
    static const std::regex kIsEqualsEndRe(
        R"(\b(?:is|equals)\s*$)",
        std::regex::ECMAScript | std::regex::icase);
    static const std::regex kOrderAddRe(
        R"(\b(?:add|adds|added|additional|extra|extras|bonus|bonuses|plus|also|on top|as well|free)\b)",
        std::regex::ECMAScript | std::regex::icase);

    // _clauses
    std::pair<size_t, size_t> unit_clause = sentence_bounds_bytes(lesson, unit);
    std::optional<std::pair<size_t, size_t>> order_clause;
    if (order.has_value()) {
        auto oc = sentence_bounds_bytes(lesson, *order);
        if (unit_clause != oc) {
            order_clause = oc;
        } else {
            auto earlier = unit;
            auto later = *order;
            bool unit_first = true;
            if (later < earlier) {
                std::swap(earlier, later);
                unit_first = false;
            }
            if (earlier.second >= later.first)
                throw std::invalid_argument("The unit and order counts must have separate source spans");
            std::string between = lesson.substr(earlier.second, later.first - earlier.second);
            std::vector<std::pair<size_t, std::string>> joins;
            for (std::sregex_iterator it(between.begin(), between.end(), kJoinRe), end; it != end; ++it) {
                joins.emplace_back(earlier.second + static_cast<size_t>(it->position()), ascii_lower(it->str()));
            }
            if (joins.empty())
                throw std::invalid_argument("The unit and order counts need distinguishable clauses");
            size_t mark = joins[0].first;
            for (const auto &[pos, word] : joins) {
                if (word == "and" || word == "but" || word == "while" || word == "whereas" || word == "plus") {
                    mark = pos;
                    break;
                }
            }
            std::pair<size_t, size_t> first_c{unit_clause.first, mark};
            std::pair<size_t, size_t> second_c{mark, unit_clause.second};
            if (unit_first) {
                unit_clause = first_c;
                order_clause = second_c;
            } else {
                unit_clause = second_c;
                order_clause = first_c;
            }
        }
    }

    auto local_clause = [&](std::pair<size_t, size_t> clause,
                            std::pair<size_t, size_t> quote) -> std::pair<size_t, size_t> {
        size_t left = clause.first;
        size_t right = clause.second;
        std::string seg = lesson.substr(left, right - left);
        for (std::sregex_iterator it(seg.begin(), seg.end(), kClauseCutRe), end; it != end; ++it) {
            size_t sep_start = clause.first + static_cast<size_t>(it->position());
            size_t sep_end = sep_start + static_cast<size_t>(it->length());
            if (sep_end <= quote.first) {
                left = sep_end;
            } else if (sep_start >= quote.second) {
                return {left, sep_start};
            } else {
                throw std::invalid_argument("A count quotation crosses a clause boundary");
            }
        }
        return {left, right};
    };

    unit_clause = local_clause(unit_clause, unit);
    std::string before = lesson.substr(unit_clause.first, unit.first - unit_clause.first);
    std::string entire = lesson.substr(unit_clause.first, unit_clause.second - unit_clause.first);
    std::string through = lesson.substr(unit_clause.first, unit.second - unit_clause.first);

    std::smatch decl_m;
    bool has_declared = std::regex_search(through, decl_m, kUnitSubjRe);
    size_t decl_end = has_declared ? static_cast<size_t>(decl_m.position() + decl_m.length()) : 0;

    std::smatch head_m;
    bool container = false;
    if (std::regex_search(before, head_m, kCopularHeadRe)) {
        std::string head_prefix = before.substr(0, static_cast<size_t>(head_m.position()));
        if (std::regex_search(head_prefix, kUnitSubjRe) &&
            is_container_head(ascii_lower(head_m[1].str()))) {
            container = true;
        }
    }

    bool pred_after_decl = false;
    bool eq_after_decl = false;
    if (has_declared) {
        std::string through_tail = decl_end < through.size() ? through.substr(decl_end) : std::string();
        pred_after_decl = std::regex_search(through_tail, kUnitPredRe);
        std::string before_tail = decl_end < before.size() ? before.substr(decl_end) : std::string();
        eq_after_decl = std::regex_search(before_tail, kIsEqualsEndRe);
    }

    if (std::regex_search(entire, kOrderScopeRe) ||
        !(std::regex_search(entire, kPerUnitRe) || std::regex_search(before, kUnitDefRe) ||
          container || pred_after_decl || eq_after_decl)) {
        throw std::invalid_argument("The quoted unit quantity lacks an unambiguous positive per-unit clause");
    }

    if (order_clause.has_value()) {
        auto oc = local_clause(*order_clause, *order);
        std::string o_entire = lesson.substr(oc.first, oc.second - oc.first);
        if (!std::regex_search(o_entire, kOrderScopeRe) ||
            !std::regex_search(o_entire, kOrderAddRe) ||
            std::regex_search(o_entire, kPerUnitRe)) {
            throw std::invalid_argument("The quoted extra quantity lacks its own additive order-scoped clause");
        }
    }
}

/* ============================================================================
 * 3. moc_induced_naming.py
 * ============================================================================ */

namespace {

bool is_clean_name(std::string_view name) {
    static const std::regex kCleanRe(R"(^[a-z][a-z-]*(?: [a-z][a-z-]*){0,2}$)",
                                     std::regex::ECMAScript | std::regex::icase);
    std::string s(name);
    return std::regex_match(s, kCleanRe);
}

std::optional<std::string> unit_owner(const std::string &source, const std::string &quote,
                                      const std::string &singular) {
    size_t start = source.find(quote);
    if (start == std::string::npos || source.find(quote, start + 1) != std::string::npos)
        return std::nullopt;
    static const std::regex kSentRe(R"([^.;!?\n]+)");
    size_t s_start = std::string::npos, s_end = std::string::npos;
    for (std::sregex_iterator it(source.begin(), source.end(), kSentRe), end; it != end; ++it) {
        size_t a = static_cast<size_t>(it->position());
        size_t b = a + static_cast<size_t>(it->length());
        if (a <= start && start < b) {
            s_start = a;
            s_end = b;
            break;
        }
    }
    if (s_start == std::string::npos) return std::nullopt;

    std::string prefix = source.substr(s_start, start - s_start);
    std::string rhs = source.substr(start, s_end - start);
    static const std::regex kRhsSplitRe(
        R"(,|\b(?:and|plus)\b(?=\s+(?:every|each|an? |the order)))",
        std::regex::ECMAScript | std::regex::icase);
    std::smatch split_m;
    if (std::regex_search(rhs, split_m, kRhsSplitRe)) {
        rhs = rhs.substr(0, static_cast<size_t>(split_m.position()));
    }
    static const std::regex kRateRe(
        R"(\b(?:per|when|during|depending on|for (?:each|every))\b)",
        std::regex::ECMAScript | std::regex::icase);
    if (std::regex_search(rhs, kRateRe)) return std::nullopt;

    std::string noun = regex_escape(singular);
    std::regex explicit_re(
        "\\b(?:each|every|an?)\\s+" + noun +
            "\\s+(?:contains?|holds?|includes?|carries|has|have|supplies|provides?|yields?|consists? of|comes? with)\\s*$",
        std::regex::ECMAScript | std::regex::icase);
    if (std::regex_search(prefix, explicit_re)) return std::string("");

    std::regex container_re(
        "\\b(?:each|every|an?)\\s+" + noun +
            "\\s+(?:is|denotes|represents)\\s+an?\\s+(?:(?:sealed|small|large|standard|individual)\\s+)*([a-z][a-z-]*)\\s+(?:of|containing|holding|with)\\s*$",
        std::regex::ECMAScript | std::regex::icase);
    std::smatch cm;
    if (std::regex_search(prefix, cm, container_re)) {
        return unicode_casefold(cm[1].str());
    }
    return std::nullopt;
}

std::string remove_suffix_s(std::string s) {
    if (!s.empty() && s.back() == 's') s.pop_back();
    return s;
}

} // namespace

json naming_ones_cpp(std::string_view source_sv, std::string_view operational_quote_sv,
                     std::string_view order_quote_sv, const std::optional<std::string> &singular_opt,
                     const std::vector<std::string> &aliases) {
    json receipts = json::array();
    if (!singular_opt.has_value() || !is_clean_name(*singular_opt)) return receipts;
    const std::string &singular = *singular_opt;
    if (std::find(aliases.begin(), aliases.end(), singular) == aliases.end()) return receipts;
    for (const auto &a : aliases) {
        if (!is_clean_name(a)) return receipts;
    }

    std::string source(source_sv);
    std::string op_quote(operational_quote_sv);
    std::string ord_quote(order_quote_sv);
    auto owner = unit_owner(source, op_quote, singular);
    if (!owner.has_value()) return receipts;

    std::set<std::string> plural_set;
    for (const auto &a : aliases) {
        if (a != singular) plural_set.insert(a);
    }
    std::vector<std::string> plural_options(plural_set.begin(), plural_set.end());
    std::sort(plural_options.begin(), plural_options.end(), [](const std::string &a, const std::string &b) {
        if (a.size() != b.size()) return a.size() > b.size();
        return a < b;
    });
    std::string plural_pat = "(?!)";
    if (!plural_options.empty()) {
        plural_pat = "(?:";
        for (size_t i = 0; i < plural_options.size(); ++i) {
            if (i) plural_pat += "|";
            plural_pat += regex_escape(plural_options[i]);
        }
        plural_pat += ")";
    }

    std::string esc_sing = regex_escape(singular);
    std::regex decl_re(
        "\\s*(one)\\s+([a-z][a-z-]*)\\s+is\\s+(?:named|called)\\s+(?:an?\\s+)?(" + esc_sing +
            ")(?:,?\\s+(?:plural(?: form)?(?: is)?\\s+)(" + plural_pat + "))?\\s*",
        std::regex::ECMAScript | std::regex::icase);
    std::regex infl_re(
        "\\s*(?:(?:staff|clerks|we|they|speakers)\\s+)?(?:say|use|write)\\s+(" + esc_sing +
            ")\\s+for\\s+(one)\\s+([a-z][a-z-]*)\\s+and\\s+(" + plural_pat +
            ")\\s+for\\s+more\\s+than\\s+(one)\\s*",
        std::regex::ECMAScript | std::regex::icase);

    static const std::regex kWordRe(R"([a-z][a-z-]*)", std::regex::ECMAScript | std::regex::icase);
    std::set<std::string> end_words;
    for (const std::string &phrase : {op_quote, ord_quote}) {
        if (phrase.empty()) continue;
        std::string last_w;
        for (std::sregex_iterator it(phrase.begin(), phrase.end(), kWordRe), end; it != end; ++it) {
            last_w = it->str();
        }
        if (!last_w.empty()) end_words.insert(remove_suffix_s(unicode_casefold(last_w)));
    }

    static const std::regex kSentRe(R"([^.;!?\n]+)");
    static const std::regex kClauseRe(
        R"(,(?:\s+and)?\s+(?=(?:each|every|the order|an order)\b))",
        std::regex::ECMAScript | std::regex::icase);

    Utf8View sv(source);
    for (std::sregex_iterator it(source.begin(), source.end(), kSentRe), end; it != end; ++it) {
        size_t sent_start = static_cast<size_t>(it->position());
        std::string sent = it->str();
        std::smatch stop_m;
        bool has_stop = std::regex_search(sent, stop_m, kClauseRe);
        size_t prefix_end = has_stop ? static_cast<size_t>(stop_m.position()) : sent.size();
        size_t stop_end = has_stop ? static_cast<size_t>(stop_m.position() + stop_m.length()) : sent.size();
        std::string head_part = sent.substr(0, prefix_end);
        std::string tail_part = has_stop ? sent.substr(stop_end) : std::string();

        auto handle_match = [&](const std::smatch &m, int one_g, int head_g, int plural_g, int many_g) -> bool {
            if (has_stop) {
                bool tail_has_quote = (!op_quote.empty() && tail_part.find(op_quote) != std::string::npos) ||
                                      (!ord_quote.empty() && tail_part.find(ord_quote) != std::string::npos);
                if (!tail_has_quote) return true; // break branch loop
            }
            std::string head = unicode_casefold(m[head_g].str());
            bool bad_head = end_words.count(remove_suffix_s(head)) > 0 ||
                            (!owner->empty() ? (head != *owner) : !is_container_head(head));
            if (bad_head) return true;

            json plural_val = (plural_g > 0 && m[plural_g].matched) ? json(m[plural_g].str()) : json(nullptr);
            size_t c_start = sv.byte_to_cp(sent_start + static_cast<size_t>(m.position()));
            size_t c_end = sv.byte_to_cp(sent_start + static_cast<size_t>(m.position() + m.length()));

            auto emit = [&](int g_idx, const char *role) {
                if (g_idx <= 0 || !m[g_idx].matched) return;
                size_t ba = sent_start + static_cast<size_t>(m.position(g_idx));
                size_t bb = ba + static_cast<size_t>(m.length(g_idx));
                size_t ca = sv.byte_to_cp(ba);
                size_t cb = sv.byte_to_cp(bb);
                receipts.push_back(json{
                    {"start", ca},
                    {"end", cb},
                    {"text", source.substr(ba, bb - ba)},
                    {"role", role},
                    {"singular", singular},
                    {"plural", plural_val},
                    {"carrier", head},
                    {"clause_start", c_start},
                    {"clause_end", c_end},
                    {"reason", "Explicit unit naming with verified aliases"},
                });
            };
            emit(one_g, "singular_alias");
            emit(many_g, "plural_alias_threshold");
            return true;
        };

        std::smatch m;
        if (std::regex_match(head_part, m, decl_re)) {
            handle_match(m, 1, 2, 4, -1);
        } else if (!plural_options.empty() && std::regex_match(head_part, m, infl_re)) {
            handle_match(m, 2, 3, 4, 5);
        }
    }
    return receipts;
}

/* ============================================================================
 * 4. moc_induced_grounding.py
 * ============================================================================ */

namespace {

const std::unordered_map<std::string, int64_t> &small_num_words() {
    static const std::unordered_map<std::string, int64_t> m = {
        {"zero", 0}, {"one", 1}, {"two", 2}, {"three", 3}, {"four", 4},
        {"five", 5}, {"six", 6}, {"seven", 7}, {"eight", 8}, {"nine", 9},
        {"ten", 10}, {"eleven", 11}, {"twelve", 12}, {"thirteen", 13}, {"fourteen", 14},
        {"fifteen", 15}, {"sixteen", 16}, {"seventeen", 17}, {"eighteen", 18}, {"nineteen", 19},
    };
    return m;
}

const std::unordered_map<std::string, int64_t> &tens_num_words() {
    static const std::unordered_map<std::string, int64_t> m = {
        {"twenty", 20}, {"thirty", 30}, {"forty", 40}, {"fifty", 50},
        {"sixty", 60}, {"seventy", 70}, {"eighty", 80}, {"ninety", 90},
    };
    return m;
}

std::vector<int64_t> extract_grounding_numbers(std::string_view text) {
    std::string low = unicode_casefold(text);
    Utf8View v(low);
    struct Hit { size_t start; size_t end; std::string word; int64_t value; bool is_tens; bool is_small_1_9; };
    std::vector<Hit> hits;

    const auto &smalls = small_num_words();
    const auto &tens = tens_num_words();
    size_t i = 0;
    while (i < v.len()) {
        char32_t c = v.cps[i];
        bool prev_word = (i > 0 && is_unicode_word_cp(v.cps[i - 1]));
        bool prev_word_or_dot = prev_word || (i > 0 && v.cps[i - 1] == U'.');
        if (is_unicode_digit_cp(c) && !prev_word_or_dot) {
            size_t j = i;
            while (j < v.len() && is_unicode_digit_cp(v.cps[j])) ++j;
            bool has_dot = false;
            if (j + 1 < v.len() && v.cps[j] == U'.' && is_unicode_digit_cp(v.cps[j + 1])) {
                has_dot = true;
                ++j;
                while (j < v.len() && is_unicode_digit_cp(v.cps[j])) ++j;
            }
            if (j == v.len() || !is_unicode_word_cp(v.cps[j])) {
                if (has_dot) throw std::invalid_argument("Fractional source counts need another verifier");
                std::string w = v.slice(i, j);
                int64_t val = 0;
                try { val = std::stoll(w); } catch (...) {
                    throw std::invalid_argument("Source count exceeds integer range");
                }
                hits.push_back(Hit{i, j, std::move(w), val, false, false});
                i = j;
                continue;
            }
        }
        if (is_unicode_alpha_cp(c) && !prev_word) {
            size_t j = i;
            while (j < v.len() && is_unicode_word_cp(v.cps[j])) ++j;
            std::string w = v.slice(i, j);
            if (!prev_word_or_dot) {
                if (auto tit = tens.find(w); tit != tens.end()) {
                    hits.push_back(Hit{i, j, std::move(w), tit->second, true, false});
                    i = j;
                    continue;
                }
            }
            if (auto sit = smalls.find(w); sit != smalls.end()) {
                bool s19 = sit->second >= 1 && sit->second <= 9;
                hits.push_back(Hit{i, j, std::move(w), sit->second, false, s19});
                i = j;
                continue;
            }
            i = j;
            continue;
        }
        ++i;
    }

    std::vector<int64_t> result;
    for (size_t k = 0; k < hits.size(); ++k) {
        if (k > 0 && hits[k - 1].is_tens && hits[k].is_small_1_9) {
            std::string sep = v.slice(hits[k - 1].end, hits[k].start);
            if (sep == " " || sep == "-") {
                result.back() += hits[k].value;
                continue;
            }
        }
        result.push_back(hits[k].value);
    }
    return result;
}

int64_t parse_source_quantity(std::string_view lesson, std::string_view quote) {
    if (quote.empty() || lesson.find(quote) == std::string_view::npos)
        throw std::invalid_argument("An asserted source quantity lacks its literal phrase and referent");
    // count whitespace-separated words >= 2
    std::string collapsed = collapse_ws(quote);
    size_t words = collapsed.empty() ? 0 : (1 + static_cast<size_t>(std::count(collapsed.begin(), collapsed.end(), ' ')));
    static const std::regex kTwoAlpha(R"([A-Za-z]{2,})");
    std::string qstr(quote);
    if (words < 2 || !std::regex_search(qstr, kTwoAlpha))
        throw std::invalid_argument("An asserted source quantity lacks its literal phrase and referent");
    auto nums = extract_grounding_numbers(quote);
    if (nums.size() != 1)
        throw std::invalid_argument("A source phrase must identify exactly one quantity");
    return nums[0];
}

std::map<int64_t, int> count_multiset(const std::vector<int64_t> &v) {
    std::map<int64_t, int> c;
    for (int64_t x : v) c[x]++;
    return c;
}

} // namespace

std::pair<json, json> audit_request_cpp(std::string_view lesson) {
    json messages = json::array({
        json{
            {"role", "system"},
            {"content",
             "You are independently checking physical quantities against a source. "
             "Extract exact contiguous quotations. No worked examples or proposed program are available to you."},
        },
        json{
            {"role", "user"},
            {"content",
             std::string("Source text:\n") + std::string(lesson) +
                 "\n\nIs there a uniform number of individual "
                 "end items in each counted unit, with optionally a fixed number of extra items included once per order? "
                 "Set rule to uniform if this describes the complete lesson, otherwise unsupported. "
                 "For per_unit_quote copy the shortest EXACT phrase containing the numerical quantity and the "
                 "individual items it counts. For once_per_order_quote copy a phrase with the numerical count of "
                 "extra items added once to the whole order, or return an empty string if there are none. "
                 "Do not convert words to digits or change spelling when quoting."},
        },
    });
    json schema = {
        {"type", "object"},
        {"properties",
         {
             {"rule", {{"type", "string"}}},
             {"per_unit_quote", {{"type", "string"}}},
             {"once_per_order_quote", {{"type", "string"}}},
         }},
        {"required", json::array({"rule", "per_unit_quote", "once_per_order_quote"})},
        {"additionalProperties", false},
    };
    return {std::move(messages), std::move(schema)};
}

json check_source_cpp(std::string_view lesson, const json &audit, const Bytes &program,
                      std::pair<int64_t, int64_t> domain,
                      const std::optional<std::string> &singular,
                      const std::vector<std::string> &aliases) {
    if (!audit.is_object() || !audit.contains("rule") || !audit.contains("per_unit_quote") ||
        !audit.contains("once_per_order_quote") ||
        !audit["rule"].is_string() || !audit["per_unit_quote"].is_string() ||
        !audit["once_per_order_quote"].is_string()) {
        throw std::invalid_argument("Invalid source audit payload");
    }
    static const std::regex kCondRe(
        R"(\b(?:unless|except|depending|sometimes|up to|at most|at least)\b)",
        std::regex::ECMAScript | std::regex::icase);
    std::string lesson_s(lesson);
    if (audit["rule"].get_ref<const std::string &>() != "uniform" ||
        std::regex_search(lesson_s, kCondRe)) {
        throw std::invalid_argument("The source does not support an unconditional uniform-count relationship");
    }
    const std::string &puq = audit["per_unit_quote"].get_ref<const std::string &>();
    const std::string &opoq = audit["once_per_order_quote"].get_ref<const std::string &>();
    validate_scope_cpp(lesson, puq, opoq);
    int64_t unit = parse_source_quantity(lesson, puq);
    int64_t offset = 0;
    std::vector<int64_t> used = {unit};
    if (!opoq.empty()) {
        offset = parse_source_quantity(lesson, opoq);
        used.push_back(offset);
    }

    json ignored = json::array();
    if (count_multiset(extract_grounding_numbers(lesson)) != count_multiset(used)) {
        ignored = naming_ones_cpp(lesson, puq, opoq, singular, aliases);
        Utf8View lv(lesson);
        std::vector<char32_t> rem = lv.cps;
        for (const auto &span : ignored) {
            size_t a = span.at("start").get<size_t>();
            size_t b = span.at("end").get<size_t>();
            for (size_t i = a; i < b && i < rem.size(); ++i) rem[i] = U' ';
        }
        std::string remaining;
        remaining.reserve(lesson.size());
        for (char32_t cp : rem) append_utf8(remaining, cp);
        if (count_multiset(extract_grounding_numbers(remaining)) != count_multiset(used)) {
            throw std::invalid_argument("The source audit did not account for every explicitly stated count");
        }
    }

    for (int64_t count = domain.first; count <= domain.second; ++count) {
        int64_t val = evaluate_program_cpp(program, count);
        int64_t expected = count * unit + offset;
        if (val != expected) {
            throw std::invalid_argument(
                "Source audit failed at input " + std::to_string(count) +
                ": the inferred program gives " + std::to_string(val) +
                ", the quoted unit and order counts give " + std::to_string(expected));
        }
    }

    json res = {
        {"per_unit", unit},
        {"once_per_order", offset},
        {"per_unit_quote", puq},
        {"once_per_order_quote", opoq},
        {"inputs_checked", domain.second - domain.first + 1},
    };
    if (!ignored.empty()) res["naming_number_spans"] = std::move(ignored);
    return res;
}

/* ============================================================================
 * 5. moc_induced_route.py
 * ============================================================================ */

namespace {

const std::unordered_set<std::string> &route_scope_words() {
    static const std::unordered_set<std::string> s = {
        "not", "no", "except", "excluding", "excluded", "additional", "extra", "fewer",
        "minus", "both", "or", "and", "fee", "fees", "tax", "taxable", "exempt",
        "discount", "discounted", "inclusive", "free", "unless", "if", "other", "another",
    };
    return s;
}

bool alias_has_scope_word(const std::string &alias) {
    const auto &sw = route_scope_words();
    size_t i = 0;
    while (i < alias.size()) {
        while (i < alias.size() && (alias[i] == ' ' || alias[i] == '-')) ++i;
        size_t j = i;
        while (j < alias.size() && alias[j] != ' ' && alias[j] != '-') ++j;
        if (j > i && sw.count(alias.substr(i, j - i))) return true;
        i = j;
    }
    return false;
}

int64_t parse_cents_parts(const std::string &dollars_s, const std::string &frac_s) {
    std::string f = frac_s;
    while (f.size() < 2) f.push_back('0');
    return 100LL * std::stoll(dollars_s) + std::stoll(f);
}

std::optional<CountRequest> bind_with_mode(std::string_view prompt, bool purchase_mode) {
    if (prompt.size() > 512 || !is_ascii_str(prompt)) return std::nullopt;
    std::string text = collapse_ws(ascii_lower(prompt));
    if (!text.empty() && text.back() == '?') text.pop_back();
    if (!text.empty() && text.back() == '.') text.pop_back();

    static const std::string kCount = R"(([0-9]{1,9}) ([a-z]+(?:[ -][a-z]+){0,3}))";
    static const std::string kPrice = R"(\$([0-9]{1,9})(?:\.([0-9]{1,2}))?)";
    static const std::string kPerItem =
        R"((?:each|per (?:individual )?(?:item|unit|piece)|(?:an? |for each )(?:item|unit|piece)))";

    if (!purchase_mode) {
        static const std::array<std::regex, 4> kQuantityRes = {
            std::regex("^how many (?:items|units|pieces) (?:are (?:there )?in|come in|do i get (?:from|in)|will i get (?:from|in)) " + kCount + "$"),
            std::regex("^(?:count|give me the number of) (?:the )?(?:items|units|pieces) in " + kCount + "$"),
            std::regex("^what is the (?:item count|number of items|total quantity) (?:in|for) " + kCount + "$"),
            std::regex("^how many (?:items|units|pieces) (?:do|does) " + kCount + " (?:contain|hold|make)$"),
        };
        std::smatch m;
        for (const auto &rx : kQuantityRes) {
            if (std::regex_match(text, m, rx)) {
                std::string alias = m[2].str();
                if (alias_has_scope_word(alias)) return std::nullopt;
                return CountRequest{std::stoll(m[1].str()), std::move(alias), std::nullopt};
            }
        }
        return std::nullopt;
    }

    static const std::array<std::pair<std::regex, bool>, 4> kPurchaseRes = {{
        {std::regex("^how much (?:do|does|would|will) " + kCount + " cost (?:at|when priced at) " + kPrice + " " + kPerItem + "$"), true},
        {std::regex("^(?:what is|what's) the (?:total(?: cost| price)?|cost|price) (?:of|for) " + kCount + " at " + kPrice + " " + kPerItem + "$"), true},
        {std::regex("^at " + kPrice + " " + kPerItem + ",? (?:what is|what's) the (?:total(?: cost| price)?|cost|price) (?:of|for) " + kCount + "$"), false},
        {std::regex("^at " + kPrice + " " + kPerItem + ",? how much (?:do|does|would|will) " + kCount + " cost$"), false},
    }};
    std::smatch m;
    for (const auto &[rx, count_first] : kPurchaseRes) {
        if (std::regex_match(text, m, rx)) {
            int64_t count = 0;
            std::string alias;
            std::string dollars;
            std::string frac;
            if (count_first) {
                count = std::stoll(m[1].str());
                alias = m[2].str();
                dollars = m[3].str();
                frac = m[4].matched ? m[4].str() : std::string();
            } else {
                dollars = m[1].str();
                frac = m[2].matched ? m[2].str() : std::string();
                count = std::stoll(m[3].str());
                alias = m[4].str();
            }
            if (alias_has_scope_word(alias)) return std::nullopt;
            return CountRequest{count, std::move(alias), parse_cents_parts(dollars, frac)};
        }
    }
    return std::nullopt;
}

std::string route_trace_port(const std::string &p) {
    if (p == "price") return "unit_price_cents";
    if (p == "quantity") return "quantity";
    if (p == "rate") return "rate_bps";
    if (p == "subtotal") return "subtotal_cents";
    if (p == "tax") return "tax_cents";
    if (p == "total") return "total_cents";
    return p;
}

std::string route_trace_root(const std::string &k) {
    if (k == "math") return "line_subtotal";
    if (k == "economics") return "exclusive_tax";
    return k;
}

} // namespace

std::optional<CountRequest> bind_route_cpp(std::string_view prompt) {
    bool has_dollar = prompt.find('$') != std::string_view::npos;
    return bind_with_mode(prompt, has_dollar);
}

std::optional<std::pair<int64_t, std::string>> count_mention_cpp(std::string_view prompt) {
    auto req = bind_with_mode(prompt, false);
    if (!req.has_value()) return std::nullopt;
    return std::make_pair(req->count, req->alias);
}

bool contains_quantity_unit_cpp(const fs::path &store_dir, std::string_view item) {
    std::string words = " " + std::string(item) + " ";
    for (const auto &row : active_records_cpp(store_dir)) {
        if (row.meta.value("output_port", "") != "quantity") continue;
        if (!row.meta.contains("aliases") || !row.meta["aliases"].is_array()) continue;
        for (const auto &a : row.meta["aliases"]) {
            if (!a.is_string()) continue;
            std::string needle = " " + a.get_ref<const std::string &>() + " ";
            if (words.find(needle) != std::string::npos) return true;
        }
    }
    return false;
}

json route_cpp(const fs::path &store_dir, const CountRequest &req) {
    try {
        auto records = active_records_cpp(store_dir);
        std::vector<const ActiveInducedRecord *> matching;
        for (const auto &row : records) {
            if (!row.meta.contains("aliases") || !row.meta["aliases"].is_array()) continue;
            for (const auto &a : row.meta["aliases"]) {
                if (a.is_string() && a.get_ref<const std::string &>() == req.alias) {
                    matching.push_back(&row);
                    break;
                }
            }
        }
        if (matching.size() != 1)
            return make_defer("No uniquely admitted concept binds this counted unit.");

        const ActiveInducedRecord &source = *matching[0];
        std::string input_port = source.meta.at("input_port").get<std::string>();
        std::string output_port = source.meta.at("output_port").get<std::string>();
        int64_t lo = source.meta.at("domain").at(0).get<int64_t>();
        int64_t hi = source.meta.at("domain").at(1).get<int64_t>();
        if (output_port != "quantity" || input_port == output_port || input_port == "price" ||
            req.count < lo || req.count > hi) {
            return make_defer("The counted unit or input lies outside the admitted quantity contract.");
        }

        const std::string &source_id = source.id;
        struct IfaceSpec {
            std::vector<std::string> inputs;
            std::vector<std::string> outputs;
        };
        std::map<std::string, IfaceSpec> interfaces;
        interfaces[source_id] = {{input_port}, {output_port}};
        std::map<std::string, int64_t> values;
        values[input_port] = req.count;
        std::string wanted = output_port;
        if (req.cents.has_value()) {
            interfaces["math"] = {{"price", "quantity"}, {"subtotal"}};
            interfaces["economics"] = {{"subtotal", "rate"}, {"tax", "total"}};
            values["price"] = *req.cents;
            wanted = "subtotal";
        }

        json req_ports = json::array({wanted});
        json bound_keys = json::array();
        for (const auto &[k, _] : values) bound_keys.push_back(k);
        json ifaces_json = json::object();
        for (const auto &[k, spec] : interfaces) {
            ifaces_json[k] = json::array({spec.inputs, spec.outputs});
        }
        char *ord_raw = nullptr;
        if (anpm_goods_order_for_ports(req_ports.dump().c_str(), bound_keys.dump().c_str(),
                                       ifaces_json.dump().c_str(), &ord_raw) != 1) {
            const char *msg = anpm_store_last_error();
            return make_defer(msg && *msg ? msg : "Port planner failed");
        }
        std::string ord_s(ord_raw);
        anpm_store_free(ord_raw);
        auto order = json::parse(ord_s).get<std::vector<std::string>>();

        StoreGuard store(store_dir, 0);
        std::unordered_map<std::string, LoadedGoodsComponent> programs;
        for (const auto &kind : order) {
            if (kind == source_id) continue;
            auto comp = load_goods_component(store_dir, store.handle, kind);
            if (!comp.has_value())
                return make_defer("Missing verified pathway for the purchase subtotal.");
            programs.emplace(kind, std::move(*comp));
        }

        json paths = json::array();
        json connections = json::array();
        std::unordered_map<std::string, std::string> origins;

        for (const auto &kind : order) {
            const auto &spec = interfaces.at(kind);
            std::vector<int64_t> args;
            args.reserve(spec.inputs.size());
            for (const auto &p : spec.inputs) args.push_back(values.at(p));

            std::vector<int64_t> payload;
            json receipt;
            if (kind == source_id) {
                int64_t v = evaluate_program_cpp(source.program, args[0]);
                if (v < 0)
                    return make_defer("The learned result does not fit the consumer's nonnegative quantity port.");
                payload.push_back(v);
                receipt = json{
                    {"root", source_id},
                    {"graph_id", source_id},
                    {"source_id", source.meta.at("source_id")},
                    {"contract", source.meta.at("contract")},
                    {"capability", source_id},
                    {"matched_alias", req.alias},
                };
            } else {
                const auto &comp = programs.at(kind);
                receipt = comp.receipt;
                receipt["capability"] = route_trace_root(kind);
                payload = eval_goods_integer(comp.blob, args[0], args[1],
                                             static_cast<uint32_t>(spec.outputs.size()));
            }
            for (const auto &p : spec.inputs) {
                auto oit = origins.find(p);
                if (oit != origins.end()) {
                    connections.push_back(json{
                        {"from", oit->second},
                        {"to", receipt.at("graph_id")},
                        {"port", p},
                        {"value", values.at(p)},
                    });
                }
            }
            json in_map = json::object();
            for (size_t i = 0; i < spec.inputs.size(); ++i)
                in_map[route_trace_port(spec.inputs[i])] = args[i];
            json out_map = json::object();
            for (size_t i = 0; i < spec.outputs.size(); ++i) {
                values[spec.outputs[i]] = payload[i];
                origins[spec.outputs[i]] = receipt.at("graph_id").get<std::string>();
                out_map[route_trace_port(spec.outputs[i])] = payload[i];
            }
            receipt["inputs"] = std::move(in_map);
            receipt["outputs"] = std::move(out_map);
            paths.push_back(std::move(receipt));
        }

        json result = {{"quantity", values.at(output_port)}};
        std::string answer;
        if (wanted == "subtotal") {
            result["subtotal_cents"] = values.at(wanted);
            answer = "The total is " + format_money(values.at(wanted)) + ".";
        } else {
            int64_t number = values.at(output_port);
            answer = std::to_string(number) + (number == 1 ? " item." : " items.");
        }
        return json{
            {"status", "answered"},
            {"answer", answer},
            {"outputs", std::move(result)},
            {"pathways", std::move(paths)},
            {"connections", std::move(connections)},
            {"teacher_calls", 0},
        };
    } catch (const std::exception &exc) {
        return make_defer(exc.what());
    }
}

} // namespace anpm::induced_detail

/* ============================================================================
 * C ABI exports for Diagnostics + Induced Programs & Routing
 * ============================================================================ */

extern "C" {

using namespace anpm::induced_detail;

const char *anpm_induced_last_error(void) { return last_error(); }
int anpm_induced_last_errno(void) { return last_errno(); }
void anpm_induced_free(void *ptr) { std::free(ptr); }

int anpm_induced_contains_quantity_unit(const char *store_path, const char *item) {
    clear_error();
    try {
        if (!store_path || !item) throw std::invalid_argument("Null argument");
        return contains_quantity_unit_cpp(expand_and_resolve(store_path), item) ? 1 : 0;
    } catch (const OsError &e) {
        set_error(e.what(), e.err);
        return -1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_induced_bind(const char *prompt, char **json_out) {
    clear_error();
    try {
        if (!prompt || !json_out) throw std::invalid_argument("Null argument");
        auto req = bind_route_cpp(prompt);
        if (!req.has_value()) {
            *json_out = nullptr;
            return 0;
        }
        json j = {
            {"count", req->count},
            {"alias", req->alias},
            {"cents", req->cents.has_value() ? json(*req->cents) : json(nullptr)},
        };
        *json_out = dup_string(j.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_induced_count_mention(const char *prompt, char **json_out) {
    clear_error();
    try {
        if (!prompt || !json_out) throw std::invalid_argument("Null argument");
        auto res = count_mention_cpp(prompt);
        if (!res.has_value()) {
            *json_out = nullptr;
            return 0;
        }
        json j = {{"count", res->first}, {"alias", res->second}};
        *json_out = dup_string(j.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_induced_route(const char *store_path, const char *request_json, char **json_out) {
    clear_error();
    try {
        if (!store_path || !request_json || !json_out) throw std::invalid_argument("Null argument");
        json j = json::parse(request_json);
        if (!j.is_object()) throw std::invalid_argument("request_json must be a JSON object");
        CountRequest req;
        if (j.contains("prompt") && j["prompt"].is_string() && !j.contains("alias")) {
            auto b = bind_route_cpp(j["prompt"].get_ref<const std::string &>());
            if (!b.has_value()) {
                json def = make_defer("The counted unit or purchase prompt could not be bound.");
                *json_out = dup_string(def.dump());
                return 0;
            }
            req = std::move(*b);
        } else {
            if (!j.contains("count") || !is_strict_int64(j["count"], req.count) ||
                !j.contains("alias") || !j["alias"].is_string()) {
                throw std::invalid_argument("request_json requires integer count and string alias");
            }
            req.alias = j["alias"].get<std::string>();
            if (j.contains("cents") && !j["cents"].is_null()) {
                int64_t c = 0;
                if (!is_strict_int64(j["cents"], c))
                    throw std::invalid_argument("cents must be integer or null");
                req.cents = c;
            }
        }
        json out = route_cpp(expand_and_resolve(store_path), req);
        *json_out = dup_string(out.dump());
        return out.value("status", "") == "answered" ? 1 : 0;
    } catch (const OsError &e) {
        set_error(e.what(), e.err);
        return -1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_induced_eval_program(const char *program_json, int64_t x, char **json_out) {
    clear_error();
    try {
        if (!program_json || !json_out) throw std::invalid_argument("Null argument");
        Bytes prog = parse_program_arg(program_json);
        int64_t val = evaluate_program_cpp(prog, x);
        json out = {
            {"value", val},
            {"description", describe_program_cpp(prog)},
        };
        *json_out = dup_string(out.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_induced_describe_program(const char *program_json, char **json_out) {
    clear_error();
    try {
        if (!program_json || !json_out) throw std::invalid_argument("Null argument");
        Bytes prog = parse_program_arg(program_json);
        *json_out = dup_string(describe_program_cpp(prog).dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_induced_synthesize(const char *req_json, char **json_out) {
    clear_error();
    try {
        if (!req_json || !json_out) throw std::invalid_argument("Null argument");
        json j = json::parse(req_json);
        if (!j.is_object() || !j.contains("demonstrations") || !j.contains("challenges") ||
            !j.contains("minimum") || !j.contains("maximum")) {
            throw std::invalid_argument("synthesize request requires demonstrations, challenges, minimum, maximum");
        }
        int64_t lo = 0, hi = 0;
        if (!is_strict_int64(j["minimum"], lo) || !is_strict_int64(j["maximum"], hi)) {
            set_error("Expected a domain of 5..4096 consecutive unsigned 31-bit integers");
            json err = {{"error", last_error()}, {"stats", json::object()}};
            *json_out = dup_string(err.dump());
            return 0;
        }
        try {
            auto [prog, stats] = synthesize_program_cpp(j["demonstrations"], j["challenges"], lo, hi);
            json out = {
                {"program_hex", to_hex(prog)},
                {"program", describe_program_cpp(prog)},
                {"stats", std::move(stats)},
            };
            *json_out = dup_string(out.dump());
            return 1;
        } catch (const InductionError &ie) {
            set_error(ie.what());
            json err = {{"error", ie.what()}, {"stats", ie.stats}};
            *json_out = dup_string(err.dump());
            return 0;
        }
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_induced_validate_scope(const char *lesson, const char *per_unit_quote,
                                const char *once_per_order_quote) {
    clear_error();
    try {
        if (!lesson || !per_unit_quote) throw std::invalid_argument("Null argument");
        std::string_view opoq = once_per_order_quote ? std::string_view(once_per_order_quote) : std::string_view();
        try {
            validate_scope_cpp(lesson, per_unit_quote, opoq);
            return 1;
        } catch (const std::invalid_argument &e) {
            set_error(e.what());
            return 0;
        }
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_induced_naming_ones(const char *req_json, char **json_out) {
    clear_error();
    try {
        if (!req_json || !json_out) throw std::invalid_argument("Null argument");
        json j = json::parse(req_json);
        if (!j.is_object() || !j.contains("source") || !j["source"].is_string() ||
            !j.contains("operational_quote") || !j["operational_quote"].is_string()) {
            throw std::invalid_argument("naming_ones requires source and operational_quote strings");
        }
        std::string order_q = (j.contains("order_quote") && j["order_quote"].is_string())
                                  ? j["order_quote"].get<std::string>()
                                  : std::string();
        std::optional<std::string> singular;
        if (j.contains("singular") && j["singular"].is_string())
            singular = j["singular"].get<std::string>();
        std::vector<std::string> aliases;
        if (j.contains("aliases") && j["aliases"].is_array()) {
            for (const auto &a : j["aliases"]) {
                if (!a.is_string()) {
                    *json_out = dup_string("[]");
                    return 1;
                }
                aliases.push_back(a.get<std::string>());
            }
        }
        json out = naming_ones_cpp(j["source"].get_ref<const std::string &>(),
                                   j["operational_quote"].get_ref<const std::string &>(),
                                   order_q, singular, aliases);
        *json_out = dup_string(out.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_induced_check_source(const char *req_json, char **json_out) {
    clear_error();
    try {
        if (!req_json || !json_out) throw std::invalid_argument("Null argument");
        json j = json::parse(req_json);
        if (!j.is_object() || !j.contains("lesson") || !j["lesson"].is_string() ||
            !j.contains("audit") || !j.contains("program") || !j.contains("domain") ||
            !j["domain"].is_array() || j["domain"].size() != 2) {
            throw std::invalid_argument("check_source requires lesson, audit, program, domain");
        }
        int64_t lo = 0, hi = 0;
        if (!is_strict_int64(j["domain"][0], lo) || !is_strict_int64(j["domain"][1], hi))
            throw std::invalid_argument("Invalid domain bounds");
        Bytes prog = parse_program_arg(j["program"].dump());
        std::optional<std::string> singular;
        if (j.contains("singular") && j["singular"].is_string())
            singular = j["singular"].get<std::string>();
        std::vector<std::string> aliases;
        if (j.contains("aliases") && j["aliases"].is_array()) {
            for (const auto &a : j["aliases"]) {
                if (a.is_string()) aliases.push_back(a.get<std::string>());
            }
        }
        try {
            json out = check_source_cpp(j["lesson"].get_ref<const std::string &>(),
                                        j["audit"], prog, {lo, hi}, singular, aliases);
            *json_out = dup_string(out.dump());
            return 1;
        } catch (const std::invalid_argument &e) {
            set_error(e.what());
            *json_out = nullptr;
            return 0;
        }
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

} // extern "C"
