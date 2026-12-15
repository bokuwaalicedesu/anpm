#include "anpm/maintenance.h"
#include "anpm/graph_codec.h"
#include "anpm/ram_guard.h"
#include "anpm/store.h"
#include "anpm/transport.h"
#include "anpm/workers.h"

#include <nlohmann/json.hpp>

#include <algorithm>
#include <cctype>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <sstream>
#include <string>
#include <sys/utsname.h>
#include <vector>

namespace fs = std::filesystem;
using json = nlohmann::json;

namespace {

bool is_wsl_host() {
    struct utsname u {};
    if (::uname(&u) != 0) return false;
    std::string rel(u.release);
    for (char &c : rel) c = static_cast<char>(std::tolower(static_cast<unsigned char>(c)));
    return rel.find("microsoft") != std::string::npos;
}

std::string default_store() {
    if (const char *env = std::getenv("ANPM_CHECKPOINT_DIR"); env && *env) {
        return std::string(env);
    }
    if (const char *xdg = std::getenv("XDG_STATE_HOME"); xdg && *xdg) {
        return (fs::path(xdg) / "anpm" / "pathways").string();
    }
    if (const char *home = std::getenv("HOME"); home && *home) {
        return (fs::path(home) / ".local" / "state" / "anpm" / "pathways").string();
    }
    return "~/.local/state/anpm/pathways";
}

bool check_ram_headroom(int floor_pct, std::string &err_out, json *snap_out = nullptr) {
    int include_wsl = is_wsl_host() ? 1 : 0;
    if (const char *env = std::getenv("ANPM_RAM_GUARD_SKIP_HOST");
        env && (std::strcmp(env, "1") == 0 || std::strcmp(env, "true") == 0)) {
        include_wsl = 0;
    }
    char *out = nullptr;
    int rc = anpm_ram_require_headroom(floor_pct, include_wsl, &out);
    if (rc == 1) {
        if (out) {
            if (snap_out) {
                try { *snap_out = json::parse(out); } catch (...) {}
            }
            anpm_store_free(out);
        }
        return true;
    }
    if (out) {
        try {
            json e = json::parse(out);
            err_out = e.value("message", "Available RAM reached reserve.");
        } catch (...) {
            err_out = out;
        }
        anpm_store_free(out);
    } else {
        err_out = anpm_store_last_error();
    }
    return false;
}

std::string read_text_source(const std::string &path_or_dash) {
    if (path_or_dash == "-") {
        std::ostringstream oss;
        oss << std::cin.rdbuf();
        return oss.str();
    }
    std::ifstream ifs(path_or_dash, std::ios::binary);
    if (!ifs) {
        throw std::runtime_error("Cannot open input file: " + path_or_dash);
    }
    std::ostringstream oss;
    oss << ifs.rdbuf();
    return oss.str();
}

void print_json(const char *raw) {
    if (!raw) return;
    try {
        json j = json::parse(raw);
        std::cout << j.dump(2, ' ', false) << "\n";
    } catch (...) {
        std::cout << raw << "\n";
    }
}

void print_usage(std::ostream &os) {
    os << "usage: anpm-train [options] [-- supervised-command ...]\n\n"
       << "Native C++20 ANPM router worker, teaching agenda, curriculum trainer, and evidence auditor.\n\n"
       << "options:\n"
       << "  -h, --help                   show this help message and exit\n"
       << "  --store DIR                  checkpoint store directory (default: ~/.local/state/anpm/pathways)\n"
       << "  --once                       run one bounded router teaching batch\n"
       << "  --daemon                     run continuous router worker with lock and heartbeat\n"
       << "  --max-cycles N               cap daemon cycles (0 = until idle/signal)\n"
       << "  --poll-ms N                  daemon poll interval in ms (default: 200)\n"
       << "  --status                     inspect router queue and bank status\n"
       << "  --work-id HEX                inspect a single 64-hex router work item with --status\n"
       << "  --revisit [VERSION]          run archive review revisits (default: all)\n"
       << "  --agenda                     inspect teaching agenda queues and five-W coverage\n"
       << "  --curriculum MANIFEST        run numerical curriculum trainer from anpm.curriculum.v1 JSON\n"
       << "  --journal DIR                override curriculum journal directory\n"
       << "  --endpoint URL               override local native teacher endpoint URL\n"
       << "  --retry-failed               retry failed curriculum compilation jobs using saved answers\n"
       << "  --phase3-batch FILE          run Phase 3 external-stimuli training batch\n"
       << "  --out DIR                    output directory for --phase3-batch\n"
       << "  --queue-only                 queue answer evidence for later manual review (--phase3-batch)\n"
       << "  --review-timeout SEC         review wait timeout for --phase3-batch (default: 300)\n"
       << "  --evidence-audit             run read-only cryptographic provenance & tamper audit\n"
       << "  --archive DIR                optional desktop-study archive directory for --evidence-audit\n"
       << "  --verify PATH_OR_ID          verify a single evidence artifact or checkpoint ID\n"
       << "  --component-study FILE       run component curriculum study from item JSON (or - for stdin)\n"
       << "  --boundary-study FILE        run boundary curriculum study from item JSON (or - for stdin)\n"
       << "  --ram-guard                  enforce physical RAM headroom (or supervise command after --)\n"
       << "  --ram-report FILE            optional JSON stop report path when supervising with --ram-guard --\n"
       << "  --ram-floor PCT              RAM reserve floor percentage (default: 10)\n";
}

} // namespace

int main(int argc, char **argv) {
#ifdef ANPM_V2
    anpm_attach_learning_thread();
#endif
    std::string store = default_store();
    bool do_once = false;
    bool do_daemon = false;
    bool do_status = false;
    bool do_agenda = false;
    bool do_evidence_audit = false;
    bool do_ram_guard = false;
    bool do_revisit = false;
    bool retry_failed = false;
    bool include_records = false;
    bool allow_manual = false, queue_only = false;
    int max_cycles = 0;
    int poll_ms = 200;
    int review_timeout = 300;
    int ram_floor = 10;

    std::string work_id;
    std::string revisit_version = "all";
    std::string curriculum_path;
    std::string journal_path;
    std::string endpoint_url;
    std::string phase3_path;
    std::string out_dir;
    std::string archive_dir;
    std::string verify_target;
    std::string component_item_path;
    std::string boundary_item_path;
    std::string ram_report_path;
    std::vector<std::string> supervised_cmd;

    auto need_arg = [&](int &i, const char *flag) -> std::string {
        if (i + 1 >= argc) {
            std::cerr << "error: " << flag << " requires a value\n";
            std::exit(2);
        }
        return std::string(argv[++i]);
    };

    for (int i = 1; i < argc; ++i) {
        std::string arg(argv[i]);
        if (arg == "--") {
            for (int j = i + 1; j < argc; ++j) supervised_cmd.emplace_back(argv[j]);
            break;
        } else if (arg == "-h" || arg == "--help") {
            print_usage(std::cout);
            return 0;
        } else if (arg == "--store") {
            store = need_arg(i, "--store");
        } else if (arg.rfind("--store=", 0) == 0) {
            store = arg.substr(8);
        } else if (arg == "--once") {
            do_once = true;
        } else if (arg == "--daemon") {
            do_daemon = true;
        } else if (arg == "--max-cycles") {
            max_cycles = std::atoi(need_arg(i, "--max-cycles").c_str());
        } else if (arg == "--poll-ms") {
            poll_ms = std::atoi(need_arg(i, "--poll-ms").c_str());
        } else if (arg == "--status") {
            do_status = true;
        } else if (arg == "--work-id") {
            work_id = need_arg(i, "--work-id");
        } else if (arg == "--revisit") {
            do_revisit = true;
            if (i + 1 < argc && argv[i + 1][0] != '-') {
                revisit_version = argv[++i];
            }
        } else if (arg == "--agenda") {
            do_agenda = true;
        } else if (arg == "--curriculum") {
            curriculum_path = need_arg(i, "--curriculum");
        } else if (arg.rfind("--curriculum=", 0) == 0) {
            curriculum_path = arg.substr(13);
        } else if (arg == "--journal") {
            journal_path = need_arg(i, "--journal");
        } else if (arg == "--endpoint") {
            endpoint_url = need_arg(i, "--endpoint");
        } else if (arg == "--retry-failed") {
            retry_failed = true;
        } else if (arg == "--phase3-batch") {
            phase3_path = need_arg(i, "--phase3-batch");
        } else if (arg == "--out") {
            out_dir = need_arg(i, "--out");
        } else if (arg == "--review-timeout") {
            review_timeout = std::atoi(need_arg(i, "--review-timeout").c_str());
        } else if (arg == "--queue-only") {
            queue_only = true;
        } else if (arg == "--allow-manual") {
            allow_manual = true;
        } else if (arg == "--evidence-audit") {
            do_evidence_audit = true;
        } else if (arg == "--archive") {
            archive_dir = need_arg(i, "--archive");
        } else if (arg == "--include-records") {
            include_records = true;
        } else if (arg == "--verify") {
            verify_target = need_arg(i, "--verify");
        } else if (arg == "--component-study") {
            component_item_path = need_arg(i, "--component-study");
        } else if (arg == "--boundary-study") {
            boundary_item_path = need_arg(i, "--boundary-study");
        } else if (arg == "--ram-guard") {
            do_ram_guard = true;
        } else if (arg == "--ram-report") {
            ram_report_path = need_arg(i, "--ram-report");
        } else if (arg == "--ram-floor") {
            ram_floor = std::max(10, std::atoi(need_arg(i, "--ram-floor").c_str()));
        } else {
            std::cerr << "error: unrecognized argument: " << arg << "\n";
            print_usage(std::cerr);
            return 2;
        }
    }

    /* Supervised subprocess mode via libanpm_transport.so anpm_supervise_command_ex */
    if (do_ram_guard && !supervised_cmd.empty()) {
        std::vector<const char *> cargv;
        cargv.reserve(supervised_cmd.size());
        for (const auto &s : supervised_cmd) cargv.push_back(s.c_str());
        int exit_code = 1;
        char *rep_c = nullptr;
        int include_wsl = is_wsl_host() ? 1 : 0;
        if (const char *env = std::getenv("ANPM_RAM_GUARD_SKIP_HOST");
            env && (std::strcmp(env, "1") == 0 || std::strcmp(env, "true") == 0)) {
            include_wsl = 0;
        }
        int rc = anpm_supervise_command_ex(
            cargv.data(), cargv.size(),
            ram_report_path.empty() ? nullptr : ram_report_path.c_str(),
            0.25, ram_floor, include_wsl, nullptr, nullptr, &exit_code, &rep_c);
        if (rep_c) anpm_transport_free(rep_c);
        if (rc != 1) {
            std::cerr << "anpm-train supervisor error: " << anpm_transport_last_error() << "\n";
            return 1;
        }
        return exit_code;
    }

    bool has_action = do_once || do_daemon || do_status || do_revisit || do_agenda ||
                      do_evidence_audit || !curriculum_path.empty() || !phase3_path.empty() ||
                      !verify_target.empty() || !component_item_path.empty() ||
                      !boundary_item_path.empty();

    if (do_ram_guard) {
        std::string err;
        json snap;
        if (!check_ram_headroom(ram_floor, err, &snap)) {
            std::cerr << "anpm-train RAM guard blocked: " << err << "\n";
            return 75;
        }
        if (!has_action) {
            json out = {{"status", "ok"}, {"floor_percent", ram_floor}, {"snapshot", snap}};
            std::cout << out.dump(2, ' ', false) << "\n";
            return 0;
        }
    }

    if (!has_action) {
        print_usage(std::cerr);
        return 2;
    }

    int exit_rc = 0;
    try {
        if (do_status) {
            char *out = nullptr;
            int rc = anpm_router_cycle_status(store.c_str(),
                                              work_id.empty() ? nullptr : work_id.c_str(), &out);
            if (rc == 1 && out) {
                print_json(out);
                anpm_workers_free(out);
            } else if (rc == 0) {
                std::cout << "null\n";
            } else {
                std::cerr << "anpm-train --status error: " << anpm_workers_last_error() << "\n";
                return 1;
            }
        }
        if (do_agenda) {
            char *out = nullptr;
            int rc = anpm_agenda_status(store.c_str(), &out);
            if (rc == 1 && out) {
                print_json(out);
                anpm_workers_free(out);
            } else {
                std::cerr << "anpm-train --agenda error: " << anpm_workers_last_error() << "\n";
                return 1;
            }
        }
        if (do_revisit) {
            char *out = nullptr;
            int rc = anpm_router_cycle_revisit(store.c_str(), revisit_version.c_str(), &out);
            if (rc == 1 && out) {
                print_json(out);
                anpm_workers_free(out);
            } else {
                std::cerr << "anpm-train --revisit error: " << anpm_workers_last_error() << "\n";
                return 1;
            }
        }
        if (do_once) {
            char *out = nullptr;
            int rc = anpm_router_cycle_run_once(store.c_str(), nullptr, nullptr, nullptr, &out);
            if (rc == 1 && out) {
                print_json(out);
                anpm_workers_free(out);
            } else {
                std::cerr << "anpm-train --once error: " << anpm_workers_last_error() << "\n";
                return 1;
            }
        }
        if (do_daemon) {
            json opts = {
                {"max_cycles", max_cycles},
                {"poll_interval_ms", poll_ms},
                {"exit_when_idle", max_cycles > 0}
            };
            char *out = nullptr;
            int rc = anpm_router_cycle_run_worker(store.c_str(), opts.dump().c_str(),
                                                  nullptr, nullptr, &out);
            if (rc == 1 && out) {
                print_json(out);
                anpm_workers_free(out);
            } else {
                std::cerr << "anpm-train --daemon error: " << anpm_workers_last_error() << "\n";
                return 1;
            }
        }
        if (!curriculum_path.empty()) {
            json opts = {{"retry_failed", retry_failed}};
            if (!journal_path.empty()) opts["journal"] = journal_path;
            if (!endpoint_url.empty()) opts["endpoint"] = endpoint_url;
            char *out = nullptr;
            int rc = anpm_curriculum_run(store.c_str(), curriculum_path.c_str(),
                                         opts.dump().c_str(), nullptr, nullptr, &out);
            if (rc == 1 && out) {
                json res = json::parse(out);
                print_json(out);
                anpm_workers_free(out);
                if (!res.value("success", false)) exit_rc = 1;
            } else {
                std::cerr << "anpm-train --curriculum error: " << anpm_workers_last_error() << "\n";
                return 1;
            }
        }
        if (!phase3_path.empty()) {
            if (out_dir.empty()) {
                std::cerr << "error: --phase3-batch requires --out DIR\n";
                return 2;
            }
            json opts = {
                {"review_timeout_s", review_timeout},
                {"allow_manual", allow_manual || queue_only}, {"queue_only", queue_only}
            };
            char *out = nullptr;
            int rc = anpm_phase3_batch_run(store.c_str(), phase3_path.c_str(), out_dir.c_str(),
                                           opts.dump().c_str(), nullptr, nullptr, &out);
            if (rc == 1 && out) {
                print_json(out);
                anpm_workers_free(out);
            } else {
                std::cerr << "anpm-train --phase3-batch error: " << anpm_workers_last_error() << "\n";
                return 1;
            }
        }
        if (!component_item_path.empty()) {
            std::string body = read_text_source(component_item_path);
            char *out = nullptr;
            int rc = anpm_component_curriculum_study(store.c_str(), body.c_str(),
                                                     nullptr, nullptr, &out);
            if (rc == 1 && out) {
                print_json(out);
                anpm_workers_free(out);
            } else {
                std::cerr << "anpm-train --component-study error: " << anpm_workers_last_error() << "\n";
                return 1;
            }
        }
        if (!boundary_item_path.empty()) {
            std::string body = read_text_source(boundary_item_path);
            char *out = nullptr;
            int rc = anpm_boundary_curriculum_study(store.c_str(), body.c_str(),
                                                    nullptr, nullptr, &out);
            if (rc == 1 && out) {
                print_json(out);
                anpm_workers_free(out);
            } else {
                std::cerr << "anpm-train --boundary-study error: " << anpm_workers_last_error() << "\n";
                return 1;
            }
        }
        if (!verify_target.empty()) {
            char *out = nullptr;
            int rc = anpm_evidence_verify_record(store.c_str(), verify_target.c_str(), &out);
            if (rc >= 0 && out) {
                print_json(out);
                anpm_workers_free(out);
                if (rc == 0) exit_rc = 1;
            } else {
                std::cerr << "anpm-train --verify error: " << anpm_workers_last_error() << "\n";
                return 1;
            }
        }
        if (do_evidence_audit) {
            json opts = {{"include_records", include_records}};
            if (!archive_dir.empty()) opts["archive_dir"] = archive_dir;
            char *out = nullptr;
            int rc = anpm_evidence_audit_store(store.c_str(), opts.dump().c_str(), &out);
            if (rc == 1 && out) {
                json res = json::parse(out);
                print_json(out);
                anpm_workers_free(out);
                if (!res.value("valid", false)) exit_rc = 1;
            } else {
                std::cerr << "anpm-train --evidence-audit error: " << anpm_workers_last_error() << "\n";
                return 1;
            }
        }
    } catch (const std::exception &e) {
        std::cerr << "anpm-train error: " << e.what() << "\n";
        return 1;
    }

    if (do_ram_guard) {
        std::string err;
        if (!check_ram_headroom(ram_floor, err)) {
            std::cerr << "anpm-train RAM guard post-check failed: " << err << "\n";
            return 75;
        }
    }
    return exit_rc;
}
