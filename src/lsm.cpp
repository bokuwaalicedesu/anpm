#include "lsm_internal.hpp"
#include <algorithm>
#include <bit>
#include <cmath>
#include <cstdio>
#include <filesystem>
#include <fstream>
#include <mutex>
#include <openssl/sha.h>
#include <sys/stat.h>

namespace anpm::lsm {
namespace {
std::string derive_shape(std::string_view word) {
    if (word.front() == '$' && word.size() > 1)
        return "money";
    if (std::isdigit(static_cast<unsigned char>(word.front())))
        return "number";
    if (std::isupper(static_cast<unsigned char>(word.front())))
        return "capital";
    if (std::ispunct(static_cast<unsigned char>(word.front())))
        return "punct";
    return "lower";
}
std::string stem(std::string word) {
    if (word.size() > 2 && word.back() == 's')
        word.pop_back();
    return word;
}
bool is_word(unsigned char c) { return std::isalnum(c) || c >= 128; }
} // namespace
Tokens tokenize(const std::string &raw) {
    if (raw.size() > 4096)
        throw std::length_error("byte budget");
    Tokens tokens;
    size_t sentence = 0, start = 0;
    for (size_t i = 0; i < raw.size();) {
        if (std::isspace(static_cast<unsigned char>(raw[i]))) {
            ++i;
            continue;
        }
        if (tokens.size() >= max_tokens)
            throw std::length_error("token budget");
        size_t begin = i++;
        if (raw[begin] == '$' && i < raw.size() && std::isdigit(static_cast<unsigned char>(raw[i])))
            ++i;
        if (is_word(raw[begin]) || i > begin + 1) {
            while (i < raw.size()) {
                unsigned char ch = raw[i];
                if (is_word(ch)) {
                    ++i;
                    continue;
                }
                if (i + 1 < raw.size() &&
                    ((ch == '-' && is_word(raw[i + 1])) ||
                     (ch == '.' && std::isdigit(static_cast<unsigned char>(raw[i - 1])) &&
                      std::isdigit(static_cast<unsigned char>(raw[i + 1]))))) {
                    ++i;
                    continue;
                }
                break;
            }
        }
        std::string word = raw.substr(begin, i - begin);
        auto shape = derive_shape(word);
        if (shape == "number" || shape == "money")
            word = "@" + shape;
        else
            for (char &ch : word)
                ch = std::tolower(static_cast<unsigned char>(ch));
        tokens.push_back({word, shape, begin, i, sentence});
        if (word == "?" || word == "." || word == "!") {
            if (word == "?")
                for (size_t j = start; j < tokens.size(); ++j)
                    tokens[j].question = true;
            ++sentence;
            start = tokens.size();
        }
    }
    std::unordered_map<std::string, size_t> first;
    first.reserve(tokens.size());
    for (size_t i = 0; i < tokens.size(); ++i) {
        auto [it, inserted] = first.try_emplace(stem(tokens[i].word), i);
        if (!inserted) {
            tokens[it->second].repeated = Token::later;
            tokens[i].repeated = Token::previous;
        }
    }
    return tokens;
}
// A single bidirectional window over the utterance. All word/shape coefficients are fitted.
// No contract identities, graph records or interpretation-specific word lists enter the encoder.
Features context(const Tokens &tokens, size_t i) {
    const auto &t = tokens[i];
    const auto question = t.question ? "q:" : "d:";
    Features f{"bias", "w:" + t.word, "s:" + t.shape, question + t.word, question + t.shape};
    if (t.word.size() > 2 && static_cast<unsigned char>(t.word.back()) < 128)
        f.push_back("last:" + t.word.substr(t.word.size() - 1));
    if (t.repeated != Token::none)
        f.push_back((t.repeated == Token::previous ? "previous:" : "later:") + t.shape);
    if (t.repeated != Token::none)
        f.push_back(std::string(question) + "repeated");
    for (int off = -4; off <= 4; ++off) {
        if (!off)
            continue;
        int j = static_cast<int>(i) + off;
        const auto prefix = std::to_string(off) + ":";
        if (j < 0 || j >= static_cast<int>(tokens.size()) || tokens[j].sentence != t.sentence) {
            if (std::abs(off) == 1)
                f.push_back(prefix + "boundary:" + t.shape);
            continue;
        }
        const Token &other = tokens[j];
        f.push_back(prefix + other.word);
        f.push_back(prefix + other.shape + ":" + t.shape);
        if (std::abs(off) <= 2) {
            f.push_back(prefix + other.word + ":" + t.shape);
            f.push_back(prefix + other.shape + ":" + t.word);
            f.push_back(prefix + other.word + ":" + t.word);
        }
    }
    return f;
}
Features pair_features(const Tokens &tokens, const std::vector<unsigned> &tags, size_t i, size_t j,
                       const Features &tag_names) {
    auto pair = tag_names.at(tags[i]) + ">" + tag_names.at(tags[j]);
    const auto dir = i < j ? "+" : "-";
    auto same = tokens[i].sentence == tokens[j].sentence ? ":local" : ":other";
    auto eq = stem(tokens[i].word) == stem(tokens[j].word) ? ":same" : ":diff";
    const size_t left = std::min(i, j), right = std::max(i, j);
    size_t between = 0;
    for (size_t k = left + 1; k < right; ++k)
        if (tags[k])
            ++between;
    return {"bias",
            pair,
            pair + dir,
            pair + same,
            pair + eq,
            pair + dir + std::to_string(std::min<size_t>(5, right - left)),
            pair + dir + "through" + std::to_string(std::min<size_t>(4, between)),
            pair + same + eq,
            pair + "gap" + std::to_string(std::min<size_t>(4, between))};
}
Weights Net::forward(const Features &f, Weights &h) const {
    h.assign(width, 0);
    Weights result(n, 0);
    for (const auto &key : f) {
        auto it = features.find(key);
        if (it == features.end())
            continue;
        const auto &row = it->second;
        for (size_t k = 0; k < n; ++k)
            result[k] += row[k];
        for (size_t j = 0; j < width; ++j)
            h[j] += row[n + j];
    }
    for (size_t j = 0; j < width; ++j) {
        h[j] = std::tanh(h[j]);
        for (size_t k = 0; k < n; ++k)
            result[k] += h[j] * classifier[j * n + k];
    }
    return result;
}

json infer(const Model &model, const std::string &text, bool scores) {
    json result = {{"model_id", model.id},          {"spans", json::array()},
                   {"relations", json::array()},    {"forwards", 0},
                   {"threshold", confidence_floor}, {"schema", "anpm.lsm.v1"}};
    Tokens tokens;
    try {
        tokens = tokenize(text);
    } catch (const std::length_error &e) {
        result["status"] = "resource_limit";
        result["reason"] = e.what();
        return result;
    }
    result["tokens"] = tokens.size();
    result["forwards"] = 1;
    result["status"] = "ok";
    std::vector<unsigned> tags(tokens.size());
    std::vector<size_t> indices;
    Weights h;
    auto decode = [&](const Weights &logits) {
        auto winner = std::max_element(logits.begin(), logits.end());
        float sum = 0;
        for (auto v : logits)
            sum += std::exp(v - *winner);
        return std::pair<unsigned, float>{winner - logits.begin(), 1.f / sum};
    };
    for (size_t i = 0; i < tokens.size(); ++i) {
        auto logits = model.spans.forward(context(tokens, i), h);
        auto [label, p] = decode(logits);
        if (scores)
            result["logits"].push_back(logits);
        if (!label)
            continue;
        const auto &t = tokens[i];
        if (p < confidence_floor) {
            result["uncertain"].push_back(
                {{"begin", t.begin}, {"end", t.end}, {"label", model.tag_names[label]}, {"confidence", p}});
            continue;
        }
        if (indices.size() >= max_span_count) {
            result["spans"] = json::array();
            result["status"] = "resource_limit";
            result["reason"] = "span budget";
            return result;
        }
        tags[i] = label;
        indices.push_back(i);
        result["spans"].push_back({{"label", model.tag_names[label]},
                                   {"begin", t.begin},
                                   {"end", t.end},
                                   {"confidence", p},
                                   {"sentence", t.sentence},
                                   {"question", t.question},
                                   {"text", text.substr(t.begin, t.end - t.begin)}});
    }
    for (size_t a = 0; a < indices.size(); ++a)
        for (size_t b = 0; b < indices.size(); ++b) {
            if (a == b)
                continue;
            auto logits = model.links.forward(pair_features(tokens, tags, indices[a], indices[b], model.tag_names), h);
            auto [label, p] = decode(logits);
            if (scores)
                result["relation_logits"].push_back(logits);
            if (!label || p < confidence_floor)
                continue;
            result["relations"].push_back(
                {{"from", a}, {"to", b}, {"label", model.edge_names[label]}, {"confidence", p}});
        }
    return result;
}
std::string digest(std::string_view bytes) {
    unsigned char out[SHA256_DIGEST_LENGTH];
    SHA256(reinterpret_cast<const unsigned char *>(bytes.data()), bytes.size(), out);
    static const char digits[] = "0123456789abcdef";
    std::string encoded;
    for (unsigned char c : out) {
        encoded.push_back(digits[c >> 4]);
        encoded.push_back(digits[c & 15]);
    }
    return encoded;
}
std::string serialize(const Model &model) {
    auto pack = [](const Net &net) {
        return json{{"n", net.n},
                    {"width", net.width},
                    {"features", net.features},
                    {"classifier", net.classifier}};
    };
    json data = {{"labels", model.tag_names},   {"edges", model.edge_names},
                 {"corpus", model.corpus},     {"spans", pack(model.spans)},
                 {"links", pack(model.links)}, {"threshold", confidence_floor}};
    auto bytes = json::to_cbor(data);
    std::string payload(bytes.begin(), bytes.end());
    return "ALSM01" + digest(payload) + payload;
}
bool valid_name(const std::string &name) {
    return !name.empty() && name.size() <= 64 && std::all_of(name.begin(), name.end(), [](char c) {
        return (c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') ||
               (c >= '0' && c <= '9') || c == '_';
    });
}
namespace {
// ALSM01 is the fixed, lexicographically ordered CBOR subset emitted above.
// Read into the final vectors. A generic JSON DOM previously left a large set
// of empty allocator pages resident after every cold load.
struct BundleReader {
    std::string_view bytes;

    static void require(bool ok) {
        if (!ok)
            throw std::runtime_error("Invalid ALSM01 layout or coefficient");
    }
    uint32_t read_be(unsigned n) {
        require(bytes.size() >= n);
        uint32_t value = 0;
        for (unsigned i = 0; i < n; ++i)
            value = (value << 8) | static_cast<unsigned char>(bytes[i]);
        bytes.remove_prefix(n);
        return value;
    }
    // Only definite CBOR lengths up to 32 bits are emitted for this format.
    uint32_t length(unsigned major) {
        const unsigned tag = read_be(1);
        require((tag >> 5) == major);
        const unsigned code = tag & 31;
        require(code <= 26);
        return code < 24 ? code : read_be(1u << (code - 24));
    }
    std::string_view text() {
        const auto n = length(3);
        require(n <= bytes.size());
        auto value = bytes.substr(0, n);
        bytes.remove_prefix(n);
        return value;
    }
    float scalar() {
        require(read_be(1) == 0xfa);  // IEEE binary32
        auto value = std::bit_cast<float>(read_be(4));
        require(std::isfinite(value));
        return value;
    }
    Features inventory(const Features &prefix, size_t limit) {
        auto n = length(4);
        require(n >= prefix.size() && n <= limit);
        Features result;
        for (size_t i = 0; i < n; ++i) {
            std::string name(text());
            require(valid_name(name) && (i >= prefix.size() || name == prefix[i]) &&
                    std::find(result.begin(), result.end(), name) == result.end());
            result.push_back(std::move(name));
        }
        return result;
    }
    Weights vector(unsigned n) {
        require(length(4) == n);
        Weights weights(n);
        for (auto &v : weights)
            v = scalar();
        return weights;
    }
    Net network(unsigned n) {
        require(length(5) == 4 && text() == "classifier");
        unsigned count = length(4);
        require(count == 0 || count == n * hidden_width);
        Net net{n, count / n};
        net.classifier.resize(count);
        for (auto &v : net.classifier)
            v = scalar();
        require(text() == "features");
        const auto rows = length(5);
        require(rows && rows <= 131072 && rows <= bytes.size() / (n * 5));
        net.features.reserve(rows);
        for (unsigned i = 0; i < rows; ++i) {
            auto key = text();
            require(!key.empty() && key.size() < 16384);
            require(net.features.emplace(key, vector(n + net.width)).second);
        }
        require(text() == "n" && length(0) == n);
        require(text() == "width" && length(0) == net.width);
        return net;
    }
    Model model(std::string_view id) {
        require(length(5) == 6 && text() == "corpus");
        auto source = text();
        require(source.size() == 64 && text() == "edges");
        auto relation_names = inventory(edges, 48);
        require(text() == "labels");
        auto roles = inventory(labels, 128);
        require(text() == "links");
        auto links = network(relation_names.size());
        require(text() == "spans");
        auto spans = network(roles.size());
        require(text() == "threshold" && scalar() == confidence_floor && bytes.empty());
        return {std::move(spans), std::move(links), std::string(id), std::string(source),
                std::move(roles), std::move(relation_names)};
    }
};
} // namespace
Model load_bytes(std::string_view data) {
    if (data.size() <= 70 || data.size() > 16 * 1024 * 1024 || data.substr(0, 6) != "ALSM01" ||
        digest(data.substr(70)) != data.substr(6, 64))
        throw std::runtime_error("Invalid LSM artifact digest");
    return BundleReader{data.substr(70)}.model(data.substr(6, 64));
}
json tokens(const std::string &text) {
    json out = json::array();
    for (auto &t : tokenize(text))
        out.push_back({{"begin", t.begin}, {"end", t.end},
                       {"text", text.substr(t.begin, t.end - t.begin)}});
    return out;
}
std::string active_path(const std::string &store) {
    namespace fs = std::filesystem;
    if (store.empty()) return {};
    auto directory = fs::path(store) / "semantic-model.v2";
    auto local = directory / "active.lsm";
    if (fs::is_symlink(directory) || fs::is_symlink(local))
        throw std::runtime_error("Indirect store-specific LSM path");
    return fs::is_regular_file(local) ? local.string() : std::string();
}
std::string model_id(const std::string &path) {
    if (path.empty() || !std::filesystem::exists(path)) return "empty";
    if (!std::filesystem::is_regular_file(path) || std::filesystem::file_size(path) > 16*1024*1024)
        throw std::runtime_error("Invalid LSM model path");
    std::ifstream f(path, std::ios::binary);
    return load_bytes(std::string(std::istreambuf_iterator<char>(f), {})).id;
}
json predict(const std::string &path, const std::string &text) {
    struct Entry {
        std::string path;
        struct stat info {};
        std::shared_ptr<const Model> model;
        // Keep the old inode allocated until a different generation is verified.
        // Otherwise rapid renames can recycle its number within one clock tick.
        std::unique_ptr<FILE, decltype(&fclose)> pin{nullptr, &fclose};
    };
    static std::mutex mutex;
    static Entry cache;
    std::shared_ptr<const Model> current;
    bool loaded = false;
    {
        std::lock_guard lock(mutex);
        struct stat info {};
        // Pin one file descriptor, including during rename-based publication. A concurrent
        // replacement may have a different length without invalidating this reader's version.
        std::unique_ptr<FILE, decltype(&fclose)> file(std::fopen(path.c_str(), "rb"), &fclose);
        if (!file || fstat(fileno(file.get()), &info) != 0 || !S_ISREG(info.st_mode))
            throw std::runtime_error("LSM model unavailable");
        if (info.st_size <= 70 || info.st_size > 16 * 1024 * 1024)
            throw std::runtime_error("Invalid LSM file size");
        if (cache.path != path || cache.info.st_ino != info.st_ino ||
            cache.info.st_dev != info.st_dev || cache.info.st_ctim.tv_sec != info.st_ctim.tv_sec ||
            cache.info.st_ctim.tv_nsec != info.st_ctim.tv_nsec ||
            cache.info.st_mtim.tv_sec != info.st_mtim.tv_sec ||
            cache.info.st_mtim.tv_nsec != info.st_mtim.tv_nsec ||
            cache.info.st_size != info.st_size) {
            std::string bytes(static_cast<size_t>(info.st_size), '\0');
            if (std::fread(bytes.data(), 1, bytes.size(), file.get()) != bytes.size())
                throw std::runtime_error("Incomplete LSM model file");
            cache = {path, info, std::make_shared<Model>(load_bytes(bytes)), std::move(file)};
            loaded = true;
        }
        current = cache.model;
    }
    json result = infer(*current, text);
    result["loads"] = loaded ? 1 : 0;
    return result;
}
} // namespace anpm::lsm
