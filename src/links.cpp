#include "anpm/links.h"
#include "store_internal.hpp"

#include <algorithm>
#include <cerrno>
#include <cstring>
#include <fcntl.h>
#include <filesystem>
#include <map>
#include <mutex>
#include <set>
#include <sys/stat.h>
#include <unistd.h>
#include <unordered_map>

namespace anpm::store_detail {
namespace {

namespace fs = std::filesystem;

constexpr std::string_view AUTO_PREFIX = "expr.v1.";
constexpr std::string_view ACTIVE_NAME = "active-expressions.bin";

struct LinkRec {
    std::string parent;
    std::string target;
    std::string role;
    std::string input_type;
    std::string output_type;
    bool operator==(const LinkRec &) const = default;
};

Bytes pack_link_cpp(const LinkRec &link) {
    Digest p{}, t{};
    if (!from_hex_digest(link.parent, p) || !from_hex_digest(link.target, t))
        throw std::invalid_argument("Invalid context reference");
    if (link.parent == link.target)
        throw std::invalid_argument("Invalid context reference");
    for (const auto *s : {&link.role, &link.input_type, &link.output_type}) {
        if (s->empty() || s->size() >= 256)
            throw std::invalid_argument("Invalid context reference");
    }
    Bytes body;
    body.reserve(4 + 32 + 32 + 3 + link.role.size() + link.input_type.size() +
                 link.output_type.size() + 4);
    body.insert(body.end(), {'A', 'C', 'L', '1'});
    body.insert(body.end(), p.begin(), p.end());
    body.insert(body.end(), t.begin(), t.end());
    body.push_back(static_cast<uint8_t>(link.role.size()));
    body.push_back(static_cast<uint8_t>(link.input_type.size()));
    body.push_back(static_cast<uint8_t>(link.output_type.size()));
    body.insert(body.end(), link.role.begin(), link.role.end());
    body.insert(body.end(), link.input_type.begin(), link.input_type.end());
    body.insert(body.end(), link.output_type.begin(), link.output_type.end());
    append_u32le(body, crc32_bytes(body.data(), body.size()));
    return body;
}

LinkRec unpack_link_cpp(const uint8_t *data, size_t len) {
    if (!data || len < 75)
        throw std::invalid_argument("Incomplete context reference");
    const size_t end = len - 4;
    const uint8_t l0 = data[68], l1 = data[69], l2 = data[70];
    if (std::memcmp(data, "ACL1", 4) != 0 ||
        static_cast<size_t>(71) + l0 + l1 + l2 != end ||
        read_u32le(data + end) != crc32_bytes(data, end))
        throw std::invalid_argument("Invalid context reference");
    LinkRec link;
    link.parent = to_hex(data + 4, 32);
    link.target = to_hex(data + 36, 32);
    size_t at = 71;
    link.role.assign(reinterpret_cast<const char *>(data + at), l0);
    at += l0;
    link.input_type.assign(reinterpret_cast<const char *>(data + at), l1);
    at += l1;
    link.output_type.assign(reinterpret_cast<const char *>(data + at), l2);
    auto repacked = pack_link_cpp(link);
    if (repacked.size() != len || std::memcmp(repacked.data(), data, len) != 0)
        throw std::invalid_argument("Noncanonical context reference");
    return link;
}

json link_to_json(const LinkRec &l) {
    return json{
        {"parent", l.parent},
        {"target", l.target},
        {"role", l.role},
        {"input_type", l.input_type},
        {"output_type", l.output_type},
    };
}

LinkRec link_from_json(const json &j) {
    return LinkRec{
        j.at("parent").get<std::string>(),
        j.at("target").get<std::string>(),
        j.at("role").get<std::string>(),
        j.at("input_type").get<std::string>(),
        j.at("output_type").get<std::string>(),
    };
}

LinkRec read_link_file(const fs::path &p) {
    auto data = read_entire_file(p);
    if (to_hex(sha256_bytes(data.data(), data.size())) != p.stem().string())
        throw std::invalid_argument("Context reference digest mismatch");
    return unpack_link_cpp(data.data(), data.size());
}

std::set<std::string> active_set_cpp(const fs::path &store_dir) {
    const fs::path path = store_dir / "context-links" / std::string(ACTIVE_NAME);
    if (!fs::exists(path))
        return {};
    auto data = read_entire_file(path);
    if (data.size() < 36 || std::memcmp(data.data(), "AES1", 4) != 0 ||
        ((data.size() - 36) % 32) != 0)
        throw std::invalid_argument("Invalid active-expression manifest");
    auto sig = sha256_bytes(data.data(), data.size() - 32);
    if (std::memcmp(sig.data(), data.data() + data.size() - 32, 32) != 0)
        throw std::invalid_argument("Invalid active-expression manifest");
    std::set<std::string> out;
    for (size_t i = 4; i + 32 <= data.size() - 32; i += 32)
        out.insert(to_hex(data.data() + i, 32));
    return out;
}

void write_all_fd(int fd, const uint8_t *data, size_t len) {
    size_t pos = 0;
    while (pos < len) {
        ssize_t n = ::write(fd, data + pos, len - pos);
        if (n < 0 && errno == EINTR) continue;
        if (n <= 0) throw OsError(errno, "Failed writing link file");
        pos += static_cast<size_t>(n);
    }
    if (::fsync(fd) != 0)
        throw OsError(errno, "Failed syncing link file");
}

} // namespace
} // namespace anpm::store_detail

using namespace anpm::store_detail;

extern "C" {

int anpm_canonical_json(const char *raw_json, char **out_json) {
    clear_error();
    try {
        if (!raw_json || !out_json)
            throw std::invalid_argument("Null argument");
        *out_json = dup_string(canonical_json_str(raw_json));
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_contract_id(const char *contract_json, char out_hex[65]) {
    clear_error();
    try {
        if (!contract_json || !out_hex)
            throw std::invalid_argument("Null argument");
        auto hex = to_hex(sha256_sv(canonical_json_str(contract_json)));
        std::memcpy(out_hex, hex.c_str(), 65);
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_link_pack(const char *parent_hex, const char *target_hex,
                   const char *role, const char *input_type,
                   const char *output_type, uint8_t **out_bytes,
                   size_t *out_len) {
    clear_error();
    try {
        if (!parent_hex || !target_hex || !role || !input_type || !output_type ||
            !out_bytes || !out_len)
            throw std::invalid_argument("Null argument to anpm_link_pack");
        auto packed = pack_link_cpp({parent_hex, target_hex, role, input_type, output_type});
        *out_bytes = dup_bytes(packed.data(), packed.size());
        *out_len = packed.size();
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_link_unpack(const uint8_t *data, size_t len, char **out_json) {
    clear_error();
    try {
        if (!out_json) throw std::invalid_argument("Null output pointer");
        auto link = unpack_link_cpp(data, len);
        *out_json = dup_string(link_to_json(link).dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_link_remember(const char *store_dir, const char *parent_contract_json,
                       const char *role, const char *target_contract_json,
                       const char *input_type, const char *output_type,
                       anpm_commit_hook before_hook, anpm_commit_hook after_hook,
                       void *hook_ctx, char **out_link_json) {
    clear_error();
    try {
        if (!store_dir || !parent_contract_json || !role || !target_contract_json ||
            !input_type || !output_type || !out_link_json)
            throw std::invalid_argument("Null argument to anpm_link_remember");
        const fs::path root(store_dir);
        LinkRec link{
            to_hex(sha256_sv(canonical_json_str(parent_contract_json))),
            to_hex(sha256_sv(canonical_json_str(target_contract_json))),
            role,
            input_type,
            output_type,
        };
        auto payload = pack_link_cpp(link);
        const std::string stem = to_hex(sha256_bytes(payload.data(), payload.size()));
        const fs::path dir = root / "context-links";
        const fs::path path = dir / (stem + ".acl");
        ensure_directory_synced(dir);
        if (fs::is_regular_file(path)) {
            if (read_entire_file(path) != payload)
                throw std::invalid_argument("Damaged context reference");
            *out_link_json = dup_string(link_to_json(link).dump());
            return 1;
        }
        if (before_hook)
            before_hook(hook_ctx, store_dir, "", "");
        std::string tmpl = (dir / ".acl-tmp-XXXXXX").string();
        int fd = ::mkstemp(tmpl.data());
        if (fd < 0)
            throw OsError(errno, "Could not create temp context link");
        bool created = false;
        try {
            write_all_fd(fd, payload.data(), payload.size());
            ::close(fd);
            fd = -1;
            if (::link(tmpl.c_str(), path.c_str()) == 0) {
                created = true;
            } else if (errno == EEXIST) {
                created = false;
                if (read_entire_file(path) != payload)
                    throw std::invalid_argument("Conflicting context reference");
            } else {
                throw OsError(errno, "Could not link context reference");
            }
            fsync_directory(dir);
            ::unlink(tmpl.c_str());
        } catch (...) {
            if (fd >= 0) ::close(fd);
            ::unlink(tmpl.c_str());
            throw;
        }
        if (created && after_hook)
            after_hook(hook_ctx, store_dir, "Dendrite formed", path.c_str());
        *out_link_json = dup_string(link_to_json(link).dump());
        return 1;
    } catch (const OsError &e) {
        set_error(e.what(), e.err);
        return -1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_link_resolve(const char *store_dir, const char *parent_contract_json,
                      const char *role, const char *target_contract_json,
                      const char *input_type, const char *output_type) {
    clear_error();
    try {
        if (!store_dir || !parent_contract_json || !role || !target_contract_json ||
            !input_type || !output_type)
            return 0;
        const fs::path root(store_dir);
        LinkRec link{
            to_hex(sha256_sv(canonical_json_str(parent_contract_json))),
            to_hex(sha256_sv(canonical_json_str(target_contract_json))),
            role,
            input_type,
            output_type,
        };
        auto payload = pack_link_cpp(link);
        const std::string stem = to_hex(sha256_bytes(payload.data(), payload.size()));
        const fs::path path = root / "context-links" / (stem + ".acl");
        if (std::string_view(role).rfind(AUTO_PREFIX, 0) == 0) {
            auto active = active_set_cpp(root);
            if (!active.count(stem))
                return 0;
        }
        if (!fs::is_regular_file(path))
            return 0;
        return read_link_file(path) == link ? 1 : 0;
    } catch (...) {
        return 0;
    }
}

int anpm_link_inventory(const char *store_dir, char **out_json) {
    clear_error();
    try {
        if (!store_dir || !out_json)
            throw std::invalid_argument("Null argument");
        const fs::path root(store_dir);
        json links = json::array();
        json errors = json::array();
        std::set<std::string> active;
        try {
            active = active_set_cpp(root);
        } catch (const std::exception &e) {
            errors.push_back(e.what());
        }
        const fs::path dir = root / "context-links";
        if (fs::is_directory(dir)) {
            std::vector<fs::path> acl_files;
            for (const auto &it : fs::directory_iterator(dir))
                if (it.path().extension() == ".acl" && it.is_regular_file())
                    acl_files.push_back(it.path());
            std::sort(acl_files.begin(), acl_files.end());
            for (const auto &p : acl_files) {
                try {
                    auto l = read_link_file(p);
                    if (l.role.rfind(AUTO_PREFIX, 0) != 0 || active.count(p.stem().string()))
                        links.push_back(link_to_json(l));
                } catch (const std::exception &e) {
                    errors.push_back(p.filename().string() + ": " + e.what());
                }
            }
        }
        *out_json = dup_string(json{{"links", std::move(links)}, {"errors", std::move(errors)}}.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_link_matching_targets(const char *store_dir,
                               const char *parent_contract_json,
                               const char *role, const char *input_type,
                               const char *output_type, char **out_json) {
    clear_error();
    try {
        if (!store_dir || !parent_contract_json || !role || !input_type || !output_type || !out_json)
            throw std::invalid_argument("Null argument");
        const fs::path root(store_dir);
        const fs::path dir = root / "context-links";
        json out = json::array();
        if (!fs::is_directory(dir)) {
            *out_json = dup_string(out.dump());
            return 1;
        }
        const std::string parent_id = to_hex(sha256_sv(canonical_json_str(parent_contract_json)));
        std::set<std::string> active;
        try {
            active = active_set_cpp(root);
        } catch (...) {
        }
        std::vector<fs::path> acl_files;
        for (const auto &it : fs::directory_iterator(dir))
            if (it.path().extension() == ".acl" && it.is_regular_file())
                acl_files.push_back(it.path());
        std::sort(acl_files.begin(), acl_files.end());
        for (const auto &p : acl_files) {
            try {
                auto l = read_link_file(p);
                if (l.role.rfind(AUTO_PREFIX, 0) == 0 && !active.count(p.stem().string()))
                    continue;
                if (l.parent == parent_id && l.role == role &&
                    l.input_type == input_type && l.output_type == output_type)
                    out.push_back(l.target);
            } catch (...) {
            }
        }
        *out_json = dup_string(out.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_link_active_set(const char *store_dir, char **out_json) {
    clear_error();
    try {
        if (!store_dir || !out_json)
            throw std::invalid_argument("Null argument");
        auto s = active_set_cpp(fs::path(store_dir));
        json arr = json::array();
        for (const auto &k : s) arr.push_back(k);
        *out_json = dup_string(arr.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_link_publish_active(const char *store_dir, const char *links_json,
                             anpm_commit_hook before_hook,
                             anpm_commit_hook after_hook, void *hook_ctx,
                             char **out_retired_json) {
    clear_error();
    try {
        if (!store_dir || !links_json || !out_retired_json)
            throw std::invalid_argument("Null argument");
        const fs::path root(store_dir);
        const fs::path folder = root / "context-links";
        const fs::path path = folder / std::string(ACTIVE_NAME);
        std::set<std::string> desired;
        for (const auto &item : json::parse(links_json)) {
            auto packed = pack_link_cpp(link_from_json(item));
            desired.insert(to_hex(sha256_bytes(packed.data(), packed.size())));
        }
        const auto current = active_set_cpp(root);
        if (desired != current) {
            ensure_directory_synced(folder);
            if (before_hook)
                before_hook(hook_ctx, store_dir, "", "");
            Bytes body;
            body.reserve(4 + desired.size() * 32 + 32);
            body.insert(body.end(), {'A', 'E', 'S', '1'});
            for (const auto &hex_k : desired) {
                Digest d{};
                from_hex_digest(hex_k, d);
                body.insert(body.end(), d.begin(), d.end());
            }
            auto sig = sha256_bytes(body.data(), body.size());
            body.insert(body.end(), sig.begin(), sig.end());
            std::string tmpl = (folder / ".aes-tmp-XXXXXX").string();
            int fd = ::mkstemp(tmpl.data());
            if (fd < 0)
                throw OsError(errno, "Could not create temp active manifest");
            try {
                write_all_fd(fd, body.data(), body.size());
                ::close(fd);
                fd = -1;
                if (::rename(tmpl.c_str(), path.c_str()) != 0)
                    throw OsError(errno, "Could not replace active manifest");
                fsync_directory(folder);
            } catch (...) {
                if (fd >= 0) ::close(fd);
                ::unlink(tmpl.c_str());
                throw;
            }
        }
        json retired = json::array();
        if (fs::is_directory(folder)) {
            const fs::path superseded = folder / "superseded";
            for (const auto &it : fs::directory_iterator(folder)) {
                if (it.path().extension() != ".acl" || !it.is_regular_file())
                    continue;
                const std::string stem = it.path().stem().string();
                if (desired.count(stem))
                    continue;
                try {
                    auto l = read_link_file(it.path());
                    if (l.role.rfind(AUTO_PREFIX, 0) == 0) {
                        ensure_directory_synced(superseded);
                        fs::rename(it.path(), superseded / it.path().filename());
                        retired.push_back(stem);
                    }
                } catch (...) {
                }
            }
            if (!retired.empty()) {
                fsync_directory(superseded);
                fsync_directory(folder);
            }
        }
        if (desired != current && after_hook)
            after_hook(hook_ctx, store_dir, "Active dendrites changed", path.c_str());
        *out_retired_json = dup_string(retired.dump());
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
