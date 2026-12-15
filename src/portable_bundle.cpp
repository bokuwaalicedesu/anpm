#include "portable_internal.hpp"

#include <algorithm>
#include <cctype>
#include <cerrno>
#include <cstring>
#include <fcntl.h>
#include <map>
#include <set>
#include <sys/stat.h>
#include <unistd.h>
#include <unordered_set>

namespace anpm::portable_detail {

namespace {

constexpr size_t kMaxEntries = 4096;
constexpr size_t kMaxFile = 4u * 1024u * 1024u;
constexpr size_t kMaxArchive = 64u * 1024u * 1024u;
constexpr size_t kEocdSize = 22;

constexpr uint8_t kClaimMagic[4] = {'A', 'T', 'C', '1'};
constexpr uint8_t kClaimLocal = 1;

std::string normalize_secret_key(std::string_view key) {
    std::string out;
    out.reserve(key.size());
    for (unsigned char c : key) {
        if (c == '-') out.push_back('_');
        else out.push_back(static_cast<char>(std::tolower(c)));
    }
    return out;
}

bool is_secret_key(std::string_view key) {
    static const std::unordered_set<std::string> kForbidden = {
        "authorization", "api_key", "apikey", "access_token",
        "refresh_token", "proxy_authorization", "cookie", "set_cookie",
    };
    return kForbidden.count(normalize_secret_key(key)) > 0;
}

std::string compact_utf8_line(const json &obj) {
    check_finite_json(obj);
    return obj.dump(-1, ' ', false) + "\n";
}

Bytes bytes_of_string(std::string_view s) {
    return Bytes(reinterpret_cast<const uint8_t *>(s.data()),
                 reinterpret_cast<const uint8_t *>(s.data()) + s.size());
}

uint16_t read_u16le(const uint8_t *p) {
    return static_cast<uint16_t>(uint16_t(p[0]) | (uint16_t(p[1]) << 8));
}

uint32_t read_u32le(const uint8_t *p) {
    return uint32_t(p[0]) | (uint32_t(p[1]) << 8) | (uint32_t(p[2]) << 16) | (uint32_t(p[3]) << 24);
}

void append_u16le(Bytes &dst, uint16_t v) {
    dst.push_back(static_cast<uint8_t>(v & 0xffu));
    dst.push_back(static_cast<uint8_t>((v >> 8) & 0xffu));
}

void append_u32le(Bytes &dst, uint32_t v) {
    dst.push_back(static_cast<uint8_t>(v & 0xffu));
    dst.push_back(static_cast<uint8_t>((v >> 8) & 0xffu));
    dst.push_back(static_cast<uint8_t>((v >> 16) & 0xffu));
    dst.push_back(static_cast<uint8_t>((v >> 24) & 0xffu));
}

void append_bytes(Bytes &dst, const void *src, size_t len) {
    const uint8_t *p = static_cast<const uint8_t *>(src);
    dst.insert(dst.end(), p, p + len);
}

bool is_strict_int(const json &v) {
    return !v.is_boolean() && (v.is_number_integer() || v.is_number_unsigned());
}

Bytes read_safe_rel(const fs::path &root, std::string_view relative) {
    fs::path path = root / fs::path(relative);
    std::error_code ec;
    fs::path canon = fs::canonical(path, ec);
    if (ec || canon != path)
        throw std::invalid_argument("Missing, linked or oversized portable record: " +
                                    std::string(relative));
    struct stat st {};
    if (::lstat(path.c_str(), &st) != 0 || !S_ISREG(st.st_mode) ||
        static_cast<uint64_t>(st.st_size) > kMaxFile) {
        throw std::invalid_argument("Missing, linked or oversized portable record: " +
                                    std::string(relative));
    }
    int fd = ::open(path.c_str(), O_RDONLY | O_NOFOLLOW | O_CLOEXEC);
    if (fd < 0)
        throw std::invalid_argument("Missing, linked or oversized portable record: " +
                                    std::string(relative));
    Bytes data;
    data.reserve(static_cast<size_t>(st.st_size));
    uint8_t chunk[65536];
    while (true) {
        ssize_t n = ::read(fd, chunk, sizeof(chunk));
        if (n < 0 && errno == EINTR) continue;
        if (n < 0) {
            int e = errno;
            ::close(fd);
            throw OsError(e, "Failed reading portable record: " + std::string(relative));
        }
        if (n == 0) break;
        if (data.size() + static_cast<size_t>(n) > kMaxFile) {
            ::close(fd);
            throw std::invalid_argument("Oversized portable record");
        }
        data.insert(data.end(), chunk, chunk + n);
    }
    ::close(fd);
    return data;
}

json parse_catalog_bytes(const Bytes &raw) {
    std::string_view sv(reinterpret_cast<const char *>(raw.data()), raw.size());
    json cat = strict_json_parse(sv);
    if (!cat.is_object() || cat.size() != 3 || !cat.contains("version") ||
        !cat.contains("generation") || !cat.contains("lessons") ||
        !is_strict_int(cat["version"]) || cat["version"].get<int64_t>() != 1 ||
        !is_strict_int(cat["generation"]) || cat["generation"].get<int64_t>() < 0 ||
        !cat["lessons"].is_object()) {
        throw std::invalid_argument("Unsupported portable catalog");
    }
    const json &lessons = cat["lessons"];
    if (lessons.empty() || lessons.size() > kMaxEntries / 4)
        throw std::invalid_argument("Invalid or empty portable lesson list");
    for (auto it = lessons.begin(); it != lessons.end(); ++it) {
        if (!is_valid_lesson_id(it.key()) || !it.value().is_string())
            throw std::invalid_argument("Invalid or empty portable lesson list");
    }
    return cat;
}

struct Snapshot {
    json catalog;
    std::map<std::string, std::string> versions;
    std::map<std::string, Bytes> data;
};

Snapshot build_snapshot(const fs::path &root) {
    StoreGuard store(root, 0);
    Snapshot snap;
    Bytes cat_bytes = read_safe_rel(root, kPortableCatalog);
    snap.catalog = parse_catalog_bytes(cat_bytes);
    snap.data.emplace(kPortableCatalog, std::move(cat_bytes));
    size_t total = snap.data.at(kPortableCatalog).size();

    auto add = [&](const std::string &name, const Bytes &payload) {
        auto it = snap.data.find(name);
        if (it != snap.data.end()) {
            if (it->second != payload)
                throw std::invalid_argument("Conflicting evidence dependency");
            return;
        }
        total += payload.size();
        if (total > kMaxArchive || snap.data.size() >= kMaxEntries - 1)
            throw std::invalid_argument("Portable store exceeds the bundle size limit");
        snap.data.emplace(name, payload);
    };

    // Map: base ("teaching-v1/claims/<claim_id>") -> sorted map of source_hash -> witness_hash
    std::map<std::string, std::map<Digest, Digest>> claims;

    const json &lessons = snap.catalog.at("lessons");
    int64_t cat_gen = snap.catalog.at("generation").get<int64_t>();

    for (auto it = lessons.begin(); it != lessons.end(); ++it) {
        const std::string &lesson = it.key();
        const std::string &cap_name = it.value().get_ref<const std::string &>();
        auto cap_opt = find_capability(cap_name);
        if (!cap_opt.has_value())
            throw std::invalid_argument("Missing installed verifier for " + cap_name);
        const CapabilityInfo &cap = *cap_opt;
        snap.versions[cap_name] = cap.version;

        std::string folder = std::string(kPortableRoot) + "/jobs/" + lesson;
        for (const char *fn : {"request.json", "observation.json", "result.json"}) {
            std::string rel = folder + "/" + fn;
            Bytes payload = read_safe_rel(root, rel);
            json parsed = strict_json_parse(
                std::string_view(reinterpret_cast<const char *>(payload.data()), payload.size()));
            check_no_transport_secrets(parsed);
            add(rel, payload);
        }

        const Bytes &res_bytes = snap.data.at(folder + "/result.json");
        json result = strict_json_parse(
            std::string_view(reinterpret_cast<const char *>(res_bytes.data()), res_bytes.size()));
        auto [claim_id, claim_dir] = claims_where_cpp(root, cap.claim_domain, cap.graph_id);
        (void)claim_dir;

        int64_t res_gen = 0;
        bool valid_gen = result.contains("generation") && is_strict_int(result["generation"]) &&
                         (res_gen = result["generation"].get<int64_t>(), res_gen > 0 && res_gen <= cat_gen);
        if (!result.is_object() || result.value("status", "") != "admitted" ||
            result.value("lesson_id", "") != lesson ||
            result.value("graph_id", "") != cap.graph_id ||
            result.value("verifier_version", "") != cap.version || !valid_gen ||
            result.value("capability", "") != cap_name ||
            result.value("claim_id", "") != claim_id ||
            !result.contains("source_id") || !result["source_id"].is_string()) {
            throw std::invalid_argument("Portable result disagrees with its catalog or capability");
        }

        std::string source = result["source_id"].get<std::string>();
        json st = claims_status_cpp(root, cap.claim_domain, cap.graph_id, source);
        std::string ev_id_hex = (st.contains("evidence_id") && st["evidence_id"].is_string())
                                    ? st["evidence_id"].get<std::string>()
                                    : "";
        Digest active_ev{};
        if (!st.value("active", false) || !from_hex32(ev_id_hex, active_ev))
            throw std::invalid_argument("Portable lesson has no active evidence witness");

        std::string base = "teaching-v1/claims/" + claim_id;
        json local_proof = {
            {"domain", cap.claim_domain},
            {"relation", cap.graph_id},
            {"source_id", source},
            {"teacher_id", result.at("teacher_id")},
            {"checks", result.at("checks")},
            {"challenge", nullptr},
            {"evidence",
             {{"verifier", cap.version}, {"observation", result.at("observation_sha256")}}},
        };
        std::string witness = id_of(local_proof);
        if (result.contains("evidence_id") && result["evidence_id"] != witness)
            throw std::invalid_argument("Portable result names a different evidence witness");

        std::string witness_file = base + "/" + witness + ".json";
        Bytes proof_bytes = read_safe_rel(root, witness_file);
        json proof_json = strict_json_parse(std::string_view(
            reinterpret_cast<const char *>(proof_bytes.data()), proof_bytes.size()));
        if (proof_json != local_proof)
            throw std::invalid_argument(
                "Portable evidence differs from the claimed source and observation");
        add(witness_file, proof_bytes);
        claims[base][claims_source_hash_cpp(source)] = active_ev;

        std::string graph = cap.graph_id + ".apm";
        if (snap.data.find(graph) == snap.data.end()) {
            auto record = store_lookup_cpp(store.handle, cap.contract);
            if (!record.has_value())
                throw std::invalid_argument("Missing portable graph checkpoint");
            check_no_transport_secrets(record->at("provenance"));
            add(graph, read_safe_rel(root, graph));
        }

        if (!verify_installed_cpp(root, lesson))
            throw std::invalid_argument("Independent verification did not approve installed lesson");
    }

    // Reconstruct minimal scoped index.bin containing only verified published rows.
    for (const auto &[base, rows] : claims) {
        for (const auto &[src_key, wit] : rows) {
            (void)src_key;
            if (snap.data.find(base + "/" + to_hex(wit) + ".json") == snap.data.end())
                throw std::invalid_argument("Active claim witness belongs to an unpublished lesson");
        }
        Bytes body;
        body.reserve(13 + rows.size() * 65 + 4);
        append_bytes(body, kClaimMagic, 4);
        body.push_back(0); // flags = 0 (local)
        append_u32le(body, static_cast<uint32_t>(rows.size()));
        append_u32le(body, static_cast<uint32_t>(rows.size()));
        for (const auto &[src_key, wit] : rows) {
            append_bytes(body, src_key.data(), 32);
            body.push_back(kClaimLocal);
            append_bytes(body, wit.data(), 32);
        }
        uint32_t crc = crc32_bytes(body.data(), body.size());
        append_u32le(body, crc);
        add(base + "/index.bin", body);
    }

    return snap;
}

json build_file_map(const std::map<std::string, Bytes> &data) {
    json m = json::object();
    for (const auto &[name, blob] : data) {
        m[name] = json{
            {"bytes", blob.size()},
            {"sha256", to_hex(sha256_bytes(blob.data(), blob.size()))},
        };
    }
    return m;
}

json make_receipt(const char *status, const fs::path &archive, const fs::path &store,
                  const std::string &digest, const json &cat, const json &files) {
    json lessons_arr = json::array();
    for (auto it = cat.at("lessons").begin(); it != cat.at("lessons").end(); ++it)
        lessons_arr.push_back(it.key());
    uint64_t total_bytes = 0;
    for (auto it = files.begin(); it != files.end(); ++it)
        total_bytes += it.value().at("bytes").get<uint64_t>();
    return json{
        {"status", status},
        {"archive", archive.string()},
        {"store", store.string()},
        {"sha256", digest},
        {"generation", cat.at("generation")},
        {"lessons", std::move(lessons_arr)},
        {"files", files.size()},
        {"bytes", total_bytes},
    };
}

/* ---------- Native ZIP-STORED Writer ---------- */

Bytes build_zip_stored(const std::vector<std::pair<std::string, Bytes>> &entries) {
    constexpr uint16_t kVersionMadeBy = (3u << 8) | 20u; // Unix + ZIP 2.0
    constexpr uint16_t kVersionNeeded = 20u;
    constexpr uint16_t kModTime = 0x0000u; // 00:00:00
    constexpr uint16_t kModDate = 0x0021u; // 1980-01-01 (matches Python ZipInfo default)
    constexpr uint32_t kExtAttr = (static_cast<uint32_t>(S_IFREG | 0600u)) << 16;

    Bytes out;
    struct CdRec {
        std::string name;
        uint32_t crc;
        uint32_t size;
        uint32_t offset;
    };
    std::vector<CdRec> cds;
    cds.reserve(entries.size());

    for (const auto &[name, blob] : entries) {
        if (name.size() > 0xffffu || blob.size() > kMaxFile)
            throw std::invalid_argument("Oversized portable bundle entry");
        if (out.size() > kMaxArchive)
            throw std::invalid_argument("Bundle exceeds archive byte limit");
        uint32_t local_off = static_cast<uint32_t>(out.size());
        uint32_t crc = crc32_bytes(blob.data(), blob.size());
        uint32_t sz = static_cast<uint32_t>(blob.size());
        uint16_t nlen = static_cast<uint16_t>(name.size());

        // Local file header (30 bytes + name)
        append_u32le(out, 0x04034b50u);
        append_u16le(out, kVersionNeeded);
        append_u16le(out, 0u); // flags
        append_u16le(out, 0u); // ZIP_STORED
        append_u16le(out, kModTime);
        append_u16le(out, kModDate);
        append_u32le(out, crc);
        append_u32le(out, sz);
        append_u32le(out, sz);
        append_u16le(out, nlen);
        append_u16le(out, 0u); // extra len
        append_bytes(out, name.data(), nlen);
        append_bytes(out, blob.data(), sz);

        cds.push_back({name, crc, sz, local_off});
    }

    uint32_t cd_off = static_cast<uint32_t>(out.size());
    for (const auto &c : cds) {
        uint16_t nlen = static_cast<uint16_t>(c.name.size());
        append_u32le(out, 0x02014b50u);
        append_u16le(out, kVersionMadeBy);
        append_u16le(out, kVersionNeeded);
        append_u16le(out, 0u); // flags
        append_u16le(out, 0u); // ZIP_STORED
        append_u16le(out, kModTime);
        append_u16le(out, kModDate);
        append_u32le(out, c.crc);
        append_u32le(out, c.size);
        append_u32le(out, c.size);
        append_u16le(out, nlen);
        append_u16le(out, 0u); // extra len
        append_u16le(out, 0u); // comment len
        append_u16le(out, 0u); // disk start
        append_u16le(out, 0u); // internal attr
        append_u32le(out, kExtAttr);
        append_u32le(out, c.offset);
        append_bytes(out, c.name.data(), nlen);
    }
    uint32_t cd_len = static_cast<uint32_t>(out.size()) - cd_off;

    // EOCD (22 bytes)
    append_u32le(out, 0x06054b50u);
    append_u16le(out, 0u);
    append_u16le(out, 0u);
    append_u16le(out, static_cast<uint16_t>(cds.size()));
    append_u16le(out, static_cast<uint16_t>(cds.size()));
    append_u32le(out, cd_len);
    append_u32le(out, cd_off);
    append_u16le(out, 0u);

    if (out.size() > kMaxArchive)
        throw std::invalid_argument("Bundle exceeds archive byte limit");
    return out;
}

/* ---------- Native Bounded ZIP-STORED Reader ---------- */

struct ParsedBundle {
    std::string checksum;
    json manifest;
    std::map<std::string, Bytes> data;
};

ParsedBundle read_bundle_zip(const fs::path &archive) {
    int fd = ::open(archive.c_str(), O_RDONLY | O_CLOEXEC);
    if (fd < 0)
        throw OsError(errno, "Cannot open bundle " + archive.string() + ": " + std::strerror(errno));
    struct stat st {};
    if (::fstat(fd, &st) != 0) {
        int e = errno;
        ::close(fd);
        throw OsError(e, "Cannot stat bundle " + archive.string());
    }
    if (!S_ISREG(st.st_mode) || st.st_size < static_cast<off_t>(kEocdSize) ||
        static_cast<uint64_t>(st.st_size) > kMaxArchive) {
        ::close(fd);
        throw std::invalid_argument("Invalid bundle size");
    }
    Bytes buf(static_cast<size_t>(st.st_size));
    size_t got = 0;
    while (got < buf.size()) {
        ssize_t n = ::read(fd, buf.data() + got, buf.size() - got);
        if (n < 0 && errno == EINTR) continue;
        if (n <= 0) {
            int e = n < 0 ? errno : EIO;
            ::close(fd);
            throw OsError(e, "Incomplete read of bundle");
        }
        got += static_cast<size_t>(n);
    }
    ::close(fd);

    const size_t size = buf.size();
    const uint8_t *eocd = buf.data() + (size - kEocdSize);
    uint32_t eocd_magic = read_u32le(eocd);
    uint16_t disk = read_u16le(eocd + 4);
    uint16_t start = read_u16le(eocd + 6);
    uint16_t count_here = read_u16le(eocd + 8);
    uint16_t count = read_u16le(eocd + 10);
    uint32_t cd_len = read_u32le(eocd + 12);
    uint32_t cd_off = read_u32le(eocd + 16);
    uint16_t comment = read_u16le(eocd + 20);

    if (eocd_magic != 0x06054b50u || disk != 0 || start != 0 || comment != 0 ||
        count != count_here || count < 1 || count > kMaxEntries ||
        static_cast<uint64_t>(cd_len) > static_cast<uint64_t>(count) * (46u + 240u) ||
        static_cast<uint64_t>(cd_off) + static_cast<uint64_t>(cd_len) != size - kEocdSize) {
        throw std::invalid_argument("Invalid or oversized ZIP table");
    }

    std::map<std::string, Bytes> members;
    uint64_t expanded_total = 0;
    size_t pos = cd_off;
    const size_t cd_end = static_cast<size_t>(cd_off) + static_cast<size_t>(cd_len);

    for (uint16_t idx = 0; idx < count; ++idx) {
        if (pos + 46 > cd_end)
            throw std::invalid_argument("Damaged portable bundle");
        const uint8_t *cd = buf.data() + pos;
        if (read_u32le(cd) != 0x02014b50u)
            throw std::invalid_argument("Damaged portable bundle");
        uint16_t flags = read_u16le(cd + 8);
        uint16_t comp_type = read_u16le(cd + 10);
        uint32_t crc = read_u32le(cd + 16);
        uint32_t comp_size = read_u32le(cd + 20);
        uint32_t uncomp_size = read_u32le(cd + 24);
        uint16_t name_len = read_u16le(cd + 28);
        uint16_t extra_len = read_u16le(cd + 30);
        uint16_t comment_len = read_u16le(cd + 32);
        uint32_t ext_attr = read_u32le(cd + 38);
        uint32_t local_off = read_u32le(cd + 42);

        if (pos + 46 + name_len + extra_len + comment_len > cd_end)
            throw std::invalid_argument("Damaged portable bundle");
        std::string name(reinterpret_cast<const char *>(cd + 46), name_len);
        pos += 46 + name_len + extra_len + comment_len;

        if (members.find(name) != members.end())
            throw std::invalid_argument("Missing or duplicate portable bundle member");

        uint32_t mode_type = (ext_attr >> 16) & static_cast<uint32_t>(S_IFMT);
        if (!allowed_bundle_path(name) || (!name.empty() && name.back() == '/') ||
            (flags & 1u) != 0 || comp_type != 0 || uncomp_size != comp_size ||
            uncomp_size > kMaxFile || (mode_type != 0 && mode_type != static_cast<uint32_t>(S_IFREG))) {
            throw std::invalid_argument("Unsupported or unsafe portable bundle member");
        }
        expanded_total += uncomp_size;
        if (expanded_total > kMaxArchive)
            throw std::invalid_argument("Portable bundle exceeds expanded byte limit");

        // Validate local file header & CRC
        if (static_cast<uint64_t>(local_off) + 30 > cd_off)
            throw std::invalid_argument("Damaged portable bundle");
        const uint8_t *lf = buf.data() + local_off;
        if (read_u32le(lf) != 0x04034b50u)
            throw std::invalid_argument("Damaged portable bundle");
        uint16_t lf_flags = read_u16le(lf + 6);
        uint16_t lf_comp = read_u16le(lf + 8);
        uint32_t lf_crc = read_u32le(lf + 14);
        uint32_t lf_comp_sz = read_u32le(lf + 18);
        uint32_t lf_uncomp_sz = read_u32le(lf + 22);
        uint16_t lf_name_len = read_u16le(lf + 26);
        uint16_t lf_extra_len = read_u16le(lf + 28);
        if ((lf_flags & 1u) != 0 || lf_comp != 0 || lf_name_len != name_len)
            throw std::invalid_argument("Unsupported or unsafe portable bundle member");
        if ((lf_flags & 8u) == 0) {
            if (lf_crc != crc || lf_comp_sz != comp_size || lf_uncomp_sz != uncomp_size)
                throw std::invalid_argument("Damaged portable bundle");
        }
        uint64_t name_end = static_cast<uint64_t>(local_off) + 30 + lf_name_len;
        uint64_t data_off = name_end + lf_extra_len;
        if (data_off + comp_size > cd_off)
            throw std::invalid_argument("Damaged portable bundle");
        if (std::memcmp(lf + 30, name.data(), name_len) != 0)
            throw std::invalid_argument("Damaged portable bundle");
        const uint8_t *payload_ptr = buf.data() + data_off;
        if (crc32_bytes(payload_ptr, comp_size) != crc)
            throw std::invalid_argument("Damaged portable bundle");

        members.emplace(std::move(name), Bytes(payload_ptr, payload_ptr + comp_size));
    }
    if (pos != cd_end)
        throw std::invalid_argument("Damaged portable bundle");

    auto man_it = members.find("manifest.json");
    if (man_it == members.end())
        throw std::invalid_argument("Missing or duplicate portable bundle member");

    json manifest = strict_json_parse(std::string_view(
        reinterpret_cast<const char *>(man_it->second.data()), man_it->second.size()));
    if (!manifest.is_object() || manifest.size() != 3 || !manifest.contains("schema") ||
        !manifest.contains("capabilities") || !manifest.contains("files") ||
        !manifest["schema"].is_string() || manifest["schema"].get<std::string>() != kBundleFormat ||
        !manifest["capabilities"].is_object() || !manifest["files"].is_object()) {
        throw std::invalid_argument("Invalid portable manifest");
    }

    const json &man_files = manifest["files"];
    if (man_files.size() != members.size() - 1)
        throw std::invalid_argument("Invalid portable manifest");
    for (const auto &[name, _] : members) {
        if (name == "manifest.json") continue;
        if (!man_files.contains(name))
            throw std::invalid_argument("Invalid portable manifest");
    }

    members.erase(man_it);
    if (build_file_map(members) != man_files || members.find(kPortableCatalog) == members.end())
        throw std::invalid_argument("Portable bundle checksum or coverage mismatch");

    ParsedBundle out;
    out.checksum = to_hex(sha256_bytes(buf.data(), buf.size()));
    out.manifest = std::move(manifest);
    out.data = std::move(members);
    return out;
}

void write_exclusive_0600(const fs::path &path, const Bytes &blob) {
    fs::path parent = path.parent_path();
    // Create parent chain with 0700 mode
    std::vector<fs::path> to_make;
    for (fs::path cur = parent; !cur.empty() && !fs::exists(cur); cur = cur.parent_path())
        to_make.push_back(cur);
    for (auto it = to_make.rbegin(); it != to_make.rend(); ++it) {
        if (::mkdir(it->c_str(), 0700) != 0 && errno != EEXIST)
            throw OsError(errno, "Cannot create directory " + it->string());
    }
    int fd = ::open(path.c_str(), O_CREAT | O_EXCL | O_WRONLY | O_CLOEXEC, 0600);
    if (fd < 0)
        throw OsError(errno, "Cannot create file " + path.string());
    try {
        if (::fchmod(fd, 0600) != 0)
            throw OsError(errno, "Cannot chmod " + path.string());
        size_t done = 0;
        while (done < blob.size()) {
            ssize_t n = ::write(fd, blob.data() + done, blob.size() - done);
            if (n < 0 && errno == EINTR) continue;
            if (n <= 0) throw OsError(n < 0 ? errno : EIO, "Failed writing " + path.string());
            done += static_cast<size_t>(n);
        }
        if (::fsync(fd) != 0) throw OsError(errno, "Cannot fsync " + path.string());
        if (::close(fd) != 0) {
            fd = -1;
            throw OsError(errno, "Cannot close " + path.string());
        }
    } catch (...) {
        if (fd >= 0) ::close(fd);
        throw;
    }
}

json verify_snapshot(const fs::path &root, const json &manifest,
                     const std::map<std::string, Bytes> &data) {
    Snapshot snap = build_snapshot(root);
    json ver_json = json::object();
    for (const auto &[k, v] : snap.versions) ver_json[k] = v;
    if (ver_json != manifest.at("capabilities") || snap.data != data) {
        throw std::invalid_argument(
            "Bundle includes unclaimed data or mismatched evidence/verifier versions");
    }
    return snap.catalog;
}

void fsync_tree_bottom_up(const fs::path &root) {
    std::vector<fs::path> dirs;
    dirs.push_back(root);
    for (const auto &ent : fs::recursive_directory_iterator(root)) {
        if (ent.is_directory()) dirs.push_back(ent.path());
    }
    // Sort deepest paths first
    std::sort(dirs.begin(), dirs.end(),
              [](const fs::path &a, const fs::path &b) { return a.string().size() > b.string().size(); });
    for (const auto &d : dirs) fsync_dir(d);
}

struct TempDirGuard {
    fs::path path;
    explicit TempDirGuard(const fs::path &parent, std::string_view prefix) {
        std::string tmpl = (parent / (std::string(prefix) + "XXXXXX")).string();
        std::vector<char> buf(tmpl.begin(), tmpl.end());
        buf.push_back('\0');
        char *made = ::mkdtemp(buf.data());
        if (!made)
            throw OsError(errno, "Cannot create temporary staging directory in " + parent.string());
        path = fs::path(made);
    }
    ~TempDirGuard() {
        if (!path.empty()) {
            std::error_code ec;
            fs::remove_all(path, ec);
        }
    }
    TempDirGuard(const TempDirGuard &) = delete;
    TempDirGuard &operator=(const TempDirGuard &) = delete;
};

fs::path require_canonical_destination(const fs::path &raw_dest) {
    fs::path expanded = expand_home(raw_dest.string());
    std::error_code ec;
    fs::path abs = expanded.is_absolute() ? expanded : (fs::current_path(ec) / expanded);
    if (ec) throw OsError(ec.value(), "Cannot determine current directory");
    std::string abs_str = abs.string();
    while (abs_str.size() > 1 && abs_str.back() == '/') abs_str.pop_back();
    fs::path abs_clean(abs_str);

    struct stat st {};
    if (::lstat(abs_clean.c_str(), &st) == 0 && S_ISLNK(st.st_mode))
        throw std::invalid_argument("Import destination must be a fresh canonical directory");

    fs::path resolved = fs::weakly_canonical(abs_clean, ec);
    if (ec || resolved.string() != abs_clean.string() || abs_clean == abs_clean.parent_path())
        throw std::invalid_argument("Import destination must be a fresh canonical directory");
    return abs_clean;
}

} // namespace

void check_no_transport_secrets(const json &value) {
    if (value.is_object()) {
        for (auto it = value.begin(); it != value.end(); ++it) {
            if (is_secret_key(it.key()))
                throw std::invalid_argument("Portable evidence contains transport credentials");
            check_no_transport_secrets(it.value());
        }
    } else if (value.is_array()) {
        for (const auto &el : value) check_no_transport_secrets(el);
    }
}

bool allowed_bundle_path(std::string_view name) {
    if (name.empty() || name.size() > 240) return false;
    for (char c : name) {
        if (c == '\\' || c == '\0') return false;
    }
    if (name.front() == '/' || name.back() == '/') return false;
    if (name.find("//") != std::string_view::npos) return false;

    if (name == "manifest.json" || name == kPortableCatalog) return true;

    // <64-hex>.apm
    if (name.size() == 68 && name.ends_with(".apm") && is_hex64(name.substr(0, 64)))
        return true;

    // portable-teaching-v1/jobs/<lesson>/(request|observation|result).json
    constexpr std::string_view kJobsPrefix = "portable-teaching-v1/jobs/";
    if (name.starts_with(kJobsPrefix)) {
        std::string_view rest = name.substr(kJobsPrefix.size());
        size_t slash = rest.find('/');
        if (slash == std::string_view::npos) return false;
        std::string_view lesson = rest.substr(0, slash);
        std::string_view file = rest.substr(slash + 1);
        if (!is_valid_lesson_id(lesson)) return false;
        return file == "request.json" || file == "observation.json" || file == "result.json";
    }

    // teaching-v1/claims/<64-hex>/(index.bin|<64-hex>.json)
    constexpr std::string_view kClaimsPrefix = "teaching-v1/claims/";
    if (name.starts_with(kClaimsPrefix)) {
        std::string_view rest = name.substr(kClaimsPrefix.size());
        if (rest.size() < 66 || rest[64] != '/' || !is_hex64(rest.substr(0, 64)))
            return false;
        std::string_view file = rest.substr(65);
        if (file == "index.bin") return true;
        return file.size() == 69 && file.ends_with(".json") && is_hex64(file.substr(0, 64));
    }

    return false;
}

json export_store_cpp(const fs::path &store_dir, const fs::path &archive_raw) {
    fs::path root = expand_and_resolve(store_dir.string());
    fs::path archive_exp = expand_home(archive_raw.string());
    std::error_code ec;
    fs::path archive = fs::absolute(archive_exp, ec);
    if (ec) throw OsError(ec.value(), "Cannot resolve archive path");

    if (!fs::is_regular_file(root / kPortableCatalog))
        throw std::invalid_argument("No published portable curriculum");

    fs::path arch_resolved = fs::weakly_canonical(archive, ec);
    if (!ec) {
        fs::path rel = arch_resolved.lexically_relative(root);
        if (!rel.empty() && rel.native().rfind("..", 0) != 0) {
            // arch_resolved is inside or equal to root
            if (arch_resolved == root) {
                throw std::invalid_argument(
                    "A bundle destination cannot replace a serving checkpoint or its evidence");
            }
            auto it = rel.begin();
            std::string first = (it != rel.end()) ? it->string() : "";
            size_t parts = 0;
            for (const auto &p : rel) { (void)p; ++parts; }
            if (first == kPortableRoot || first == "teaching-v1" ||
                (parts == 1 && arch_resolved.extension() == ".apm")) {
                throw std::invalid_argument(
                    "A bundle destination cannot replace a serving checkpoint or its evidence");
            }
        }
    }

    fs::create_directories(archive.parent_path(), ec);
    if (ec && !fs::is_directory(archive.parent_path()))
        throw OsError(ec.value(), "Cannot create archive directory");

    Snapshot snap;
    {
        FileLock lock(root / kPortableRoot / "publish.lock");
        if (fs::exists(root / kPortableRoot / "installing.json"))
            throw std::invalid_argument("A portable lesson installation is in progress");
        snap = build_snapshot(root);
    }

    json files = build_file_map(snap.data);
    json caps_json = json::object();
    for (const auto &[k, v] : snap.versions) caps_json[k] = v;
    json manifest_obj = {
        {"schema", kBundleFormat},
        {"capabilities", std::move(caps_json)},
        {"files", files},
    };
    Bytes manifest_bytes = bytes_of_string(compact_utf8_line(manifest_obj));

    std::vector<std::pair<std::string, Bytes>> zip_entries;
    zip_entries.reserve(1 + snap.data.size());
    zip_entries.emplace_back("manifest.json", std::move(manifest_bytes));
    for (const auto &[name, blob] : snap.data) zip_entries.emplace_back(name, blob);

    Bytes zip_blob = build_zip_stored(zip_entries);
    std::string checksum = to_hex(sha256_bytes(zip_blob.data(), zip_blob.size()));
    atomic_write_bytes(archive, ".anpm-bundle-", zip_blob.data(), zip_blob.size());
    return make_receipt("exported", archive, root, checksum, snap.catalog, files);
}

json import_store_cpp(const fs::path &archive_raw, const fs::path &destination_raw) {
    fs::path arch_exp = expand_home(archive_raw.string());
    std::error_code ec;
    fs::path archive = fs::canonical(arch_exp, ec);
    if (ec)
        throw OsError(ec.value(), "Cannot resolve bundle archive: " + archive_raw.string());

    fs::path destination = require_canonical_destination(destination_raw);

    ParsedBundle bundle = read_bundle_zip(archive);
    json catalog = parse_catalog_bytes(bundle.data.at(kPortableCatalog));

    std::set<std::string> needed_caps;
    for (auto it = catalog.at("lessons").begin(); it != catalog.at("lessons").end(); ++it)
        needed_caps.insert(it.value().get<std::string>());

    json local_versions = json::object();
    for (const auto &cap_name : needed_caps) {
        auto cap_opt = find_capability(cap_name);
        if (!cap_opt.has_value())
            throw std::invalid_argument(
                "An installed verifier is missing or has a different version");
        local_versions[cap_name] = cap_opt->version;
    }
    if (local_versions != bundle.manifest.at("capabilities"))
        throw std::invalid_argument("An installed verifier is missing or has a different version");

    fs::create_directories(destination.parent_path(), ec);
    if (ec && !fs::is_directory(destination.parent_path()))
        throw OsError(ec.value(), "Cannot create destination parent directory");

    Bytes marker = bytes_of_string(
        compact_utf8_line(json{{"schema", kBundleFormat}, {"sha256", bundle.checksum}}));

    if (fs::exists(destination)) {
        bool occupied = !fs::is_directory(destination) || !fs::is_empty(destination);
        if (occupied) {
            if (!fs::is_regular_file(destination / kPortableMarker))
                throw std::invalid_argument("A fresh destination is required");
            try {
                if (read_safe_rel(destination, kPortableMarker) != marker)
                    throw std::invalid_argument("A fresh destination is required");
                for (const auto &[k, payload] : bundle.data) {
                    if (read_safe_rel(destination, k) != payload)
                        throw std::invalid_argument("A fresh destination is required");
                }
            } catch (const std::invalid_argument &) {
                throw std::invalid_argument("A fresh destination is required");
            }
            verify_snapshot(destination, bundle.manifest, bundle.data);
            return make_receipt("already_installed", archive, destination, bundle.checksum, catalog,
                                bundle.manifest.at("files"));
        }
    }

    TempDirGuard work(destination.parent_path(), ".anpm-import-");
    fs::path stage = work.path / "store";
    for (const auto &[name, blob] : bundle.data) write_exclusive_0600(stage / name, blob);
    verify_snapshot(stage, bundle.manifest, bundle.data);
    write_exclusive_0600(stage / kPortableMarker, marker);
    fsync_tree_bottom_up(stage);
    if (::rename(stage.c_str(), destination.c_str()) != 0)
        throw OsError(errno, "Cannot install staged store into " + destination.string());
    fsync_dir(destination.parent_path());
    return make_receipt("imported", archive, destination, bundle.checksum, catalog,
                        bundle.manifest.at("files"));
}

} // namespace anpm::portable_detail

extern "C" {

using namespace anpm::portable_detail;

int anpm_portable_no_transport_secrets(const char *json_str) {
    clear_error();
    try {
        if (!json_str) throw std::invalid_argument("Null argument");
        json j = strict_json_parse(json_str);
        check_no_transport_secrets(j);
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_portable_export_store(const char *store_path, const char *archive_path,
                               char **receipt_json_out) {
    clear_error();
    try {
        if (!store_path || !archive_path || !receipt_json_out)
            throw std::invalid_argument("Null argument");
        json receipt = export_store_cpp(fs::path(store_path), fs::path(archive_path));
        *receipt_json_out = dup_string(receipt.dump());
        return 1;
    } catch (const OsError &e) {
        set_error(e.what(), e.err);
        return -1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_portable_import_store(const char *archive_path, const char *destination_dir,
                               char **receipt_json_out) {
    clear_error();
    try {
        if (!archive_path || !destination_dir || !receipt_json_out)
            throw std::invalid_argument("Null argument");
        json receipt = import_store_cpp(fs::path(archive_path), fs::path(destination_dir));
        *receipt_json_out = dup_string(receipt.dump());
        return 1;
    } catch (const OsError &e) {
        set_error(e.what(), e.err);
        return -1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

} // extern "C"
