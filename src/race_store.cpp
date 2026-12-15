#include "anpm/race_store.h"
#include "anpm/packed_index.h"
#include "anpm/race.h"
#include <nlohmann/json.hpp>
#include <openssl/sha.h>
#include <zlib.h>

#include <algorithm>
#include <array>
#include <cerrno>
#include <cstring>
#include <fcntl.h>
#include <filesystem>
#include <fstream>
#include <limits>
#include <memory>
#include <mutex>
#include <stdexcept>
#include <string>
#include <sys/file.h>
#include <sys/stat.h>
#include <unistd.h>
#include <vector>

namespace {
namespace fs = std::filesystem;
using json = nlohmann::json;
using Bytes = std::vector<uint8_t>;
using Digest = std::array<uint8_t, 32>;
using Reader = std::unique_ptr<void, decltype(&anpm_race_delete)>;
using Index = std::unique_ptr<anpm_index, decltype(&anpm_index_destroy)>;
constexpr std::string_view root_contract =
    R"({"domain":"event_scope","operation":"read_positions","policy":"event-order.v1"})";
constexpr std::string_view selector_contract =
    R"({"domain":"event_scope","operation":"resolve_positions","policy":"event-order.v1"})";
constexpr std::string_view selector_program =
    R"(["event-order.v1","group-by-stage","check-ranks","select-rank"])";
thread_local std::string last_error;

Digest hash(std::string_view text) {
    Digest dig;
    if (!SHA256(reinterpret_cast<const unsigned char *>(text.data()), text.size(), dig.data()))
        throw std::runtime_error("Could not checksum checkpoint");
    return dig;
}
std::string hex(const Digest &digest) {
    static constexpr char digits[] = "0123456789abcdef";
    std::string result;
    result.reserve(64);
    for (uint8_t b : digest) {
        result.push_back(digits[b >> 4]);
        result.push_back(digits[b & 15]);
    }
    return result;
}
std::string_view view(const Bytes &bytes) {
    return {reinterpret_cast<const char *>(bytes.data()), bytes.size()};
}
uint32_t u32(const uint8_t *b) {
    return uint32_t(b[0]) | uint32_t(b[1]) << 8 | uint32_t(b[2]) << 16 | uint32_t(b[3]) << 24;
}
Bytes read_file(const fs::path &p) {
    const auto n = fs::file_size(p);
    if (n > UINT32_MAX)
        throw std::runtime_error("Checkpoint exceeds native size limit");
    std::ifstream file(p, std::ios::binary);
    Bytes data(n);
    if (!file || !file.read(reinterpret_cast<char *>(data.data()), data.size()) ||
        file.peek() != std::char_traits<char>::eof())
        throw std::runtime_error("Incomplete checkpoint read: " + p.filename().string());
    return data;
}
struct Stamp {
    uint64_t dev = 0, ino = 0, size = 0;
    int64_t sec = 0, ns = 0;
    bool operator==(const Stamp &) const = default;
};
Stamp stamp(const fs::path &p) {
    struct stat s {};
    if (::stat(p.c_str(), &s) == 0)
        return {s.st_dev, s.st_ino, static_cast<uint64_t>(s.st_size), s.st_ctim.tv_sec,
                s.st_ctim.tv_nsec};
    if (errno == ENOENT)
        return {};
    throw std::system_error(errno, std::generic_category(), "Inspect native checkpoint");
}

struct ReadLock {
    int fd;
    explicit ReadLock(const fs::path &root)
        : fd(::open((root / ".admit.lock").c_str(), O_RDONLY | O_CLOEXEC)) {
        if (fd < 0 && errno == ENOENT)
            return;
        if (fd < 0)
            throw std::system_error(errno, std::generic_category(), "Open checkpoint lock");
        if (::flock(fd, LOCK_SH) < 0) {
            int e = errno;
            ::close(fd);
            throw std::system_error(e, std::generic_category(), "Acquire checkpoint lock");
        }
    }
    ~ReadLock() {
        if (fd >= 0)
            ::close(fd);
    }
};

std::vector<fs::path> files(const fs::path &root, std::string_view ext) {
    std::vector<fs::path> out;
    if (!fs::is_directory(root))
        return out;
    for (const auto &it : fs::directory_iterator(root))
        if (it.path().extension() == ext && it.is_regular_file())
            out.push_back(it.path());
    std::sort(out.begin(), out.end());
    return out;
}
json evidence(std::string_view packed) {
    if (packed.empty())
        throw std::runtime_error("Missing admission evidence");
    if (packed.front() != '\0')
        return json::parse(packed);
    Bytes buf(std::max<size_t>(1024, packed.size() * 2));
    while (buf.size() <= (64u << 20)) {
        uLongf n = buf.size();
        const auto status = uncompress(
            buf.data(), &n, reinterpret_cast<const Bytef *>(packed.data() + 1), packed.size() - 1);
        if (status == Z_OK)
            return json::parse(buf.begin(), buf.begin() + n);
        if (status != Z_BUF_ERROR)
            break;
        buf.resize(buf.size() * 2);
    }
    throw std::runtime_error("Invalid or oversized admission evidence");
}
bool qualified(const json &e) {
    auto present = [&](const char *key) {
        if (!e.contains(key) || e[key].is_null())
            return false;
        const auto &v = e[key];
        if (v.is_string())
            return !v.get_ref<const std::string &>().empty();
        if (v.is_boolean())
            return v.get<bool>();
        if (v.is_number())
            return v.get<double>() != 0;
        return !v.empty();
    };
    auto key = e.find("teacher_answer_sha256");
    if (key == e.end() || !key->is_string())
        return false;
    const auto &id = key->get_ref<const std::string &>();
    return id.size() == 64 && id.find_first_not_of("0123456789abcdef") == std::string::npos &&
           present("teacher_request_id") && present("proof") && present("teacher_equation");
}
struct Image {
    Index index{nullptr, anpm_index_destroy};
    Reader reader{nullptr, anpm_race_delete};
    std::vector<std::pair<fs::path, Stamp>> watched;
    uint64_t extensions = 0;
    bool rejected = false;
    bool current() const {
        for (const auto &[p, s] : watched)
            if (stamp(p) != s)
                return false;
        return true;
    }
    void watch(const fs::path &p) { watched.emplace_back(p, stamp(p)); }
    std::string_view find(const Digest &id) const {
        anpm_index_view out{};
        if (!anpm_index_find(index.get(), id.data(), &out) || out.node_size)
            return {};
        return {reinterpret_cast<const char *>(out.payload), out.size};
    }
};
// ANPMram1 used fixed 32-bit output and operand indices for expression graphs.
// Match the existing canonical loader so a mixed-age store has the same index bytes.
std::pair<std::string, std::string> convert_legacy_graph(std::string_view codes,
                                                         std::string_view wires) {
    if (codes.size() < 5)
        throw std::runtime_error("Invalid legacy expression graph");
    const auto n = codes.size() - 4;
    const unsigned width = n <= 256 ? 1 : n <= 65536 ? 2 : 4;
    auto number = [&](std::string &dst, uint32_t value) {
        for (unsigned i = 0; i < width; ++i)
            dst.push_back(static_cast<char>(value >> (8 * i)));
    };
    const auto *raw = reinterpret_cast<const uint8_t *>(codes.data());
    const auto output = u32(raw);
    if (output >= n)
        throw std::runtime_error("Invalid legacy expression output");
    std::string nodes(1, static_cast<char>(width)), edges;
    number(nodes, output);
    size_t offset = 0;
    for (size_t i = 0; i < n; ++i) {
        const auto op = raw[4 + i];
        if (op >= 8)
            throw std::runtime_error("Unknown legacy expression opcode");
        nodes.push_back(static_cast<char>(op));
        if (op < 4)
            continue;
        if (wires.size() - offset < 8)
            throw std::runtime_error("Incomplete legacy operands");
        for (unsigned operand = 0; operand < 2; ++operand, offset += 4) {
            const auto id = u32(reinterpret_cast<const uint8_t *>(wires.data() + offset));
            if (id >= i)
                throw std::runtime_error("Invalid legacy operand");
            number(edges, id);
        }
    }
    if (offset != wires.size())
        throw std::runtime_error("Excess legacy operands");
    return {std::move(nodes), std::move(edges)};
}
void append_checkpoint(const fs::path &p, std::vector<anpm_index_entry> &entries, Bytes &payload) {
    auto raw = read_file(p);
    auto text = view(raw);
    if (raw.size() < 60 || (text.substr(0, 8) != "ANPMram2" && text.substr(0, 8) != "ANPMram1"))
        throw std::runtime_error("Invalid checkpoint header");
    const auto body = raw.size() - 32;
    auto signature = hash(text.substr(0, body));
    if (std::memcmp(signature.data(), raw.data() + body, 32))
        throw std::runtime_error("Invalid checkpoint checksum");
    std::array<std::string_view, 5> parts;
    size_t pos = 28;
    for (size_t i = 0; i < parts.size(); ++i) {
        auto length = u32(raw.data() + 8 + 4 * i);
        if (pos > body || length > body - pos)
            throw std::runtime_error("Invalid checkpoint framing");
        parts[i] = text.substr(pos, length);
        pos += length;
    }
    std::pair<std::string, std::string> legacy;
    if (text.substr(0, 8) == "ANPMram1" && !parts[3].empty()) {
        legacy = convert_legacy_graph(parts[3], parts[4]);
        parts[3] = legacy.first;
        parts[4] = legacy.second;
    }
    const auto &[contract, program, receipt, nodes, edges] = parts;
    auto key = hash(contract);
    if (pos != body || hex(key) != p.stem().string() || nodes.size() > UINT32_MAX / 2 ||
        (nodes.empty() && (!edges.empty() || program.empty())) ||
        (!nodes.empty() && (!program.empty() || edges.size() > UINT32_MAX)))
        throw std::runtime_error("Invalid checkpoint identity or payload");
    if (program.size() + nodes.size() + edges.size() > UINT32_MAX - payload.size())
        throw std::runtime_error("Native snapshot exceeds 32-bit offset limit");
    anpm_index_entry row{};
    std::copy(key.begin(), key.end(), row.key);
    row.offset = payload.size();
    row.node_size_flags = (static_cast<uint32_t>(nodes.size()) << 1) | qualified(evidence(receipt));
    for (auto part : {nodes, edges, program})
        payload.insert(payload.end(), part.begin(), part.end());
    entries.push_back(row);
}
struct Dependencies {
    std::vector<Digest> extensions;
};
Dependencies read_links(const fs::path &dir, const Digest &base, Image &image) {
    Dependencies out;
    for (const auto &p : files(dir, ".acl")) {
        auto raw = read_file(p);
        if (raw.size() < 75 || view(raw).substr(0, 4) != "ACL1" ||
            std::memcmp(raw.data() + 4, base.data(), 32))
            continue;
        auto total = size_t{71} + raw[68] + raw[69] + raw[70];
        if (total + 4 != raw.size() || hex(hash(view(raw))) != p.stem().string() ||
            crc32(0, raw.data(), total) != u32(raw.data() + total))
            throw std::runtime_error("Damaged event dependency");
        auto txt = view(raw);
        if (txt.substr(71, raw[68]) != "bind_language" ||
            txt.substr(71 + raw[68], raw[69]) != "surface_forms" ||
            txt.substr(71 + raw[68] + raw[69], raw[70]) != "rank_scope")
            continue;
        Digest target;
        std::memcpy(target.data(), raw.data() + 36, 32);
        out.extensions.push_back(target);
        image.watch(p);
    }
    std::sort(out.extensions.begin(), out.extensions.end());
    return out;
}
Reader start_reader(const std::string_view base) {
    Reader reader(anpm_race_new(), anpm_race_delete);
    if (!reader || anpm_race_add(reader.get(), "", base.data(), base.size()) != 1)
        throw std::runtime_error("Native base reader rejected its program");
    return reader;
}
void seal(Reader &r) {
    if (anpm_race_seal(r.get()) != 1)
        throw std::runtime_error("Invalid native race reader");
}
std::shared_ptr<Image> load(const fs::path &root) {
    ReadLock held(root);
    auto image = std::make_shared<Image>();
    image->watch(root);
    image->watch(root / "context-links");
    std::vector<anpm_index_entry> entries;
    Bytes payload;
    for (const auto &p : files(root, ".apm"))
        append_checkpoint(p, entries, payload);
    anpm_index *ptr = nullptr;
    if (entries.size() > UINT32_MAX ||
        anpm_index_create(entries.data(), entries.size(), payload.data(), payload.size(), &ptr) !=
            ANPM_INDEX_OK)
        throw std::runtime_error("Cannot allocate native pathway image");
    image->index.reset(ptr);
    auto root_key = hash(root_contract);
    auto selector = hash(selector_contract);
    image->watch(root / (hex(root_key) + ".apm"));
    image->watch(root / (hex(selector) + ".apm"));
    auto base = image->find(root_key);
    if (base.empty() || image->find(selector) != selector_program)
        return image;
    auto reader = start_reader(base);
    try {
        auto links = read_links(root / "context-links", root_key, *image);
        auto base_hash = hex(hash(base));
        for (const auto &id : links.extensions) {
            const auto program = image->find(id);
            const auto digest = hex(id);
            image->watch(root / (digest + ".apm"));
            const std::string contract =
                R"({"base":")" + base_hash + R"(","data":")" + hex(hash(program)) +
                R"(","domain":"event_scope","operation":"extend_language","policy":"event-language.v1"})";
            if (program.empty() || hash(contract) != id ||
                anpm_race_add(reader.get(), digest.c_str(), program.data(), program.size()) != 1)
                throw std::runtime_error("Invalid verified extension");
        }
        seal(reader);
        image->extensions = links.extensions.size();
    } catch (const std::exception &) {
        reader = start_reader(base);
        seal(reader);
        image->rejected = true;
    }
    image->reader = std::move(reader);
    return image;
}
} // namespace

struct anpm_race_store {
    fs::path dir;
    std::mutex lock;
    std::shared_ptr<Image> image;
    uint64_t builds = 0, requests = 0;
    explicit anpm_race_store(std::string dir) : dir(std::move(dir)) {}
    std::shared_ptr<Image> pin() {
        std::lock_guard guard(lock);
        ++requests;
        if (!image || !image->current()) {
            for (int i = 0; i < 3; ++i) {
                auto next = load(dir);
                if (!next->current())
                    continue;
                ++builds;
                image = std::move(next);
                break;
            }
            if (!image || !image->current())
                throw std::runtime_error("Native generation changed during load");
        }
        return image;
    }
};

extern "C" {
anpm_race_store *anpm_race_store_open(const char *dir) {
    try {
        if (!dir || !*dir)
            throw std::runtime_error("Missing checkpoint path");
        return new anpm_race_store(dir);
    } catch (const std::exception &e) {
        last_error = e.what();
        return nullptr;
    }
}
void anpm_race_store_close(anpm_race_store *store) { delete store; }
const char *anpm_race_store_error() { return last_error.c_str(); }
int anpm_race_store_ask(anpm_race_store *store, const char *prompt, size_t n, char **out) {
    if (!store || !prompt || !out)
        return -1;
    *out = nullptr;
    try {
        auto pin = store->pin();
        if (!pin->reader)
            return 0;
        const auto code = anpm_race_ask(pin->reader.get(), prompt, n, out);
        if (code < 0)
            last_error = anpm_race_error();
        return code;
    } catch (const std::exception &e) {
        last_error = e.what();
        return -1;
    }
}
anpm_race_store_stats anpm_race_store_measure(anpm_race_store *store) {
    if (!store)
        return {};
    std::lock_guard guard(store->lock);
    anpm_race_store_stats s{};
    s.builds = store->builds;
    s.requests = store->requests;
    if (store->image) {
        auto m = anpm_index_measure(store->image->index.get());
        s.records = m.count;
        s.index_bytes = m.requested_bytes;
        s.payload_bytes = m.payload_bytes;
        s.extensions = store->image->extensions;
        s.reader_available = bool(store->image->reader);
        s.extensions_rejected = store->image->rejected;
    }
    return s;
}
}

#include "race_encoding.hpp"

namespace {
struct OwnedFd {
    int value;
    explicit OwnedFd(int fd) : value(fd) {
        if (fd < 0)
            throw std::system_error(errno, std::generic_category(), "Open native admission file");
    }
    ~OwnedFd() {
        if (value >= 0)
            ::close(value);
    }
    OwnedFd(const OwnedFd &) = delete;
    OwnedFd &operator=(const OwnedFd &) = delete;
};
void sync_dir(const fs::path &parent) {
    OwnedFd fd(::open(parent.c_str(), O_RDONLY | O_DIRECTORY | O_CLOEXEC));
    if (::fsync(fd.value))
        throw std::system_error(errno, std::generic_category(), "Sync checkpoint directory");
}
void lock_exclusive(OwnedFd &fd) {
    while (::flock(fd.value, LOCK_EX) != 0)
        if (errno != EINTR)
            throw std::system_error(errno, std::generic_category(), "Lock native admission");
}
void u32le(std::string &dest, uint32_t x) {
    for (unsigned n = 0; n < 4; ++n)
        dest.push_back(static_cast<char>(x >> (n * 8)));
}
std::string as_bytes(const Digest &d) {
    return {reinterpret_cast<const char *>(d.data()), d.size()};
}
void store_once(const fs::path &target, std::string_view data) {
    if (fs::exists(target)) {
        if (view(read_file(target)) != data)
            throw std::runtime_error("Immutable checkpoint conflict");
        return;
    }
    auto name = (target.parent_path() / ".race-publish-XXXXXX").string();
    OwnedFd tmp(::mkstemp(name.data()));
    struct Cleanup {
        const std::string &path;
        ~Cleanup() { ::unlink(path.c_str()); }
    } cleanup{name};
    size_t at = 0;
    while (at < data.size()) {
        const auto n = ::write(tmp.value, data.data() + at, data.size() - at);
        if (n < 0 && errno == EINTR)
            continue;
        if (n <= 0)
            throw std::system_error(errno, std::generic_category(), "Write race checkpoint");
        at += n;
    }
    if (::fsync(tmp.value))
        throw std::system_error(errno, std::generic_category(), "Sync race checkpoint");
    if (::link(name.c_str(), target.c_str()) != 0 &&
        (errno != EEXIST || view(read_file(target)) != data))
        throw std::runtime_error("Cannot publish immutable race record");
    sync_dir(target.parent_path());
}
std::string wire_proof(const fs::path &root, const json &meta, const json &delta,
                       std::string_view source) {
    auto rel = fs::path(meta.at("source_path").get<std::string>());
    if (rel.is_absolute() || rel.empty() || *rel.begin() != "event-report-lesson.v1")
        throw std::runtime_error("Invalid race proof location");
    auto file = fs::canonical(root / rel / "proof.json");
    auto under = fs::relative(file, fs::canonical(root));
    if (under.empty() || *under.begin() == "..")
        throw std::runtime_error("Race proof outside store");
    auto proof = json::parse(view(read_file(file)));
    if (hex(hash(proof.dump(-1, ' ', true))) != meta.at("proof").get<std::string>() ||
        proof.at("teacher_id") != meta.at("teacher_request_id") || proof.at("source").get<std::string>() != source ||
        proof.at("visible_sha256") != meta.at("teacher_answer_sha256") ||
        proof.at("lesson").at("delta") != delta)
        throw std::runtime_error("Race lesson and retained proof disagree");
    return proof.at("lesson").at("grounded").get<std::string>();
}
std::string persist_lesson(const fs::path &root, const json &delta, const json &meta,
                           const std::string &source) {
    std::string expected = wire_proof(root, meta, delta, source);
    const auto pub_dir = root / "event-language.v1";
    if (fs::create_directories(pub_dir))
        sync_dir(root);
    OwnedFd publisher(
        ::open((pub_dir / "publication.lock").c_str(), O_CREAT | O_RDWR | O_CLOEXEC, 0600));
    lock_exclusive(publisher);
    auto image = load(root);
    if (!image->reader || image->rejected)
        throw std::runtime_error("Missing or inconsistent existing race program");
    auto root_key = hash(root_contract);
    auto base = image->find(root_key);
    Image paths;
    auto links = read_links(root / "context-links", root_key, paths);
    auto program = anpm::prepare_race_delta(image->reader.get(), delta);
    if (program.empty()) {
        for (const auto &linked : links.extensions) {
            const auto bytes = read_file(root / (hex(linked) + ".apm"));
            auto text = view(bytes);
            size_t pos = 28u + u32(bytes.data() + 8) + u32(bytes.data() + 12);
            if (evidence(text.substr(pos, u32(bytes.data() + 16))) == meta)
                return hex(linked);
        }
        throw std::runtime_error("Race wording already admitted by another lesson");
    }
    auto ctx = json{{"domain", "event_scope"},
                    {"operation", "extend_language"},
                    {"policy", "event-language.v1"},
                    {"base", hex(hash(base))},
                    {"data", hex(hash(program))}}
                   .dump();
    auto id = hash(ctx);
    auto digest = hex(id);
    // Check the exact source on the proposed serialized serving program while holding publication
    // exclusivity.
    auto preview = start_reader(base);
    for (const auto &linked : links.extensions) {
        auto old = image->find(linked);
        if (anpm_race_add(preview.get(), hex(linked).c_str(), old.data(), old.size()) != 1)
            throw std::runtime_error("Invalid dependency");
    }
    if (anpm_race_add(preview.get(), digest.c_str(), program.data(), program.size()) != 1)
        throw std::runtime_error("Invalid new language");
    seal(preview);
    char *raw = nullptr;
    int status = anpm_race_ask(preview.get(), source.data(), source.size(), &raw);
    std::unique_ptr<char, decltype(&anpm_race_free_text)> answer(raw, anpm_race_free_text);
    if (status != 1)
        throw std::runtime_error("Native candidate did not ground its teaching source");
    auto value = json::parse(raw).at("value");
    if (value != expected && !(value.is_null() && expected == "UNKNOWN"))
        throw std::runtime_error("Candidate contradicts verified result");
    auto receipt = meta.dump(-1, ' ', true);
    auto packed = std::string(1, 0) + anpm::deflate_bytes(receipt, 1);
    if (packed.size() < receipt.size())
        receipt = std::move(packed);
    std::string record = "ANPMram2";
    for (auto len : {ctx.size(), program.size(), receipt.size(), size_t(0), size_t(0)})
        u32le(record, len);
    record += ctx;
    record += program;
    record += receipt;
    record += as_bytes(hash(record));
    std::string edge = "ACL1" + as_bytes(root_key) + as_bytes(id);
    for (auto label : {"bind_language", "surface_forms", "rank_scope"})
        edge.push_back(static_cast<char>(std::strlen(label)));
    edge += "bind_language";
    edge += "surface_forms";
    edge += "rank_scope";
    u32le(edge, crc32(0, reinterpret_cast<const Bytef *>(edge.data()), edge.size()));
    OwnedFd checkpoint(::open((root / ".admit.lock").c_str(), O_CREAT | O_RDWR | O_CLOEXEC, 0600));
    lock_exclusive(checkpoint);
    const auto dir = root / "context-links";
    if (fs::create_directories(dir))
        sync_dir(root);
    store_once(root / (digest + ".apm"), record);
    store_once(dir / (hex(hash(edge)) + ".acl"), edge);
    return digest;
}
} // namespace
extern "C" int anpm_race_publish_lesson(const char *dir, const char *proposal, const char *metadata,
                                        const char *source, char *digest, size_t capacity) {
    try {
        if (!dir || !proposal || !metadata || !source || !digest || capacity < 65)
            throw std::invalid_argument("Bad native lesson arguments");
        auto id = persist_lesson(dir, json::parse(proposal), json::parse(metadata), source);
        std::memcpy(digest, id.c_str(), 65);
        return 1;
    } catch (const std::exception &e) {
        last_error = e.what();
        return -1;
    }
}
