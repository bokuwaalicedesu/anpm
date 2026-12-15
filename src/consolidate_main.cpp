#include "anpm/graph_codec.h"
#include "anpm/ram_guard.h"
#include "anpm/sleep.h"
#include "anpm/store.h"

#include <nlohmann/json.hpp>

#include <cerrno>
#include <cstdlib>
#include <cstring>
#include <fcntl.h>
#include <filesystem>
#include <iostream>
#include <string>
#include <sys/utsname.h>
#include <unistd.h>
#include <vector>

namespace fs = std::filesystem;
using json = nlohmann::json;

namespace {

bool is_wsl() {
    struct utsname u {};
    if (::uname(&u) != 0) return false;
    std::string rel(u.release);
    for (char &c : rel) c = static_cast<char>(std::tolower(static_cast<unsigned char>(c)));
    return rel.find("microsoft") != std::string::npos;
}

fs::path resolve_user_path(const std::string &raw) {
    std::string s = raw;
    if (!s.empty() && s[0] == '~' && (s.size() == 1 || s[1] == '/')) {
        const char *home = std::getenv("HOME");
        if (home && *home) s = std::string(home) + s.substr(1);
    }
    std::error_code ec;
    fs::path p = fs::weakly_canonical(fs::absolute(fs::path(s), ec), ec);
    if (ec) p = fs::path(s).lexically_normal();
    return p;
}

std::vector<std::string> parts_of(const fs::path &p) {
    std::vector<std::string> out;
    for (const auto &part : p.lexically_normal()) out.push_back(part.string());
    while (!out.empty() && out.back().empty()) out.pop_back();
    return out;
}

bool is_relative_to(const fs::path &file, const fs::path &dir) {
    auto a = parts_of(file);
    auto b = parts_of(dir);
    if (a.size() < b.size()) return false;
    for (size_t i = 0; i < b.size(); ++i)
        if (a[i] != b[i]) return false;
    return true;
}

bool protected_output(const fs::path &file, const fs::path &source) {
    fs::path rf = resolve_user_path(file.string());
    fs::path rs = resolve_user_path(source.string());
    if (is_relative_to(rf, rs)) return true;
    const char *env = std::getenv("ANPM_CHECKPOINT_DIR");
    fs::path ckpt = (env && *env) ? resolve_user_path(env)
                                  : resolve_user_path("~/.local/state/anpm/pathways");
    return is_relative_to(rf, ckpt);
}

int ram_check_cb(void *) {
    int include_wsl = is_wsl() ? 1 : 0;
    if (const char *env = std::getenv("ANPM_RAM_GUARD_SKIP_HOST");
        env && (std::strcmp(env, "1") == 0 || std::strcmp(env, "true") == 0)) {
        include_wsl = 0;
    }
    char *out = nullptr;
    int rc = anpm_ram_require_headroom(10, include_wsl, &out);
    if (rc == 1) {
        if (out) anpm_store_free(out);
        return 0;
    }
    if (out) {
        try {
            json err = json::parse(out);
            std::cerr << err.value("message", "Low RAM headroom") << "\n";
        } catch (...) {
            std::cerr << "Low RAM headroom\n";
        }
        anpm_store_free(out);
    } else {
        std::cerr << anpm_store_last_error() << "\n";
    }
    return ANPM_SLEEP_ERR_LOW_MEMORY;
}

bool write_report_atomic(const fs::path &dest, const std::string &payload) {
    std::error_code ec;
    fs::path parent = dest.parent_path();
    if (!parent.empty()) fs::create_directories(parent, ec);
    std::string tmpl = (parent.empty() ? fs::path(".") : parent).string() + "/.report-XXXXXX";
    std::vector<char> buf(tmpl.begin(), tmpl.end());
    buf.push_back('\0');
    int fd = ::mkstemp(buf.data());
    if (fd < 0) {
        std::cerr << "Failed creating temporary report file: " << std::strerror(errno) << "\n";
        return false;
    }
    fs::path temp(buf.data());
    size_t pos = 0;
    while (pos < payload.size()) {
        ssize_t n = ::write(fd, payload.data() + pos, payload.size() - pos);
        if (n < 0 && errno == EINTR) continue;
        if (n <= 0) {
            std::cerr << "Failed writing report: " << std::strerror(errno) << "\n";
            ::close(fd);
            fs::remove(temp, ec);
            return false;
        }
        pos += static_cast<size_t>(n);
    }
    if (::fsync(fd) != 0) {
        std::cerr << "Failed syncing report: " << std::strerror(errno) << "\n";
        ::close(fd);
        fs::remove(temp, ec);
        return false;
    }
    ::close(fd);
    if (::rename(temp.c_str(), dest.c_str()) != 0) {
        std::cerr << "Failed moving report into place: " << std::strerror(errno) << "\n";
        fs::remove(temp, ec);
        return false;
    }
    int dfd = ::open((parent.empty() ? fs::path(".") : parent).c_str(),
                     O_RDONLY | O_DIRECTORY | O_CLOEXEC);
    if (dfd >= 0) {
        int frc = ::fsync(dfd);
        (void)frc;
        ::close(dfd);
    }
    return true;
}

void print_usage(std::ostream &os) {
    os << "usage: anpm-consolidate [--store STORE] [--output OUTPUT]\n\n"
       << "Scan an ANPM store read-only and report candidate layouts. No inference or publication.\n\n"
       << "options:\n"
       << "  -h, --help       show this help message and exit\n"
       << "  --store STORE    checkpoint store directory (default: ~/.local/state/anpm/pathways)\n"
       << "  --output OUTPUT  write outside the store (default: stdout)\n";
}

} // namespace

int main(int argc, char **argv) {
    fs::path store_path = resolve_user_path("~/.local/state/anpm/pathways");
    bool has_output = false;
    fs::path output_path;

    for (int i = 1; i < argc; ++i) {
        std::string arg(argv[i]);
        if (arg == "-h" || arg == "--help") {
            print_usage(std::cout);
            return 0;
        } else if (arg == "--store") {
            if (i + 1 >= argc) {
                std::cerr << "error: --store requires a path argument\n";
                return 2;
            }
            store_path = resolve_user_path(argv[++i]);
        } else if (arg.rfind("--store=", 0) == 0) {
            store_path = resolve_user_path(arg.substr(8));
        } else if (arg == "--output") {
            if (i + 1 >= argc) {
                std::cerr << "error: --output requires a path argument\n";
                return 2;
            }
            output_path = resolve_user_path(argv[++i]);
            has_output = true;
        } else if (arg.rfind("--output=", 0) == 0) {
            output_path = resolve_user_path(arg.substr(9));
            has_output = true;
        } else {
            std::cerr << "error: unrecognized argument: " << arg << "\n";
            print_usage(std::cerr);
            return 2;
        }
    }

    if (has_output && protected_output(output_path, store_path)) {
        std::cerr << "Report output must be outside the source directory\n";
        return 2;
    }

    if (ram_check_cb(nullptr) != 0) return 1;

    char *report_c = nullptr;
    int rc = anpm_sleep_scan(store_path.c_str(), ram_check_cb, nullptr, &report_c);
    if (rc < 0 || !report_c) {
        std::cerr << "anpm-consolidate error: " << anpm_sleep_last_error() << "\n";
        return 1;
    }
    json report = json::parse(report_c);
    anpm_sleep_free(report_c);

    if (ram_check_cb(nullptr) != 0) return 1;

    std::string formatted = report.dump(2) + "\n";
    if (!has_output) {
        std::cout << formatted;
        return 0;
    }
    if (protected_output(output_path, store_path)) {
        std::cerr << "Report output must be outside the source directory\n";
        return 2;
    }
    return write_report_atomic(output_path, formatted) ? 0 : 1;
}
