#include "grounded_internal.hpp"

#include <fcntl.h>
#include <poll.h>
#include <signal.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <unistd.h>

#include <algorithm>
#include <cmath>
#include <cstdlib>
#include <cstring>
#include <map>
#include <set>
#include <tuple>
#include <unordered_map>

extern char **environ;

namespace anpm::grounded_detail {

/* ==================== Image / OCR Input Helpers ==================== */

std::vector<OcrLine> parse_ocr_lines_json(const json &j) {
    if (!j.is_array()) throw GuardError("OCR lines must be a JSON array");
    std::vector<OcrLine> out;
    out.reserve(j.size());
    for (const auto &item : j) {
        if (!item.is_object() || !item.contains("text") || !item["text"].is_string()) {
            throw GuardError("Invalid OCR line object");
        }
        OcrLine l;
        l.text = item["text"].get<std::string>();
        if (item.contains("bounds") && item["bounds"].is_array() && item["bounds"].size() == 4) {
            /* [left, top, right, bottom] (moc_grounded_desktop / moc_grounded_dendrites format) */
            l.left = item["bounds"][0].get<int>();
            l.top = item["bounds"][1].get<int>();
            l.right = item["bounds"][2].get<int>();
            l.bottom = item["bounds"][3].get<int>();
        } else {
            l.left = item.value("left", 0);
            l.right = item.value("right", 0);
            l.top = item.value("top", 0);
            l.bottom = item.value("bottom", 0);
        }
        out.push_back(std::move(l));
    }
    return out;
}

json ocr_lines_to_json(const std::vector<OcrLine> &lines) {
    json arr = json::array();
    for (const auto &l : lines) {
        arr.push_back({{"text", l.text},
                       {"left", l.left},
                       {"right", l.right},
                       {"top", l.top},
                       {"bottom", l.bottom},
                       {"bounds", json::array({l.left, l.top, l.right, l.bottom})}});
    }
    return arr;
}

ImageInput parse_image_json(const char *image_json) {
    ImageInput img;
    if (!image_json || !*image_json) return img;
    std::string trimmed = trim_ws(image_json);
    if (trimmed.empty() || trimmed == "null") return img;
    if (trimmed[0] != '{' && trimmed[0] != '[' && trimmed[0] != '"') {
        /* Raw filesystem path string */
        img.present = true;
        img.path = trimmed;
        return img;
    }
    json j = json::parse(trimmed);
    if (j.is_null()) return img;
    if (j.is_string()) {
        std::string s = j.get<std::string>();
        if (!s.empty()) {
            img.present = true;
            img.path = std::move(s);
        }
        return img;
    }
    if (j.is_array()) {
        img.present = true;
        img.has_inline_ocr = true;
        img.inline_ocr = parse_ocr_lines_json(j);
        return img;
    }
    if (!j.is_object()) throw std::invalid_argument("image_json must be null, string, array, or object");
    if (j.contains("image") && j["image"].is_string() && !j["image"].get<std::string>().empty()) {
        img.present = true;
        img.path = j["image"].get<std::string>();
    } else if (j.contains("path") && j["path"].is_string() && !j["path"].get<std::string>().empty()) {
        img.present = true;
        img.path = j["path"].get<std::string>();
    }
    if (j.contains("ocr") && j["ocr"].is_array()) {
        img.present = true;
        img.has_inline_ocr = true;
        img.inline_ocr = parse_ocr_lines_json(j["ocr"]);
    } else if (j.contains("lines") && j["lines"].is_array()) {
        img.present = true;
        img.has_inline_ocr = true;
        img.inline_ocr = parse_ocr_lines_json(j["lines"]);
    }
    if (j.contains("quote") && j["quote"].is_object()) {
        img.quote = j["quote"];
    }
    if (j.contains("qualification") && j["qualification"].is_boolean()) {
        img.qualification = j["qualification"].get<bool>();
    }
    if (j.contains("allow_direct") && j["allow_direct"].is_boolean()) {
        img.allow_direct = j["allow_direct"].get<bool>();
    }
    return img;
}

/* ==================== PNG Validation & Native Zlib Decoder ==================== */

static uint32_t png_be32(const uint8_t *p) {
    return (static_cast<uint32_t>(p[0]) << 24) | (static_cast<uint32_t>(p[1]) << 16) |
           (static_cast<uint32_t>(p[2]) << 8) | static_cast<uint32_t>(p[3]);
}

static void validate_png_header(const std::filesystem::path &path, uint32_t &w_out,
                                uint32_t &h_out) {
    struct stat st {};
    if (::stat(path.c_str(), &st) != 0 || !S_ISREG(st.st_mode)) {
        throw GuardError("A PNG attachment is required");
    }
    if (st.st_size < 24) throw GuardError("A PNG attachment is required");
    if (static_cast<uint64_t>(st.st_size) > 16000000ULL) {
        throw GuardError("PNG exceeds the bounded diagram reader");
    }
    int fd = ::open(path.c_str(), O_RDONLY | O_CLOEXEC);
    if (fd < 0) throw GuardError("A PNG attachment is required");
    uint8_t hdr[24]{};
    ssize_t n = ::read(fd, hdr, 24);
    ::close(fd);
    static constexpr uint8_t kSig[8] = {0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a};
    if (n != 24 || std::memcmp(hdr, kSig, 8) != 0 || std::memcmp(hdr + 12, "IHDR", 4) != 0) {
        throw GuardError("A PNG attachment is required");
    }
    uint32_t w = png_be32(hdr + 16);
    uint32_t h = png_be32(hdr + 20);
    if (w == 0 || h == 0 || static_cast<uint64_t>(w) * static_cast<uint64_t>(h) > 8000000ULL) {
        throw GuardError("PNG exceeds the bounded diagram reader");
    }
    w_out = w;
    h_out = h;
}

static uint8_t paeth_predictor(int a, int b, int c) {
    int p = a + b - c;
    int pa = std::abs(p - a);
    int pb = std::abs(p - b);
    int pc = std::abs(p - c);
    if (pa <= pb && pa <= pc) return static_cast<uint8_t>(a);
    if (pb <= pc) return static_cast<uint8_t>(b);
    return static_cast<uint8_t>(c);
}

RgbImage decode_png_rgb(const std::filesystem::path &image_path) {
    uint32_t w = 0, h = 0;
    validate_png_header(image_path, w, h);
    Bytes data = read_file_bounded(image_path, 16000000ULL);
    if (data.size() < 33) throw GuardError("Truncated PNG file");

    uint8_t bit_depth = 0, color_type = 0, interlace = 0;
    bool got_ihdr = false;
    Bytes idat;
    std::vector<uint8_t> plte;

    size_t pos = 8;
    while (pos + 12 <= data.size()) {
        uint32_t len = png_be32(data.data() + pos);
        const char *type = reinterpret_cast<const char *>(data.data() + pos + 4);
        if (pos + 12 + static_cast<size_t>(len) > data.size()) {
            throw GuardError("Truncated PNG chunk");
        }
        const uint8_t *chunk = data.data() + pos + 8;
        if (std::memcmp(type, "IHDR", 4) == 0) {
            if (len < 13) throw GuardError("Invalid PNG IHDR");
            w = png_be32(chunk);
            h = png_be32(chunk + 4);
            bit_depth = chunk[8];
            color_type = chunk[9];
            uint8_t comp = chunk[10];
            uint8_t filt = chunk[11];
            interlace = chunk[12];
            if (comp != 0 || filt != 0 || interlace != 0) {
                throw GuardError("Unsupported PNG encoding or interlace");
            }
            got_ihdr = true;
        } else if (std::memcmp(type, "PLTE", 4) == 0) {
            plte.assign(chunk, chunk + len);
        } else if (std::memcmp(type, "IDAT", 4) == 0) {
            idat.insert(idat.end(), chunk, chunk + len);
        } else if (std::memcmp(type, "IEND", 4) == 0) {
            break;
        }
        pos += 12 + static_cast<size_t>(len);
    }
    if (!got_ihdr || idat.empty()) throw GuardError("Missing PNG image data");

    size_t channels = 0;
    switch (color_type) {
        case 0: channels = 1; break;
        case 2: channels = 3; break;
        case 3: channels = 1; break;
        case 4: channels = 2; break;
        case 6: channels = 4; break;
        default: throw GuardError("Unsupported PNG color type");
    }
    if (bit_depth != 8 && bit_depth != 16) {
        throw GuardError("Unsupported PNG bit depth");
    }
    if (color_type == 3 && (bit_depth != 8 || plte.size() < 3)) {
        throw GuardError("Invalid indexed PNG palette");
    }
    const size_t bpp = channels * (bit_depth / 8);
    const size_t stride = static_cast<size_t>(w) * bpp;
    const size_t expected_raw = static_cast<size_t>(h) * (1 + stride);
    Bytes raw = zlib_decompress_exact(idat.data(), idat.size(), expected_raw);
    if (raw.size() != expected_raw) throw GuardError("Unexpected PNG scanline length");

    std::vector<uint8_t> prev(stride, 0), cur(stride, 0);
    RgbImage img;
    img.width = static_cast<int>(w);
    img.height = static_cast<int>(h);
    img.rgb.resize(static_cast<size_t>(w) * static_cast<size_t>(h) * 3);

    for (uint32_t y = 0; y < h; ++y) {
        const uint8_t *row_in = raw.data() + static_cast<size_t>(y) * (1 + stride);
        uint8_t filter = row_in[0];
        const uint8_t *src = row_in + 1;
        for (size_t x = 0; x < stride; ++x) {
            uint8_t a = (x >= bpp) ? cur[x - bpp] : 0;
            uint8_t b = prev[x];
            uint8_t c = (x >= bpp) ? prev[x - bpp] : 0;
            uint8_t val = src[x];
            switch (filter) {
                case 0: cur[x] = val; break;
                case 1: cur[x] = static_cast<uint8_t>(val + a); break;
                case 2: cur[x] = static_cast<uint8_t>(val + b); break;
                case 3: cur[x] = static_cast<uint8_t>(val + ((static_cast<int>(a) + b) >> 1)); break;
                case 4: cur[x] = static_cast<uint8_t>(val + paeth_predictor(a, b, c)); break;
                default: throw GuardError("Invalid PNG filter byte");
            }
        }
        uint8_t *dst = img.rgb.data() + static_cast<size_t>(y) * static_cast<size_t>(w) * 3;
        size_t step = (bit_depth == 16) ? 2 : 1;
        for (uint32_t x = 0; x < w; ++x) {
            const uint8_t *px = cur.data() + static_cast<size_t>(x) * bpp;
            uint8_t r = 0, g = 0, bl = 0;
            if (color_type == 0 || color_type == 4) {
                r = g = bl = px[0];
            } else if (color_type == 2 || color_type == 6) {
                r = px[0];
                g = px[step];
                bl = px[2 * step];
            } else if (color_type == 3) {
                size_t idx = static_cast<size_t>(px[0]) * 3;
                if (idx + 2 < plte.size()) {
                    r = plte[idx];
                    g = plte[idx + 1];
                    bl = plte[idx + 2];
                }
            }
            dst[3 * x] = r;
            dst[3 * x + 1] = g;
            dst[3 * x + 2] = bl;
        }
        std::swap(prev, cur);
    }
    return img;
}

/* ==================== Tesseract OCR Runner (POSIX fork/execve) ==================== */

static std::string find_in_path(const char *exe) {
    const char *path_env = std::getenv("PATH");
    if (!path_env) return "";
    std::string_view pv(path_env);
    size_t pos = 0;
    while (pos <= pv.size()) {
        size_t sep = pv.find(':', pos);
        std::string_view dir =
            (sep == std::string_view::npos) ? pv.substr(pos) : pv.substr(pos, sep - pos);
        if (!dir.empty()) {
            std::filesystem::path cand = std::filesystem::path(dir) / exe;
            if (::access(cand.c_str(), X_OK) == 0) return cand.string();
        }
        if (sep == std::string_view::npos) break;
        pos = sep + 1;
    }
    return "";
}

static std::string run_tesseract_tsv(const std::filesystem::path &abs_path) {
    std::map<std::string, std::string> env_map;
    if (environ) {
        for (char **e = environ; *e; ++e) {
            std::string_view sv(*e);
            auto eq = sv.find('=');
            if (eq != std::string_view::npos) {
                env_map[std::string(sv.substr(0, eq))] = std::string(sv.substr(eq + 1));
            }
        }
    }
    env_map["OMP_THREAD_LIMIT"] = "1";

    std::string binary = find_in_path("tesseract");
    if (binary.empty()) {
        std::filesystem::path cache_root;
        if (auto it = env_map.find("XDG_CACHE_HOME"); it != env_map.end() && !it->second.empty()) {
            cache_root = std::filesystem::path(it->second);
        } else if (auto it2 = env_map.find("HOME"); it2 != env_map.end() && !it2->second.empty()) {
            cache_root = std::filesystem::path(it2->second) / ".cache";
        }
        std::filesystem::path local = cache_root / "anpm/ocr/root/usr";
        binary = (local / "bin/tesseract").string();
        env_map["TESSDATA_PREFIX"] = (local / "share/tesseract-ocr/4.00/tessdata").string();
        std::string ld = (local / "lib/x86_64-linux-gnu").string();
        if (auto it = env_map.find("LD_LIBRARY_PATH"); it != env_map.end() && !it->second.empty()) {
            ld += ":" + it->second;
        } else {
            ld += ":";
        }
        env_map["LD_LIBRARY_PATH"] = ld;
    }
    if (::access(binary.c_str(), X_OK) != 0) {
        throw GuardError("Tesseract OCR binary not found: " + binary);
    }

    int out_pipe[2]{-1, -1};
    int err_pipe[2]{-1, -1};
    if (::pipe(out_pipe) != 0) throw GuardError("Failed to create OCR pipe");
    if (::pipe(err_pipe) != 0) {
        ::close(out_pipe[0]);
        ::close(out_pipe[1]);
        throw GuardError("Failed to create OCR stderr pipe");
    }

    std::vector<std::string> env_strs;
    env_strs.reserve(env_map.size());
    for (const auto &[k, v] : env_map) env_strs.push_back(k + "=" + v);
    std::vector<char *> envp;
    envp.reserve(env_strs.size() + 1);
    for (auto &s : env_strs) envp.push_back(s.data());
    envp.push_back(nullptr);

    std::string path_arg = abs_path.string();
    std::vector<std::string> args = {binary, path_arg, "stdout", "-l", "eng",
                                     "--oem", "1",     "--psm",  "11", "tsv"};
    std::vector<char *> argv;
    argv.reserve(args.size() + 1);
    for (auto &s : args) argv.push_back(s.data());
    argv.push_back(nullptr);

    pid_t pid = ::fork();
    if (pid < 0) {
        ::close(out_pipe[0]);
        ::close(out_pipe[1]);
        ::close(err_pipe[0]);
        ::close(err_pipe[1]);
        throw GuardError("Failed to fork for Tesseract OCR");
    }
    if (pid == 0) {
        ::dup2(out_pipe[1], STDOUT_FILENO);
        ::dup2(err_pipe[1], STDERR_FILENO);
        ::close(out_pipe[0]);
        ::close(out_pipe[1]);
        ::close(err_pipe[0]);
        ::close(err_pipe[1]);
        ::execve(binary.c_str(), argv.data(), envp.data());
        ::_exit(127);
    }

    ::close(out_pipe[1]);
    ::close(err_pipe[1]);
    ::fcntl(out_pipe[0], F_SETFL, O_NONBLOCK);
    ::fcntl(err_pipe[0], F_SETFL, O_NONBLOCK);

    std::string stdout_buf, stderr_buf;
    auto deadline = std::chrono::steady_clock::now() + std::chrono::seconds(10);
    bool out_open = true, err_open = true;
    bool timed_out = false;
    while (out_open || err_open) {
        auto now = std::chrono::steady_clock::now();
        if (now >= deadline) {
            timed_out = true;
            ::kill(pid, SIGKILL);
            break;
        }
        int rem_ms = static_cast<int>(
            std::chrono::duration_cast<std::chrono::milliseconds>(deadline - now).count());
        if (rem_ms < 1) rem_ms = 1;
        struct pollfd fds[2]{};
        nfds_t nfds = 0;
        int out_slot = -1, err_slot = -1;
        if (out_open) {
            out_slot = static_cast<int>(nfds);
            fds[nfds++] = {out_pipe[0], POLLIN, 0};
        }
        if (err_open) {
            err_slot = static_cast<int>(nfds);
            fds[nfds++] = {err_pipe[0], POLLIN, 0};
        }
        int prc = ::poll(fds, nfds, rem_ms);
        if (prc < 0) {
            if (errno == EINTR) continue;
            break;
        }
        if (prc == 0) continue;
        char buf[4096];
        if (out_slot >= 0 && (fds[out_slot].revents & (POLLIN | POLLHUP | POLLERR))) {
            ssize_t n = ::read(out_pipe[0], buf, sizeof(buf));
            if (n > 0) stdout_buf.append(buf, static_cast<size_t>(n));
            else if (n == 0 || (n < 0 && errno != EAGAIN && errno != EINTR)) out_open = false;
        }
        if (err_slot >= 0 && (fds[err_slot].revents & (POLLIN | POLLHUP | POLLERR))) {
            ssize_t n = ::read(err_pipe[0], buf, sizeof(buf));
            if (n > 0) stderr_buf.append(buf, static_cast<size_t>(n));
            else if (n == 0 || (n < 0 && errno != EAGAIN && errno != EINTR)) err_open = false;
        }
    }
    ::close(out_pipe[0]);
    ::close(err_pipe[0]);
    int status = 0;
    while (::waitpid(pid, &status, 0) < 0 && errno == EINTR) {
    }
    if (timed_out) throw GuardError("Tesseract OCR timed out");
    if (!WIFEXITED(status) || WEXITSTATUS(status) != 0) {
        throw GuardError("Tesseract OCR failed: " + trim_ws(stderr_buf));
    }
    return stdout_buf;
}

std::vector<OcrWordRow> read_ocr_word_rows_cpp(const std::filesystem::path &image_path) {
    std::filesystem::path abs_path = std::filesystem::weakly_canonical(image_path);
    uint32_t w = 0, h = 0;
    validate_png_header(abs_path, w, h);
    std::string tsv = run_tesseract_tsv(abs_path);

    std::vector<std::string> lines_raw;
    {
        size_t pos = 0;
        while (pos < tsv.size()) {
            size_t nl = tsv.find('\n', pos);
            std::string line = (nl == std::string::npos) ? tsv.substr(pos)
                                                         : tsv.substr(pos, nl - pos);
            if (!line.empty() && line.back() == '\r') line.pop_back();
            lines_raw.push_back(std::move(line));
            if (nl == std::string::npos) break;
            pos = nl + 1;
        }
    }
    if (lines_raw.empty()) return {};

    auto split_tabs = [](const std::string &s) {
        std::vector<std::string> cols;
        size_t pos = 0;
        while (true) {
            size_t t = s.find('\t', pos);
            if (t == std::string::npos) {
                cols.push_back(s.substr(pos));
                break;
            }
            cols.push_back(s.substr(pos, t - pos));
            pos = t + 1;
        }
        return cols;
    };

    auto hdr = split_tabs(lines_raw[0]);
    std::unordered_map<std::string, size_t> col;
    for (size_t i = 0; i < hdr.size(); ++i) col[hdr[i]] = i;
    auto req_col = [&](const char *name) -> size_t {
        auto it = col.find(name);
        if (it == col.end()) throw GuardError(std::string("Missing TSV column: ") + name);
        return it->second;
    };
    size_t c_level = req_col("level");
    size_t c_block = req_col("block_num");
    size_t c_par = req_col("par_num");
    size_t c_line = req_col("line_num");
    size_t c_left = req_col("left");
    size_t c_top = req_col("top");
    size_t c_width = req_col("width");
    size_t c_height = req_col("height");
    size_t c_text = req_col("text");

    struct WordEntry {
        std::string text;
        int left, top, width, height;
    };
    using Key = std::tuple<std::string, std::string, std::string>;
    std::map<Key, std::vector<WordEntry>> grouped;
    std::vector<Key> insertion_order;

    for (size_t r = 1; r < lines_raw.size(); ++r) {
        if (lines_raw[r].empty()) continue;
        auto cols = split_tabs(lines_raw[r]);
        if (cols.size() <= c_text) continue;
        if (cols[c_level] == "5" && !cols[c_text].empty()) {
            Key k{cols[c_block], cols[c_par], cols[c_line]};
            if (grouped.find(k) == grouped.end()) insertion_order.push_back(k);
            grouped[k].push_back(WordEntry{cols[c_text], std::stoi(cols[c_left]),
                                           std::stoi(cols[c_top]), std::stoi(cols[c_width]),
                                           std::stoi(cols[c_height])});
        }
    }

    auto make_box = [](const std::vector<WordEntry> &ws) -> OcrLine {
        std::string txt;
        int min_x = ws[0].left, max_r = ws[0].left + ws[0].width;
        int min_y = ws[0].top, max_b = ws[0].top + ws[0].height;
        for (size_t i = 0; i < ws.size(); ++i) {
            if (i > 0) txt.push_back(' ');
            txt += ws[i].text;
            min_x = std::min(min_x, ws[i].left);
            max_r = std::max(max_r, ws[i].left + ws[i].width);
            min_y = std::min(min_y, ws[i].top);
            max_b = std::max(max_b, ws[i].top + ws[i].height);
        }
        return OcrLine{std::move(txt), min_x, max_r, min_y, max_b};
    };

    std::vector<OcrWordRow> rows;
    rows.reserve(insertion_order.size());
    for (const auto &k : insertion_order) {
        const auto &ws = grouped[k];
        OcrWordRow row;
        row.line = make_box(ws);
        row.words.reserve(ws.size());
        for (const auto &we : ws) {
            row.words.push_back(
                OcrLine{we.text, we.left, we.left + we.width, we.top, we.top + we.height});
        }
        rows.push_back(std::move(row));
    }
    std::stable_sort(rows.begin(), rows.end(), [](const OcrWordRow &a, const OcrWordRow &b) {
        return std::tie(a.line.top, a.line.left) < std::tie(b.line.top, b.line.left);
    });
    return rows;
}

std::vector<OcrLine> read_ocr_cpp(const std::filesystem::path &image_path) {
    auto rows = read_ocr_word_rows_cpp(image_path);
    std::vector<OcrLine> out;
    out.reserve(rows.size());
    for (auto &r : rows) out.push_back(std::move(r.line));
    return out;
}

std::vector<OcrLine> read_ocr_from_input(const ImageInput &img) {
    if (!img.present) throw GuardError("A PNG attachment is required");
    if (img.has_inline_ocr) return img.inline_ocr;
    if (img.path.empty()) throw GuardError("A PNG attachment is required");
    return read_ocr_cpp(img.path);
}

/* ==================== Vision Diagram Parsers (moc_grounded_vision.py) ==================== */

static const OcrLine *unique_line(const std::vector<const OcrLine *> &vals,
                                  const std::string &desc) {
    if (vals.size() != 1) throw GuardError("Missing or ambiguous " + desc);
    return vals[0];
}

static bool parse_diagram_dec_prefix(std::string_view s, size_t &pos, std::string &out) {
    /* (-?\d{1,5}(?:\.\d{1,4})?) */
    size_t start = pos;
    if (pos < s.size() && s[pos] == '-') ++pos;
    size_t d0 = pos;
    while (pos < s.size() && is_ascii_digit(s[pos])) ++pos;
    if (pos - d0 < 1 || pos - d0 > 5) {
        pos = start;
        return false;
    }
    if (pos < s.size() && s[pos] == '.') {
        size_t dot = pos;
        ++pos;
        size_t f0 = pos;
        while (pos < s.size() && is_ascii_digit(s[pos])) ++pos;
        if (pos - f0 < 1 || pos - f0 > 4) {
            pos = dot;
        }
    }
    out = std::string(s.substr(start, pos - start));
    return true;
}

static bool match_temp_under(std::string_view text, char unit_char, std::string &num_out) {
    size_t pos = 0;
    if (!parse_diagram_dec_prefix(text, pos, num_out)) return false;
    while (pos < text.size() && is_ascii_space(text[pos])) ++pos;
    if (pos + 1 < text.size() && static_cast<unsigned char>(text[pos]) == 0xc2 &&
        static_cast<unsigned char>(text[pos + 1]) == 0xb0) {
        pos += 2;
        while (pos < text.size() && is_ascii_space(text[pos])) ++pos;
    }
    if (pos + 1 == text.size() &&
        ascii_tolower_char(text[pos]) == ascii_tolower_char(unit_char)) {
        return true;
    }
    return false;
}

static bool match_mhz_under(std::string_view text, std::string &num_out) {
    size_t pos = 0;
    if (!parse_diagram_dec_prefix(text, pos, num_out)) return false;
    while (pos < text.size() && is_ascii_space(text[pos])) ++pos;
    std::string rest = ascii_lower(text.substr(pos));
    return rest == "mhz";
}

static std::string under_label_match(
    const std::vector<OcrLine> &lines, const std::string &label,
    const std::function<bool(std::string_view, std::string &)> &matcher) {
    std::string low_label = ascii_lower(label);
    std::vector<const OcrLine *> headers;
    for (const auto &l : lines) {
        if (ascii_lower(l.text) == low_label) headers.push_back(&l);
    }
    const OcrLine &header = *unique_line(headers, label);
    std::vector<std::string> hits;
    for (const auto &l : lines) {
        if (l.top >= header.bottom && static_cast<double>(header.left) <= l.middle() &&
            l.middle() <= static_cast<double>(header.right)) {
            std::string cap;
            if (matcher(l.text, cap)) hits.push_back(std::move(cap));
        }
    }
    if (hits.size() != 1) throw GuardError("Missing or ambiguous " + label + " reading");
    return hits[0];
}

std::pair<ExactDec, ExactDec> oven_readout_cpp(const std::vector<OcrLine> &lines) {
    std::string cs = under_label_match(lines, "set temperature", [](std::string_view t,
                                                                    std::string &out) {
        return match_temp_under(t, 'C', out);
    });
    std::string fs = under_label_match(lines, "set temperature", [](std::string_view t,
                                                                    std::string &out) {
        return match_temp_under(t, 'F', out);
    });
    ExactDec c = ExactDec::parse(cs);
    ExactDec f = ExactDec::parse(fs);
    ExactRat diff = (c.to_rat() * ExactRat(9, 5) + ExactRat(32) - f.to_rat()).abs();
    if (diff > ExactRat(1, 2)) {
        throw GuardError("The two displayed temperature scales disagree");
    }
    return {c, f};
}

static bool match_tuner_order(std::string_view text, std::string &a_out, std::string &b_out) {
    /* difference\s*=\s*tuner\s*([AB])\s*[-−–—]\s*tuner\s*([AB]) */
    std::string low = ascii_lower(text);
    size_t pos = 0;
    auto skip_ws = [&]() {
        while (pos < low.size() && is_ascii_space(low[pos])) ++pos;
    };
    if (low.rfind("difference", 0) != 0) return false;
    pos = 10;
    skip_ws();
    if (pos >= low.size() || low[pos] != '=') return false;
    ++pos;
    skip_ws();
    if (low.compare(pos, 5, "tuner") != 0) return false;
    pos += 5;
    skip_ws();
    if (pos >= low.size() || (low[pos] != 'a' && low[pos] != 'b')) return false;
    char a = static_cast<char>(low[pos++] - 'a' + 'A');
    skip_ws();
    bool dash = false;
    if (pos < low.size() && low[pos] == '-') {
        ++pos;
        dash = true;
    } else if (pos + 2 < low.size()) {
        std::string_view u(low.data() + pos, 3);
        if (u == "\xe2\x88\x92" || u == "\xe2\x80\x93" || u == "\xe2\x80\x94") {
            pos += 3;
            dash = true;
        }
    }
    if (!dash) return false;
    skip_ws();
    if (low.compare(pos, 5, "tuner") != 0) return false;
    pos += 5;
    skip_ws();
    if (pos >= low.size() || (low[pos] != 'a' && low[pos] != 'b')) return false;
    char b = static_cast<char>(low[pos++] - 'a' + 'A');
    if (pos != low.size()) return false;
    a_out = std::string(1, a);
    b_out = std::string(1, b);
    return true;
}

TunerReadout tuner_readouts_cpp(const std::vector<OcrLine> &lines) {
    std::map<std::string, ExactDec> readings;
    for (const char *letter : {"A", "B"}) {
        std::string num = under_label_match(lines, std::string("tuner ") + letter, match_mhz_under);
        readings[letter] = ExactDec::parse(num);
    }
    std::vector<std::pair<std::string, std::string>> orders;
    for (const auto &l : lines) {
        std::string a, b;
        if (match_tuner_order(l.text, a, b)) orders.emplace_back(a, b);
    }
    if (orders.size() != 1) throw GuardError("Missing or ambiguous subtraction order");
    const auto &[a, b] = orders[0];
    if (a == b) throw GuardError("Expected two different tuner inputs");
    return TunerReadout{a, readings[a], b, readings[b]};
}

static bool valid_sketch_label_text(std::string_view s) {
    /* len(s) <= 90 (Unicode code points) and fullmatch [\w .,:'!?&()\-]+ */
    size_t chars = 0;
    size_t i = 0;
    while (i < s.size()) {
        unsigned char c = static_cast<unsigned char>(s[i]);
        if (c < 0x80) {
            bool ok = is_ascii_alnum(static_cast<char>(c)) || c == '_' || c == ' ' || c == '.' ||
                      c == ',' || c == ':' || c == '\'' || c == '!' || c == '?' || c == '&' ||
                      c == '(' || c == ')' || c == '-';
            if (!ok) return false;
            ++i;
            ++chars;
        } else {
            /* Decode UTF-8 sequence; Python \w matches Unicode letters/digits, reject punctuation symbols */
            size_t step = 0;
            uint32_t cp = 0;
            if ((c & 0xe0u) == 0xc0u && i + 1 < s.size()) {
                step = 2;
                cp = ((c & 0x1fu) << 6) | (static_cast<unsigned char>(s[i + 1]) & 0x3fu);
            } else if ((c & 0xf0u) == 0xe0u && i + 2 < s.size()) {
                step = 3;
                cp = ((c & 0x0fu) << 12) | ((static_cast<unsigned char>(s[i + 1]) & 0x3fu) << 6) |
                     (static_cast<unsigned char>(s[i + 2]) & 0x3fu);
            } else if ((c & 0xf8u) == 0xf0u && i + 3 < s.size()) {
                step = 4;
                cp = ((c & 0x07u) << 18) | ((static_cast<unsigned char>(s[i + 1]) & 0x3fu) << 12) |
                     ((static_cast<unsigned char>(s[i + 2]) & 0x3fu) << 6) |
                     (static_cast<unsigned char>(s[i + 3]) & 0x3fu);
            } else {
                return false;
            }
            /* Allow Latin accented letters (U+00C0..U+024F excluding ×/÷) */
            bool is_letter = (cp >= 0x00C0 && cp <= 0x024F && cp != 0x00D7 && cp != 0x00F7);
            if (!is_letter) return false;
            i += step;
            ++chars;
        }
    }
    return chars >= 1 && chars <= 90;
}

static bool match_sketch_note(std::string_view text, SketchTab &tab_out) {
    /* (.+?)\s+tab\s+(?:→|->|>|[-–—])\s+(.+?)\s+[-·•:–—]\s+(.+) */
    std::string low = ascii_lower(text);
    const size_t n = text.size();
    /* Try every occurrence of \s+tab\s+ in order (matching non-greedy (.+?)) */
    for (size_t i = 1; i + 4 < n; ++i) {
        if (!is_ascii_space(text[i])) continue;
        size_t p = i;
        while (p < n && is_ascii_space(text[p])) ++p;
        if (p + 3 >= n || low.compare(p, 3, "tab") != 0) continue;
        size_t after_tab = p + 3;
        if (after_tab >= n || !is_ascii_space(text[after_tab])) continue;
        size_t d = after_tab;
        while (d < n && is_ascii_space(text[d])) ++d;
        /* Check arrow delimiter: →, ->, >, -, –, — */
        size_t after_arrow = d;
        if (d + 3 <= n && text.substr(d, 3) == "\xe2\x86\x92") { /* → */
            after_arrow = d + 3;
        } else if (d + 2 <= n && text.substr(d, 2) == "->") {
            after_arrow = d + 2;
        } else if (d < n && (text[d] == '>' || text[d] == '-')) {
            after_arrow = d + 1;
        } else if (d + 3 <= n &&
                   (text.substr(d, 3) == "\xe2\x80\x93" || text.substr(d, 3) == "\xe2\x80\x94")) {
            after_arrow = d + 3;
        } else {
            continue;
        }
        if (after_arrow >= n || !is_ascii_space(text[after_arrow])) continue;
        size_t h_start = after_arrow;
        while (h_start < n && is_ascii_space(text[h_start])) ++h_start;
        if (h_start >= n) continue;

        /* Find earliest \s+[-·•:–—]\s+ after h_start (non-greedy (.+?)) */
        for (size_t j = h_start + 1; j < n; ++j) {
            if (!is_ascii_space(text[j])) continue;
            size_t s = j;
            while (s < n && is_ascii_space(text[s])) ++s;
            size_t after_sep = s;
            if (s < n && (text[s] == '-' || text[s] == ':')) {
                after_sep = s + 1;
            } else if (s + 2 <= n && text.substr(s, 2) == "\xc2\xb7") { /* · */
                after_sep = s + 2;
            } else if (s + 3 <= n && (text.substr(s, 3) == "\xe2\x80\xa2" || /* • */
                                      text.substr(s, 3) == "\xe2\x80\x93" || /* – */
                                      text.substr(s, 3) == "\xe2\x80\x94")) { /* — */
                after_sep = s + 3;
            } else {
                continue;
            }
            if (after_sep >= n || !is_ascii_space(text[after_sep])) continue;
            size_t b_start = after_sep;
            while (b_start < n && is_ascii_space(text[b_start])) ++b_start;
            if (b_start >= n) continue;

            tab_out.label = std::string(text.substr(0, i));
            tab_out.heading = std::string(text.substr(h_start, j - h_start));
            tab_out.body = std::string(text.substr(b_start));
            return true;
        }
    }
    return false;
}

SketchTabs sketch_tabs_cpp(const std::vector<OcrLine> &lines) {
    std::vector<const OcrLine *> headings;
    for (const auto &l : lines) {
        if (ascii_lower(l.text) == "interaction notes") headings.push_back(&l);
    }
    const OcrLine &notes = *unique_line(headings, "interaction heading");
    std::vector<const OcrLine *> titles;
    for (const auto &l : lines) {
        if (l.top < notes.top) titles.push_back(&l);
    }
    if (titles.empty()) throw GuardError("Missing sketch title");
    SketchTabs spec;
    spec.title = titles[0]->text;

    std::set<std::string> seen_labels;
    for (const auto &l : lines) {
        if (l.top <= notes.bottom) continue;
        SketchTab tab;
        if (!match_sketch_note(l.text, tab)) {
            throw GuardError("Unrecognized sketch instruction");
        }
        seen_labels.insert(ascii_lower(tab.label));
        spec.tabs.push_back(std::move(tab));
    }
    if (spec.tabs.size() < 2 || spec.tabs.size() > 8 || seen_labels.size() != spec.tabs.size()) {
        throw GuardError("Missing or ambiguous tab labels");
    }
    for (const auto &t : spec.tabs) {
        if (!valid_sketch_label_text(t.label) || !valid_sketch_label_text(t.heading) ||
            !valid_sketch_label_text(t.body)) {
            throw GuardError("Unsupported sketch label");
        }
    }
    return spec;
}

/* ==================== Museum Perception (moc_museum_perception.py) ==================== */

bool right_arrow_cpp(const std::vector<std::pair<int, int>> &pixels) {
    if (pixels.empty()) return false;
    int x0 = pixels[0].first, x1 = pixels[0].first;
    int y0 = pixels[0].second, y1 = pixels[0].second;
    for (auto [x, y] : pixels) {
        x0 = std::min(x0, x);
        x1 = std::max(x1, x);
        y0 = std::min(y0, y);
        y1 = std::max(y1, y);
    }
    int width = x1 - x0 + 1;
    int height = y1 - y0 + 1;
    if (!(8 <= width && width <= 60 && 5 <= height && height <= width)) return false;

    /* Deduplicate pixels into rows indexed by y - y0 */
    std::vector<std::set<int>> row_sets(static_cast<size_t>(height));
    for (auto [x, y] : pixels) {
        row_sets[static_cast<size_t>(y - y0)].insert(x - x0);
    }
    int shaft = 0;
    size_t best_len = row_sets[0].size();
    for (int i = 1; i < height; ++i) {
        if (row_sets[static_cast<size_t>(i)].size() > best_len) {
            best_len = row_sets[static_cast<size_t>(i)].size();
            shaft = i;
        }
    }
    double shaft_ratio = static_cast<double>(shaft) / static_cast<double>(height - 1);
    if (!(0.28 <= shaft_ratio && shaft_ratio <= 0.72) ||
        static_cast<double>(best_len) / static_cast<double>(width) < 0.80) {
        return false;
    }
    for (const auto &edge : {row_sets.front(), row_sets.back()}) {
        if (edge.empty()) return false;
        if (static_cast<double>(*edge.begin()) < static_cast<double>(width) * 0.35 ||
            static_cast<double>(*edge.rbegin()) >= static_cast<double>(width) * 0.94) {
            return false;
        }
    }
    for (int i = 0; i < height; ++i) {
        const auto &row = row_sets[static_cast<size_t>(i)];
        if (row.empty()) return false;
        if (static_cast<double>(std::abs(i - shaft)) > static_cast<double>(height) * 0.22 &&
            static_cast<double>(*row.begin()) < static_cast<double>(width) * 0.35) {
            return false;
        }
    }
    return true;
}

static bool has_word_char(std::string_view s) {
    size_t i = 0;
    while (i < s.size()) {
        unsigned char c = static_cast<unsigned char>(s[i]);
        if (c < 0x80) {
            if (is_ascii_alnum(static_cast<char>(c)) || c == '_') return true;
            ++i;
        } else {
            uint32_t cp = 0;
            size_t step = 1;
            if ((c & 0xe0u) == 0xc0u && i + 1 < s.size()) {
                step = 2;
                cp = ((c & 0x1fu) << 6) | (static_cast<unsigned char>(s[i + 1]) & 0x3fu);
            } else if ((c & 0xf0u) == 0xe0u && i + 2 < s.size()) {
                step = 3;
                cp = ((c & 0x0fu) << 12) | ((static_cast<unsigned char>(s[i + 1]) & 0x3fu) << 6) |
                     (static_cast<unsigned char>(s[i + 2]) & 0x3fu);
            } else if ((c & 0xf8u) == 0xf0u && i + 3 < s.size()) {
                step = 4;
                cp = ((c & 0x07u) << 18) | ((static_cast<unsigned char>(s[i + 1]) & 0x3fu) << 12) |
                     ((static_cast<unsigned char>(s[i + 2]) & 0x3fu) << 6) |
                     (static_cast<unsigned char>(s[i + 3]) & 0x3fu);
            }
            /* Match Unicode letters (excluding punctuation/dashes/arrows/symbols) */
            if ((cp >= 0x00C0 && cp <= 0x024F && cp != 0x00D7 && cp != 0x00F7) ||
                (cp >= 0x0370 && cp <= 0x1FFF) || (cp >= 0x3040 && cp <= 0x9FFF) ||
                (cp >= 0xAC00 && cp <= 0xD7AF)) {
                return true;
            }
            i += step;
        }
    }
    return false;
}

std::vector<OcrLine> spatial_ocr_cpp(const std::vector<OcrWordRow> &rows, const RgbImage &picture,
                                     json &diagnostics_out) {
    diagnostics_out = json::array();
    bool seen_header = false;
    std::vector<OcrLine> output;
    output.reserve(rows.size());
    for (const auto &row : rows) {
        const auto &line = row.line;
        const auto &words = row.words;
        if (!seen_header) {
            seen_header = (ascii_lower(line.text) == "interaction notes");
            output.push_back(line);
            continue;
        }
        std::vector<size_t> tabs;
        for (size_t i = 0; i < words.size(); ++i) {
            if (ascii_lower(words[i].text) == "tab") tabs.push_back(i);
        }
        if (tabs.size() != 1 || tabs[0] == 0) {
            throw GuardError("Missing a unique tab label in the interaction notes");
        }
        size_t i = tabs[0];
        size_t j = words.size();
        for (size_t k = i + 1; k < words.size(); ++k) {
            if (has_word_char(words[k].text)) {
                j = k;
                break;
            }
        }
        if (j == words.size()) throw GuardError("Missing panel heading");
        int left = words[i].right + 1;
        int right = words[j].left - 1;
        if (!(0 < right - left && right - left <= 90)) {
            throw GuardError("Unresolved tab-to-panel spacing");
        }
        int y0 = std::max(line.top - 2, 0);
        int y1 = std::min(line.bottom + 2, picture.height);
        int x0 = std::max(0, left);
        int x1 = std::min(picture.width, right);
        std::vector<std::pair<int, int>> points;
        for (int y = y0; y < y1; ++y) {
            const uint8_t *prow =
                picture.rgb.data() + static_cast<size_t>(y) * static_cast<size_t>(picture.width) * 3;
            for (int x = x0; x < x1; ++x) {
                int sum = static_cast<int>(prow[3 * x]) + static_cast<int>(prow[3 * x + 1]) +
                          static_cast<int>(prow[3 * x + 2]);
                if (sum < 410) points.emplace_back(x, y);
            }
        }
        bool recognized = right_arrow_cpp(points);
        std::string delim;
        for (size_t k = i + 1; k < j; ++k) {
            if (k > i + 1) delim.push_back(' ');
            delim += words[k].text;
        }
        diagnostics_out.push_back({{"ocr_delimiter", delim},
                                   {"ink_pixels", points.size()},
                                   {"right_arrow", recognized}});
        if (!recognized) {
            throw GuardError("No right-pointing arrow in the tab-to-panel gap");
        }
        std::string text;
        for (size_t k = 0; k <= i; ++k) {
            if (k > 0) text.push_back(' ');
            text += words[k].text;
        }
        text += " \xe2\x86\x92"; /* → */
        for (size_t k = j; k < words.size(); ++k) {
            text.push_back(' ');
            text += words[k].text;
        }
        OcrLine updated = line;
        updated.text = std::move(text);
        output.push_back(std::move(updated));
    }
    return output;
}

/* ==================== Clarification (moc_clarification.py) ==================== */

json ClarificationObs::contract() const {
    return json{{"domain", "clarification"},
                {"operation", reason},
                {"policy", CLARIFICATION_POLICY},
                {"schema", CLARIFICATION_SCHEMA}};
}

static bool is_unreadable_oven_fragment(std::string_view fragment) {
    /* [a-z]{1,3} | [-?.#*–—]+ | ([a-z])\1?(?:\s+\1{1,2}){1,2} */
    if (fragment.empty()) return false;
    if (fragment.size() <= 3 &&
        std::all_of(fragment.begin(), fragment.end(), [](char c) { return c >= 'a' && c <= 'z'; })) {
        return true;
    }
    /* Punctuation only: - ? . # * – — */
    {
        bool all_punct = true;
        for (size_t i = 0; i < fragment.size();) {
            char c = fragment[i];
            if (c == '-' || c == '?' || c == '.' || c == '#' || c == '*') {
                ++i;
            } else if (i + 3 <= fragment.size() &&
                       (fragment.substr(i, 3) == "\xe2\x80\x93" ||
                        fragment.substr(i, 3) == "\xe2\x80\x94")) {
                i += 3;
            } else {
                all_punct = false;
                break;
            }
        }
        if (all_punct) return true;
    }
    /* Repeated single glyph: ([a-z])\1?(?:\s+\1{1,2}){1,2} */
    auto toks = split_ws(fragment);
    if (toks.size() == 2 || toks.size() == 3) {
        if (!toks[0].empty() && toks[0][0] >= 'a' && toks[0][0] <= 'z') {
            char ch = toks[0][0];
            bool ok = true;
            for (const auto &t : toks) {
                if (t.size() < 1 || t.size() > 2 ||
                    !std::all_of(t.begin(), t.end(), [&](char c) { return c == ch; })) {
                    ok = false;
                    break;
                }
            }
            if (ok) return true;
        }
    }
    return false;
}

std::optional<ClarificationObs> clarification_oven_observation(
    const std::optional<std::string> &target, bool has_image, const std::vector<OcrLine> *lines) {
    if (!target || (*target != "F" && *target != "C")) return std::nullopt;
    if (!has_image) return ClarificationObs{"oven_missing_image", *target};
    if (!lines || lines->empty()) return std::nullopt;

    bool has_oven = false;
    std::vector<const OcrLine *> captions;
    for (const auto &l : *lines) {
        if (contains_word_ci(l.text, "oven")) has_oven = true;
        if (ascii_lower(trim_ws(l.text)) == "set temperature") captions.push_back(&l);
    }
    if (!has_oven || captions.size() != 1) return std::nullopt;
    const OcrLine &header = *captions[0];

    std::vector<std::string> values;
    for (const auto &l : *lines) {
        if (l.top >= header.bottom) {
            if (std::any_of(l.text.begin(), l.text.end(), is_ascii_digit)) return std::nullopt;
            if (static_cast<double>(header.left) <= l.middle() &&
                l.middle() <= static_cast<double>(header.right)) {
                values.push_back(l.text);
            }
        }
    }
    if (values.size() > 1) return std::nullopt;
    if (!values.empty()) {
        std::string fragment = ascii_lower(trim_ws(values[0]));
        static const std::set<std::string> kModes = {"on",  "off", "hi",  "lo",  "low",
                                                     "eco", "c",   "f",   "hot", "min",
                                                     "max", "med", "fan", "gas", "air"};
        for (const auto &tok : split_ws(fragment)) {
            if (kModes.count(tok)) return std::nullopt;
        }
        if (!is_unreadable_oven_fragment(fragment)) return std::nullopt;
    }
    return ClarificationObs{"oven_unreadable_setting", *target};
}

std::optional<ClarificationObs> clarification_percentage_observation(std::string_view prompt) {
    std::string text = ascii_lower(replace_all(collapse_ws(prompt), "\xe2\x80\x99", "'"));
    /* (?:a|the) (?:rate|amount|quantity|value) (?:has changed|changed) by (?P<rate>\d{1,3}(?:\.\d{1,4})?)\s*(?:percent|per cent|%)\s*[.?!,;]\s*(?:how much(?: is that)?|what(?: is|'s) the result)\?? */
    size_t pos = 0;
    auto match_one = [&](std::initializer_list<const char *> opts) {
        for (const char *o : opts) {
            size_t len = std::strlen(o);
            if (pos + len <= text.size() && text.compare(pos, len, o) == 0) {
                pos += len;
                return true;
            }
        }
        return false;
    };
    if (!match_one({"a ", "the "})) return std::nullopt;
    if (!match_one({"rate ", "amount ", "quantity ", "value "})) return std::nullopt;
    if (!match_one({"has changed by ", "changed by "})) return std::nullopt;
    size_t r0 = pos;
    while (pos < text.size() && is_ascii_digit(text[pos])) ++pos;
    if (pos - r0 < 1 || pos - r0 > 3) return std::nullopt;
    if (pos < text.size() && text[pos] == '.') {
        ++pos;
        size_t f0 = pos;
        while (pos < text.size() && is_ascii_digit(text[pos])) ++pos;
        if (pos - f0 < 1 || pos - f0 > 4) return std::nullopt;
    }
    std::string rate = text.substr(r0, pos - r0);
    while (pos < text.size() && is_ascii_space(text[pos])) ++pos;
    if (!match_one({"percent", "per cent", "%"})) return std::nullopt;
    while (pos < text.size() && is_ascii_space(text[pos])) ++pos;
    if (pos >= text.size() ||
        std::string_view(".?!,;").find(text[pos]) == std::string_view::npos) {
        return std::nullopt;
    }
    ++pos;
    while (pos < text.size() && is_ascii_space(text[pos])) ++pos;
    if (!match_one({"how much is that", "how much", "what is the result", "what's the result"})) {
        return std::nullopt;
    }
    if (pos < text.size() && text[pos] == '?') ++pos;
    if (pos != text.size()) return std::nullopt;
    ExactRat rv = ExactDec::parse(rate).to_rat();
    if (!(ExactRat(0) < rv && rv < ExactRat(100))) return std::nullopt;
    return ClarificationObs{"percentage_missing_base", rate};
}

bool clarification_absent_image_reply(std::string_view answer) {
    std::string norm = ascii_lower(collapse_ws(replace_all(answer, "\xe2\x80\x99", "'")));
    if (norm.empty() || norm.size() > 360) return false;
    /* Simple conservative match mirroring moc_clarification.absent_image_reply */
    bool mentions_img = (norm.find("image") != std::string::npos ||
                         norm.find("png") != std::string::npos ||
                         norm.find("photo") != std::string::npos ||
                         norm.find("picture") != std::string::npos ||
                         norm.find("attachment") != std::string::npos);
    bool asks_or_absent = (norm.find("attach") != std::string::npos ||
                           norm.find("upload") != std::string::npos ||
                           norm.find("provide") != std::string::npos ||
                           norm.find("send") != std::string::npos ||
                           norm.find("missing") != std::string::npos ||
                           norm.find("absent") != std::string::npos ||
                           norm.find("no ") != std::string::npos);
    return mentions_img && asks_or_absent;
}

json clarification_graph_for(std::string_view reason) {
    std::string guard, action;
    if (reason == "missing_equal_event_count") {
        guard = "distinct_daily_increments";
        action = "ask_daily_event_count";
    } else if (reason == "percentage_missing_base") {
        guard = "missing_percentage_inputs";
        action = "ask_change_inputs";
    } else if (reason == "oven_missing_image") {
        guard = "absent_oven_image";
        action = "ask_oven_image";
    } else if (reason == "oven_unreadable_setting") {
        guard = "unreadable_oven_setting";
        action = "ask_legible_setting";
    } else {
        throw GuardError("Unknown clarification reason");
    }
    return json{{"schema", CLARIFICATION_SCHEMA},
                {"output", 1},
                {"nodes", json::array({{{"op", guard}, {"inputs", json::array()}},
                                       {{"op", action}, {"inputs", json::array({0})}}})}};
}

std::string clarification_render(std::string_view action, std::string_view value) {
    if (action == "ask_change_inputs") {
        return "What was the starting value before the " + std::string(value) +
               "% change, and do you want the amount changed or the new total? "
               "For a new total, was it an increase or a decrease?";
    }
    std::string scale;
    if (value == "F") scale = "Fahrenheit";
    else if (value == "C") scale = "Celsius";
    else throw GuardError("Unknown temperature scale for clarification");
    if (action == "ask_oven_image") {
        return "Please attach an image of the oven display so I can give the setting in " + scale +
               ".";
    }
    if (action == "ask_legible_setting") {
        return "I couldn\xe2\x80\x99t read the labelled setting. Please provide a clearer image or "
               "type the value and unit for conversion to " +
               scale + ".";
    }
    throw GuardError("Unknown clarification action");
}

/* ==================== Grounded Dendrites (moc_grounded_dendrites.py) ==================== */

namespace {
constexpr const char *DENDRITE_SCHEMA = "anpm.oven-dendrite-observation.v1";

struct ProducerPort {
    json row;
    int ocr_node = -1;
};

struct ConsumerPort {
    json row;
    std::string src;
    std::string dst;
};

std::pair<std::vector<ProducerPort>, std::vector<ConsumerPort>> contract_ports_cpp(
    const json &rows) {
    static const std::map<std::string, std::string> kShort = {{"Celsius", "C"}, {"Fahrenheit", "F"}};
    std::vector<ProducerPort> producers;
    std::vector<ConsumerPort> consumers;
    if (!rows.is_array()) return {producers, consumers};
    for (const auto &row : rows) {
        if (!row.is_object() || !row.contains("graph") || !row["graph"].is_object() ||
            !row.contains("contract") || !row["contract"].is_object()) {
            continue;
        }
        const auto &graph = row["graph"];
        const auto &ctx = row["contract"];
        if (graph.value("schema", "") != GROUNDED_SCHEMA || !ctx.contains("format") ||
            !ctx["format"].is_string()) {
            continue;
        }
        try {
            grounded_validate_dag_cpp(graph, ctx["format"].get<std::string>(), false);
            const auto &nodes = graph["nodes"];
            int out_idx = graph["output"].get<int>();
            const auto &last = nodes[static_cast<size_t>(out_idx)];
            const GroundedOpSig *sig = find_grounded_op(last["op"].get<std::string>(), true);
            if (!sig) continue;
            if (std::string_view(sig->output) == "Oven report") {
                int ocr = oven_unique_op_cpp(graph, "read_ocr");
                int reading = oven_unique_op_cpp(graph, "oven_readout");
                if (nodes[static_cast<size_t>(reading)]["inputs"] == json::array({ocr})) {
                    producers.push_back(ProducerPort{row, ocr});
                }
            } else if (sig->inputs.size() == 2) {
                auto it0 = kShort.find(sig->inputs[0]);
                auto it1 = kShort.find(sig->inputs[1]);
                if (it0 != kShort.end() && it1 != kShort.end() && it0->second != it1->second) {
                    int start_idx = last["inputs"][0].get<int>();
                    const GroundedOpSig *start_sig =
                        find_grounded_op(nodes[static_cast<size_t>(start_idx)]["op"].get<std::string>(),
                                         true);
                    if (start_sig && start_sig->inputs.empty() &&
                        std::string_view(start_sig->output) == sig->inputs[0]) {
                        consumers.push_back(ConsumerPort{row, it0->second, it1->second});
                    }
                }
            }
        } catch (const std::exception &) {
            continue;
        }
    }
    return {producers, consumers};
}

std::vector<std::pair<std::string, ExactRat>> extract_temp_readings(std::string_view answer) {
    /* (?<![\w.])([-+]?\d+(?:\.\d+)?(?:/\d+)?)\s*°?\s*(Celsius|Fahrenheit|C|F)\b */
    std::vector<std::pair<std::string, ExactRat>> out;
    const size_t n = answer.size();
    for (size_t i = 0; i < n; ++i) {
        char c = answer[i];
        size_t start = i;
        if (c == '+' || c == '-') {
            if (i + 1 >= n || !is_ascii_digit(answer[i + 1])) continue;
            if (i > 0 && (is_ascii_alnum(answer[i - 1]) || answer[i - 1] == '_' ||
                          answer[i - 1] == '.')) {
                continue;
            }
            ++i;
        } else if (is_ascii_digit(c)) {
            if (i > 0 && (is_ascii_alnum(answer[i - 1]) || answer[i - 1] == '_' ||
                          answer[i - 1] == '.')) {
                continue;
            }
        } else {
            continue;
        }
        size_t j = i;
        while (j < n && is_ascii_digit(answer[j])) ++j;
        if (j < n && answer[j] == '.' && j + 1 < n && is_ascii_digit(answer[j + 1])) {
            ++j;
            while (j < n && is_ascii_digit(answer[j])) ++j;
        }
        if (j < n && answer[j] == '/' && j + 1 < n && is_ascii_digit(answer[j + 1])) {
            ++j;
            while (j < n && is_ascii_digit(answer[j])) ++j;
        }
        std::string num_str(answer.substr(start, j - start));
        size_t k = j;
        while (k < n && is_ascii_space(answer[k])) ++k;
        if (k + 1 < n && static_cast<unsigned char>(answer[k]) == 0xc2 &&
            static_cast<unsigned char>(answer[k + 1]) == 0xb0) {
            k += 2;
            while (k < n && is_ascii_space(answer[k])) ++k;
        }
        std::string_view rest = answer.substr(k);
        std::string unit;
        size_t ulen = 0;
        if (rest.size() >= 7 && ascii_lower(rest.substr(0, 7)) == "celsius") {
            unit = "C";
            ulen = 7;
        } else if (rest.size() >= 10 && ascii_lower(rest.substr(0, 10)) == "fahrenheit") {
            unit = "F";
            ulen = 10;
        } else if (!rest.empty() && (rest[0] == 'C' || rest[0] == 'c')) {
            unit = "C";
            ulen = 1;
        } else if (!rest.empty() && (rest[0] == 'F' || rest[0] == 'f')) {
            unit = "F";
            ulen = 1;
        }
        if (!unit.empty()) {
            size_t end = k + ulen;
            if (end == n || !(is_ascii_alnum(answer[end]) || answer[end] == '_')) {
                out.emplace_back(unit, ExactRat::parse(num_str));
                i = end - 1;
                continue;
            }
        }
        i = start;
    }
    return out;
}

void receive_lesson_cpp(const std::filesystem::path &directory, const json &lesson) {
    if (!lesson.is_object() || !lesson.contains("image") || !lesson["image"].is_string() ||
        !lesson.contains("teacher") || !lesson["teacher"].is_object() ||
        !lesson.contains("prompt") || !lesson["prompt"].is_string() ||
        !lesson.contains("truth") || !lesson["truth"].is_object()) {
        throw GuardError("Malformed grounded dendrite lesson");
    }
    std::filesystem::path png(lesson["image"].get<std::string>());
    Bytes data = read_file_bounded(png, 16000000ULL);
    std::string digest = to_hex(sha256_bytes(data.data(), data.size()));
    const auto &raw = lesson["teacher"];
    const std::string prompt = lesson["prompt"].get<std::string>();
    const auto &truth = lesson["truth"];
    if (!raw.contains("native") || !raw["native"].is_object()) {
        throw GuardError("Requires completed native Inkling evidence for this prompt");
    }
    const auto &tag = raw["native"];
    if (raw.value("mode", "") != "control" || raw.value("route", "") != "inkling" ||
        tag.value("route", "") != "inkling" ||
        raw.value("id", "") != tag.value("request_id", "") ||
        raw.value("prompt_rows", 0) <= 0 || raw.value("finish_reason", "") != "eos" ||
        raw.value("prompt", "") != prompt) {
        throw GuardError("Requires completed native Inkling evidence for this prompt");
    }
    auto target = oven_bind_cpp(prompt);
    std::string source = truth.value("source_unit", "");
    std::string t_unit = truth.value("target_unit", "");
    if ((source != "C" && source != "F") || !target || *target != t_unit ||
        (source == "C" ? "F" : "C") != t_unit) {
        throw GuardError("Ground-truth unit or requested result does not match the prompt");
    }
    ExactRat x = ExactRat::parse(truth.at("source_value").get<std::string>());
    ExactRat y = ExactRat::parse(truth.at("target_value").get<std::string>());
    if (temperature_oracle_cpp(source, x) != y) {
        throw GuardError("Ground truth disagrees with independent calibration points");
    }
    std::string answer = replace_all(raw.at("answer").get<std::string>(), "**", "");
    for (const char *w : {"not", "if", "maybe", "unknown", "unclear", "cannot"}) {
        if (contains_word_ci(answer, w)) {
            throw GuardError("Conditional or uncertain visible observation");
        }
    }
    auto readings = extract_temp_readings(answer);
    bool found_target = false;
    for (const auto &[u, val] : readings) {
        if (u == t_unit && val == y) found_target = true;
        else if (u == source && val == x) {
        } else {
            throw GuardError("Visible teacher answer disagrees with the unit-labelled observation");
        }
    }
    if (!found_target) {
        throw GuardError("Visible teacher answer disagrees with the unit-labelled observation");
    }
    std::string rendered = raw.at("rendered_prompt").get<std::string>();
    std::string marker = prompt + "\nRequest observations:\n";
    auto mpos = rendered.rfind(marker);
    if (mpos == std::string::npos) throw GuardError("Teacher request evidence is missing");
    std::string_view before(rendered.data(), mpos);
    static constexpr std::string_view kTag = "<|content_text|>";
    if (before.size() < kTag.size() ||
        before.substr(before.size() - kTag.size()) != kTag) {
        throw GuardError("Teacher request evidence is missing");
    }
    std::string_view rest = std::string_view(rendered).substr(mpos + marker.size());
    static constexpr std::string_view kEndTag = "<|end_message|>";
    if (rest.size() < kEndTag.size() ||
        rest.substr(rest.size() - kEndTag.size()) != kEndTag) {
        throw GuardError("Teacher saw different image evidence");
    }
    json ev;
    try {
        ev = json::parse(rest.substr(0, rest.size() - kEndTag.size()));
    } catch (const std::exception &) {
        throw GuardError("Teacher saw different image evidence");
    }
    if (!ev.is_object() || ev.value("image_sha256", "") != digest ||
        ev.value("attachment", "") != png.filename().string() ||
        !ev.contains("OCR from the attached PNG") || !ev["OCR from the attached PNG"].is_array()) {
        throw GuardError("Teacher saw different image evidence");
    }
    json receipt = {{"schema", DENDRITE_SCHEMA},
                    {"prompt", prompt},
                    {"image_sha256", digest},
                    {"truth", truth},
                    {"teacher_request_id", raw["id"]},
                    {"teacher_answer", answer},
                    {"ocr", ev["OCR from the attached PNG"]}};
    std::string encoded_str = canonical_json_cpp(receipt);
    Bytes encoded(encoded_str.begin(), encoded_str.end());
    std::string rec_hex = to_hex(sha256_bytes(encoded.data(), encoded.size()));
    atomic_packed_write(directory / "images" / (digest + ".png"), data,
                        "Conflicting grounded lesson content");
    atomic_packed_write(directory / "receipts" / (rec_hex + ".json"), encoded,
                        "Conflicting grounded lesson content");
}

std::string observe_lesson_cpp(const ProducerPort &prod, const std::filesystem::path &img_path,
                               const json &rec) {
    Bytes pix = read_file_bounded(img_path, 16000000ULL);
    if (to_hex(sha256_bytes(pix.data(), pix.size())) != rec.at("image_sha256").get<std::string>()) {
        throw GuardError("Stored PNG differs from teacher-bound pixels");
    }
    EvalResult ev = grounded_execute_cpp(prod.row["graph"], json{{"domain", "oven"}},
                                         json{{"image", img_path.string()}}, prod.ocr_node, false);
    json seen = json::array();
    for (const auto &l : ev.last_ocr_lines) {
        seen.push_back({{"text", l.text}, {"bounds", json::array({l.left, l.top, l.right, l.bottom})}});
    }
    if (seen != rec.at("ocr")) {
        throw GuardError("OCR export differs from the teacher observations");
    }
    auto displays = oven_displayed_cpp(ev.last_ocr_lines);
    const auto &t = rec.at("truth");
    std::string su = t.at("source_unit").get<std::string>();
    std::string tu = t.at("target_unit").get<std::string>();
    auto it_s = displays.find(su);
    if (it_s == displays.end() ||
        ExactRat::parse(it_s->second) != ExactRat::parse(t.at("source_value").get<std::string>())) {
        throw GuardError("Producer export disagrees with source truth");
    }
    auto it_t = displays.find(tu);
    if (it_t != displays.end() &&
        ExactRat::parse(it_t->second) != ExactRat::parse(t.at("target_value").get<std::string>())) {
        throw GuardError("Displayed second scale contradicts ground truth");
    }
    return it_s->second;
}

json dendrites_discover_cpp(const std::filesystem::path &store_dir, const json *lesson,
                            const json *changed_contract, bool dry_run) {
    json result = {{"candidates", json::array()},
                   {"registered", json::array()},
                   {"existing", json::array()},
                   {"rejected", json::array()}};
    std::filesystem::path directory = store_dir / "grounded-lessons";
    if (lesson && lesson->is_object() && !lesson->empty()) {
        if (lesson->value("schema", "") != DENDRITE_SCHEMA && !changed_contract) {
            return result;
        }
        if (lesson->value("schema", "") == DENDRITE_SCHEMA) {
            try {
                receive_lesson_cpp(directory, *lesson);
            } catch (const std::exception &e) {
                result["rejected"].push_back({{"reason", e.what()}});
                return result;
            }
        }
    }
    std::filesystem::path receipts_dir = directory / "receipts";
    std::vector<std::filesystem::path> files;
    if (std::filesystem::is_directory(receipts_dir)) {
        for (const auto &it : std::filesystem::directory_iterator(receipts_dir)) {
            if (it.is_regular_file() && it.path().extension() == ".json") {
                files.push_back(it.path());
            }
        }
    }
    std::sort(files.begin(), files.end());
    if (files.empty()) return result;

    StoreHandle store(store_dir);
    json rows = store_records_cpp(store.ptr, false);
    auto [producers, consumers] = contract_ports_cpp(rows);
    if (changed_contract && changed_contract->is_object()) {
        bool relevant = false;
        for (const auto &p : producers)
            if (p.row["contract"] == *changed_contract) relevant = true;
        for (const auto &c : consumers)
            if (c.row["contract"] == *changed_contract) relevant = true;
        if (!relevant) return result;
    }

    using GroupKey = std::pair<std::string, std::string>;
    using CandKey = std::pair<GroupKey, std::string>;
    struct RefSpec {
        json parent;
        std::string role;
        json target;
        std::string in_type;
        std::string out_type;
    };
    std::map<CandKey, std::vector<json>> support;
    std::map<CandKey, RefSpec> refs;
    std::set<CandKey> failures;

    for (const auto &file : files) {
        try {
            Bytes data = read_file_bounded(file, 4u << 20);
            std::string stem = file.stem().string();
            if (to_hex(sha256_bytes(data.data(), data.size())) != stem) {
                throw GuardError("Grounded receipt digest mismatch");
            }
            json rec = json::parse(data.begin(), data.end());
            if (!rec.is_object() || rec.value("schema", "") != DENDRITE_SCHEMA) {
                throw GuardError("Unrecognized grounded receipt");
            }
            const auto &t = rec.at("truth");
            std::string img_sha = rec.at("image_sha256").get<std::string>();
            if (!is_hex64(img_sha)) throw GuardError("Invalid archived PNG identity");
            std::filesystem::path img_path = directory / "images" / (img_sha + ".png");

            for (const auto &prod : producers) {
                std::optional<std::string> observed;
                for (const auto &cons : consumers) {
                    if (cons.src != t.at("source_unit").get<std::string>() ||
                        cons.dst != t.at("target_unit").get<std::string>()) {
                        continue;
                    }
                    const json &a = prod.row["contract"];
                    const json &b = cons.row["contract"];
                    std::string role = "convert_oven_" + cons.src + "_to_" + cons.dst;
                    std::string aid = contract_id_cpp(a);
                    std::string bid = contract_id_cpp(b);
                    GroupKey group{aid, role};
                    CandKey key{group, bid};
                    std::string in_t = (cons.src == "C") ? "Celsius" : "Fahrenheit";
                    std::string out_t = (cons.dst == "C") ? "Celsius" : "Fahrenheit";
                    refs[key] = RefSpec{a, role, b, in_t, out_t};
                    try {
                        if (!observed) observed = observe_lesson_cpp(prod, img_path, rec);
                        const std::string &current = *observed;
                        const json &g = cons.row["graph"];
                        (void)oven_ports_cpp(prod.row["graph"], g, cons.src);
                        EvalResult ev = grounded_execute_cpp(
                            g,
                            json{{"domain", "temperature"},
                                 {"source_unit", cons.src},
                                 {"number", current}},
                            json::object(), std::nullopt, false);
                        int out_i = g["output"].get<int>();
                        int exported = g["nodes"][static_cast<size_t>(out_i)]["inputs"][1].get<int>();
                        ExactRat got = ExactRat::parse(ev.outputs[static_cast<size_t>(exported)].get<std::string>());
                        if (got != ExactRat::parse(t.at("target_value").get<std::string>())) {
                            throw GuardError("Candidate numerical output disagrees with observation");
                        }
                        support[key].push_back(
                            {{"receipt", stem},
                             {"teacher_id", rec.at("teacher_request_id")},
                             {"png", img_sha},
                             {"source", ExactRat::parse(current).frac_string()}});
                    } catch (const std::exception &e) {
                        failures.insert(key);
                        result["rejected"].push_back({{"parent", aid},
                                                      {"target", bid},
                                                      {"receipt", stem},
                                                      {"reason", e.what()}});
                    }
                }
            }
        } catch (const std::exception &e) {
            result["rejected"].push_back(
                {{"reason", e.what()}, {"receipt", file.filename().string()}});
            return result;
        }
    }

    std::map<GroupKey, std::vector<std::pair<json, RefSpec>>> qualified;
    for (const auto &[key, ref] : refs) {
        const auto &ev = support[key];
        json candidate = {{"parent", key.first.first},
                          {"target", key.second},
                          {"role", ref.role},
                          {"input_type", ref.in_type},
                          {"output_type", ref.out_type},
                          {"observations", ev}};
        result["candidates"].push_back(candidate);
        std::set<std::string> tids, pngs, srcs;
        for (const auto &r : ev) {
            tids.insert(r["teacher_id"].get<std::string>());
            pngs.insert(r["png"].get<std::string>());
            srcs.insert(r["source"].get<std::string>());
        }
        if (failures.count(key) || tids.size() < 2 || pngs.size() < 2 || srcs.size() < 2) {
            json rej = candidate;
            rej["reason"] = "Requires two agreeing independent changed readings";
            result["rejected"].push_back(std::move(rej));
        } else {
            qualified[key.first].emplace_back(std::move(candidate), ref);
        }
    }

    for (const auto &[grp, choices] : qualified) {
        if (choices.size() != 1) {
            for (const auto &[c, _] : choices) {
                json rej = c;
                rej["reason"] = "Multiple indistinguishable target graphs";
                result["rejected"].push_back(std::move(rej));
            }
            continue;
        }
        const auto &[cand, ref] = choices[0];
        std::string p_str = ref.parent.dump();
        std::string t_str = ref.target.dump();
        int exists = anpm_link_resolve(store_dir.c_str(), p_str.c_str(), ref.role.c_str(),
                                       t_str.c_str(), ref.in_type.c_str(), ref.out_type.c_str());
        if (exists == 1) {
            json ex = cand;
            ex["reason"] = "Recovered a previously qualified typed link";
            result["existing"].push_back(std::move(ex));
        } else {
            if (!dry_run) {
                char *link_out = nullptr;
                int rc = anpm_link_remember(store_dir.c_str(), p_str.c_str(), ref.role.c_str(),
                                            t_str.c_str(), ref.in_type.c_str(),
                                            ref.out_type.c_str(), nullptr, nullptr, nullptr,
                                            &link_out);
                if (link_out) anpm_store_free(link_out);
                if (rc != 1) {
                    const char *err = anpm_store_last_error();
                    throw std::runtime_error(err && *err ? err : "anpm_link_remember failed");
                }
            }
            json reg = cand;
            reg["reason"] = "Unique typed candidate agrees with separate Inkling observations";
            result["registered"].push_back(std::move(reg));
        }
    }
    return result;
}
} // namespace

} // namespace anpm::grounded_detail

/* ==================== Exported C ABI (Vision, Museum, Dendrites, Desktop) ==================== */

using namespace anpm::grounded_detail;

extern "C" {

int anpm_grounded_vision_parse(const char *ocr_json, const char *prompt, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!ocr_json || !json_out) {
            set_error("Null argument to anpm_grounded_vision_parse");
            return -1;
        }
        ImageInput img = parse_image_json(ocr_json);
        std::string domain_hint;
        if (ocr_json[0] == '{') {
            json j = json::parse(ocr_json);
            if (j.contains("domain") && j["domain"].is_string()) {
                domain_hint = ascii_lower(j["domain"].get<std::string>());
            }
        }
        std::vector<OcrLine> lines;
        try {
            lines = read_ocr_from_input(img);
        } catch (const GuardError &ge) {
            set_error(ge.what());
            *json_out = dup_string(json{{"ok", false}, {"reason", ge.what()}}.dump());
            return 0;
        }

        std::string mode = domain_hint;
        std::optional<std::string> oven_target;
        if (prompt && *prompt) {
            std::string p_low = ascii_lower(trim_ws(prompt));
            if (p_low == "oven" || p_low == "oven_readout" || p_low == "oven_displayed" ||
                p_low == "radio" || p_low == "tuner" || p_low == "museum" || p_low == "sketch") {
                mode = p_low;
            } else if (auto t = oven_bind_cpp(prompt)) {
                mode = "oven_displayed";
                oven_target = *t;
            } else if (auto b = grounded_bind_cpp(prompt, false)) {
                mode = (*b)["domain"].get<std::string>();
            }
        }

        auto format_oven_readout = [&]() -> json {
            auto [c, f] = oven_readout_cpp(lines);
            return json{{"kind", "oven_readout"},
                        {"domain", "oven"},
                        {"celsius", c.to_string()},
                        {"fahrenheit", f.to_string()},
                        {"pair", json::array({c.to_string(), f.to_string()})},
                        {"lines", ocr_lines_to_json(lines)}};
        };
        auto format_oven_displayed = [&]() -> json {
            auto vals = oven_displayed_cpp(lines);
            json out = {{"kind", "oven_displayed"},
                        {"domain", "oven"},
                        {"values", vals},
                        {"lines", ocr_lines_to_json(lines)}};
            if (oven_target) out["target_unit"] = *oven_target;
            return out;
        };
        auto format_tuner = [&]() -> json {
            auto tr = tuner_readouts_cpp(lines);
            ExactDec delta = tr.a_val.sub(tr.b_val);
            return json{{"kind", "tuner_readouts"},
                        {"domain", "radio"},
                        {"first_label", tr.a_label},
                        {"first_mhz", tr.a_val.to_string()},
                        {"second_label", tr.b_label},
                        {"second_mhz", tr.b_val.to_string()},
                        {"difference_mhz", delta.to_string()},
                        {"pair", json::array({tr.a_label, tr.a_val.to_string(), tr.b_label,
                                              tr.b_val.to_string()})},
                        {"lines", ocr_lines_to_json(lines)}};
        };
        auto format_sketch = [&]() -> json {
            auto sk = sketch_tabs_cpp(lines);
            json tabs = json::array();
            for (const auto &t : sk.tabs) tabs.push_back({t.label, t.heading, t.body});
            return json{{"kind", "sketch_tabs"},
                        {"domain", "museum"},
                        {"title", sk.title},
                        {"tabs", tabs},
                        {"lines", ocr_lines_to_json(lines)}};
        };

        try {
            if (mode == "oven" || mode == "oven_readout") {
                *json_out = dup_string(format_oven_readout().dump());
                return 1;
            }
            if (mode == "oven_displayed") {
                *json_out = dup_string(format_oven_displayed().dump());
                return 1;
            }
            if (mode == "radio" || mode == "tuner") {
                *json_out = dup_string(format_tuner().dump());
                return 1;
            }
            if (mode == "museum" || mode == "sketch") {
                *json_out = dup_string(format_sketch().dump());
                return 1;
            }
            /* Auto-detect diagram type if no specific prompt/mode provided */
            for (auto fn : std::initializer_list<std::function<json()>>{
                     format_oven_readout, format_tuner, format_sketch, format_oven_displayed}) {
                try {
                    *json_out = dup_string(fn().dump());
                    return 1;
                } catch (const GuardError &) {
                }
            }
            *json_out = dup_string(json{{"ok", false},
                                        {"reason", "OCR lines did not match a supported diagram"},
                                        {"lines", ocr_lines_to_json(lines)}}
                                       .dump());
            return 0;
        } catch (const GuardError &ge) {
            set_error(ge.what());
            *json_out = dup_string(
                json{{"ok", false}, {"reason", ge.what()}, {"lines", ocr_lines_to_json(lines)}}
                    .dump());
            return 0;
        }
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_museum_perceive(const char *ocr_json, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!ocr_json || !json_out) {
            set_error("Null argument to anpm_museum_perceive");
            return -1;
        }
        std::string trimmed = trim_ws(ocr_json);
        if (trimmed.empty()) {
            set_error("Empty ocr_json");
            return -1;
        }
        json j;
        if (trimmed[0] != '{' && trimmed[0] != '[' && trimmed[0] != '"') {
            j = json{{"image", trimmed}};
        } else {
            j = json::parse(trimmed);
            if (j.is_string()) j = json{{"image", j.get<std::string>()}};
        }

        /* Mode A: Direct right_arrow(pixels) geometry check */
        if (j.is_object() && j.contains("pixels") && j["pixels"].is_array() &&
            !j.contains("image") && !j.contains("path") && !j.contains("word_rows")) {
            std::vector<std::pair<int, int>> pts;
            for (const auto &p : j["pixels"]) {
                if (!p.is_array() || p.size() != 2) {
                    set_error("pixels entries must be [x, y]");
                    return -1;
                }
                pts.emplace_back(p[0].get<int>(), p[1].get<int>());
            }
            bool ok = right_arrow_cpp(pts);
            *json_out = dup_string(
                json{{"right_arrow", ok}, {"ink_pixels", pts.size()}}.dump());
            return ok ? 1 : 0;
        }

        /* Mode B: Spatial OCR with PNG pixel arrow verification */
        if (j.is_object() && (j.contains("image") || j.contains("path"))) {
            std::filesystem::path img_path(
                j.contains("image") ? j["image"].get<std::string>() : j["path"].get<std::string>());
            json diagnostics = json::array();
            try {
                std::vector<OcrWordRow> rows;
                if (j.contains("word_rows") && j["word_rows"].is_array()) {
                    for (const auto &r : j["word_rows"]) {
                        OcrWordRow wr;
                        wr.line = parse_ocr_lines_json(json::array({r.at("line")}))[0];
                        wr.words = parse_ocr_lines_json(r.at("words"));
                        rows.push_back(std::move(wr));
                    }
                } else {
                    rows = read_ocr_word_rows_cpp(img_path);
                }
                RgbImage pic = decode_png_rgb(img_path);
                auto lines = spatial_ocr_cpp(rows, pic, diagnostics);
                auto sk = sketch_tabs_cpp(lines);
                json tabs = json::array();
                for (const auto &t : sk.tabs) tabs.push_back({t.label, t.heading, t.body});
                *json_out = dup_string(json{{"lines", ocr_lines_to_json(lines)},
                                            {"diagnostics", diagnostics},
                                            {"title", sk.title},
                                            {"tabs", tabs}}
                                           .dump());
                return 1;
            } catch (const GuardError &ge) {
                set_error(ge.what());
                *json_out = dup_string(
                    json{{"ok", false}, {"reason", ge.what()}, {"diagnostics", diagnostics}}
                        .dump());
                return 0;
            }
        }

        /* Mode C: Pre-parsed OCR lines array or {"lines": [...]} */
        try {
            json arr = j.is_array() ? j : (j.contains("lines") ? j["lines"] : j.at("ocr"));
            auto lines = parse_ocr_lines_json(arr);
            auto sk = sketch_tabs_cpp(lines);
            json tabs = json::array();
            for (const auto &t : sk.tabs) tabs.push_back({t.label, t.heading, t.body});
            *json_out = dup_string(json{{"lines", ocr_lines_to_json(lines)},
                                        {"diagnostics", json::array()},
                                        {"title", sk.title},
                                        {"tabs", tabs}}
                                       .dump());
            return 1;
        } catch (const GuardError &ge) {
            set_error(ge.what());
            *json_out = dup_string(json{{"ok", false}, {"reason", ge.what()}}.dump());
            return 0;
        }
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_grounded_dendrites_discover(const char *store_path, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!store_path || !*store_path || !json_out) {
            set_error("Null argument to anpm_grounded_dendrites_discover");
            return -1;
        }
        std::filesystem::path dir;
        std::optional<json> lesson, changed;
        bool dry_run = false;
        std::string sp = trim_ws(store_path);
        if (!sp.empty() && sp[0] == '{') {
            json cfg = json::parse(sp);
            if (!cfg.contains("store_path") || !cfg["store_path"].is_string()) {
                set_error("Missing store_path in discovery config JSON");
                return -1;
            }
            dir = cfg["store_path"].get<std::string>();
            if (cfg.contains("lesson") && cfg["lesson"].is_object()) lesson = cfg["lesson"];
            if (cfg.contains("changed_contract") && cfg["changed_contract"].is_object()) {
                changed = cfg["changed_contract"];
            }
            dry_run = cfg.value("dry_run", false);
        } else {
            dir = sp;
        }
        json res = dendrites_discover_cpp(dir, lesson ? &*lesson : nullptr,
                                          changed ? &*changed : nullptr, dry_run);
        *json_out = dup_string(res.dump());
        return 1;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_grounded_dendrites_resolve(const char *store_path, const char *req_json,
                                    char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!store_path || !*store_path || !json_out) {
            set_error("Null argument to anpm_grounded_dendrites_resolve");
            return -1;
        }
        std::filesystem::path dir(store_path);
        json req = json::object();
        if (req_json && *req_json && std::strcmp(req_json, "null") != 0) {
            req = json::parse(req_json);
            if (!req.is_object()) {
                set_error("req_json must be a JSON object or null");
                return -1;
            }
        }

        /* Case 1: Empty request -> return inventory + ports */
        if (req.empty()) {
            char *inv_str = nullptr;
            int rc = anpm_link_inventory(dir.c_str(), &inv_str);
            json inv = (rc == 1 && inv_str) ? json::parse(inv_str) : json{{"links", json::array()}};
            if (inv_str) anpm_store_free(inv_str);
            StoreHandle store(dir);
            auto [prods, cons] = contract_ports_cpp(store_records_cpp(store.ptr, false));
            json p_arr = json::array(), c_arr = json::array();
            for (const auto &p : prods) p_arr.push_back({{"contract", p.row["contract"]}, {"ocr_node", p.ocr_node}});
            for (const auto &c : cons)
                c_arr.push_back({{"contract", c.row["contract"]}, {"source", c.src}, {"target", c.dst}});
            json out = {{"inventory", inv}, {"producers", p_arr}, {"consumers", c_arr}};
            *json_out = dup_string(out.dump());
            return 1;
        }

        /* Case 2: Oven shorthand via prompt, target_unit, or source_unit */
        if (req.contains("prompt") || req.contains("target_unit") || req.contains("source_unit")) {
            std::string source;
            if (req.contains("source_unit") && req["source_unit"].is_string()) {
                source = req["source_unit"].get<std::string>();
            } else {
                std::string target;
                if (req.contains("target_unit") && req["target_unit"].is_string()) {
                    target = req["target_unit"].get<std::string>();
                } else if (req.contains("prompt") && req["prompt"].is_string()) {
                    auto bound = oven_bind_cpp(req["prompt"].get<std::string>());
                    if (!bound) return 0;
                    target = *bound;
                }
                if (target != "C" && target != "F") return 0;
                source = (target == "C") ? "F" : "C";
            }
            if (source != "C" && source != "F") return 0;
            OvenRef ref = oven_reference_cpp(source);
            std::string p_str = ref.parent.dump();
            char *m_str = nullptr;
            int mrc = anpm_link_matching_targets(dir.c_str(), p_str.c_str(), ref.role.c_str(),
                                                 ref.input_type.c_str(), ref.output_type.c_str(),
                                                 &m_str);
            json targets = (mrc == 1 && m_str) ? json::parse(m_str) : json::array();
            if (m_str) anpm_store_free(m_str);

            json child = ref.child;
            if (targets.size() == 1 && targets[0].is_string() &&
                targets[0].get<std::string>() != contract_id_cpp(child)) {
                StoreHandle store(dir);
                if (auto ep = store_lookup_id_cpp(store.ptr, targets[0].get<std::string>(), false)) {
                    child = (*ep)["contract"];
                }
            }
            std::string c_str = child.dump();
            int resolved = anpm_link_resolve(dir.c_str(), p_str.c_str(), ref.role.c_str(),
                                             c_str.c_str(), ref.input_type.c_str(),
                                             ref.output_type.c_str());
            bool ok = (targets.size() <= 1 && resolved == 1);
            json out = {{"resolved", ok},
                        {"parent", ref.parent},
                        {"parent_id", contract_id_cpp(ref.parent)},
                        {"role", ref.role},
                        {"target", child},
                        {"target_id", contract_id_cpp(child)},
                        {"input_type", ref.input_type},
                        {"output_type", ref.output_type},
                        {"matching_targets", targets}};
            *json_out = dup_string(out.dump());
            return ok ? 1 : 0;
        }

        /* Case 3: Explicit parent/role/input_type/output_type (+ optional target) */
        if (!req.contains("parent") || !req["parent"].is_object() || !req.contains("role") ||
            !req["role"].is_string() || !req.contains("input_type") ||
            !req["input_type"].is_string() || !req.contains("output_type") ||
            !req["output_type"].is_string()) {
            set_error("req_json requires parent, role, input_type, output_type (or oven shorthand)");
            return -1;
        }
        std::string p_str = req["parent"].dump();
        std::string role = req["role"].get<std::string>();
        std::string in_t = req["input_type"].get<std::string>();
        std::string out_t = req["output_type"].get<std::string>();
        if (req.contains("target") && req["target"].is_object()) {
            std::string t_str = req["target"].dump();
            int resolved = anpm_link_resolve(dir.c_str(), p_str.c_str(), role.c_str(),
                                             t_str.c_str(), in_t.c_str(), out_t.c_str());
            json out = {{"resolved", resolved == 1},
                        {"parent_id", contract_id_cpp(req["parent"])},
                        {"target_id", contract_id_cpp(req["target"])},
                        {"role", role},
                        {"input_type", in_t},
                        {"output_type", out_t}};
            *json_out = dup_string(out.dump());
            return resolved == 1 ? 1 : 0;
        }
        char *m_str = nullptr;
        int mrc = anpm_link_matching_targets(dir.c_str(), p_str.c_str(), role.c_str(),
                                             in_t.c_str(), out_t.c_str(), &m_str);
        json targets = (mrc == 1 && m_str) ? json::parse(m_str) : json::array();
        if (m_str) anpm_store_free(m_str);
        json contracts = json::array();
        if (!targets.empty()) {
            StoreHandle store(dir);
            for (const auto &tid : targets) {
                if (tid.is_string()) {
                    if (auto ep = store_lookup_id_cpp(store.ptr, tid.get<std::string>(), false)) {
                        contracts.push_back((*ep)["contract"]);
                    }
                }
            }
        }
        json out = {{"resolved", !targets.empty()},
                    {"targets", targets},
                    {"contracts", contracts}};
        *json_out = dup_string(out.dump());
        return !targets.empty() ? 1 : 0;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

int anpm_grounded_handle(const char *store_path, const char *prompt, const char *reference_iso,
                         const char *image_json, char **json_out) {
    clear_error();
    if (json_out) *json_out = nullptr;
    try {
        if (!store_path || !*store_path || !prompt || !json_out) {
            set_error("Null argument to anpm_grounded_handle");
            return -1;
        }
        std::string prompt_str(prompt);
        std::string trimmed_prompt = rtrim_ws(rstrip_chars(rtrim_ws(prompt_str), ".?!"));
        auto request = grounded_bind_cpp(trimmed_prompt, false);
        auto target = oven_bind_cpp(prompt_str);
        if (target.has_value()) {
            request = json{{"domain", "oven"}, {"prompt", prompt_str}, {"target_unit", *target}};
        }
        if (request.has_value()) {
            (*request)["prompt"] = prompt_str;
        }
        ImageInput img = parse_image_json(image_json);
        if (!request.has_value() && !img.present) {
            return 0;
        }

        std::string domain = request ? (*request)["domain"].get<std::string>() : "";
        std::optional<json> context = request ? grounded_contract_cpp(*request) : std::nullopt;
        json evidence = json::object();
        if (reference_iso && *reference_iso) evidence["instant"] = std::string(reference_iso);
        if (img.present && !img.path.empty()) evidence["image"] = img.path;
        if (img.quote) evidence["quote"] = *img.quote;

        std::string reason;
        if (domain == "retail" && !evidence.contains("quote")) {
            reason = "The retail quote is unavailable: no quote supplied";
        }
        if (img.present && domain != "oven" && domain != "museum" && domain != "radio") {
            reason = "The selected operation does not consume the attached PNG.";
        }
        if (img.present && !request.has_value() && ascii_lower(prompt_str).find("oven") != std::string::npos) {
            reason = "The oven request must identify one setting and one target unit.";
        }
        if (reason.empty() && (domain == "oven" || domain == "museum" || domain == "radio") &&
            !img.present) {
            reason = "This request needs an attached PNG.";
        }

        StoreHandle store(store_path);
        std::optional<OvenComposeOut> composed;
        std::optional<EvalResult> result;
        if (target.has_value()) {
            composed = oven_compose_cpp(store.ptr, store.path, img, *target, img.qualification,
                                        img.allow_direct);
            reason = composed->reason;
        } else if (reason.empty() && request.has_value()) {
            auto [res_opt, rsn] =
                grounded_try_serve_cpp(store.ptr, *request, evidence, img.present ? &img : nullptr);
            result = std::move(res_opt);
            reason = std::move(rsn);
        }

        if (!result.has_value() && !composed.has_value() && domain == "temperature" && !img.present) {
            return 0;
        }

        json stages = json::array();
        json admissions = json::array();
        auto add_stage = [&](const std::string &name, const std::string &label,
                             const std::string &status, const json &details) {
            stages.push_back({{"name", name}, {"label", label}, {"status", status}, {"details", details}});
        };
        auto add_admission = [&](const std::string &kind, const std::string &label,
                                 const std::string &status, const json &details) {
            admissions.push_back(
                {{"kind", kind}, {"label", label}, {"status", status}, {"details", details}});
        };

        json sources = json::object();
        if (img.present && !img.path.empty()) {
            sources["attachment"] = std::filesystem::path(img.path).filename().string();
        }
        if (evidence.contains("quote")) sources["retail_quote"] = evidence["quote"];
        if (domain == "calendar" && reference_iso && *reference_iso) {
            sources["clock"] = std::string(reference_iso);
        }

        json run = {{"variant", "grounded_desktop"},
                    {"bindings", request ? *request : json::object()},
                    {"skill", domain.empty() ? json(nullptr) : json(domain)},
                    {"graph", {{"primitives", json::object()}}},
                    {"training_junctions", json::array()},
                    {"router_work", json::object()},
                    {"reason", reason},
                    {"evidence", sources},
                    {"graph_policy", GROUNDED_POLICY},
                    {"prompt_rows", 0},
                    {"decode_rows", 0}};

        add_stage("bind", "Bind request and supplied evidence", request ? "ok" : "abstain",
                  {{"domain", domain.empty() ? json(nullptr) : json(domain)},
                   {"evidence", sources},
                   {"authority", "Grounded request grammar"}});

        /* Branch 1: Oven -> temperature dendrite composition */
        if (composed.has_value()) {
            const json &trace = composed->trace;
            run["context_trace"] = trace;
            run["variant"] = "oven_temperature_composition";
            run["skill"] = "oven";
            run["bindings"] = trace["bindings"];
            add_stage("plan", "Oven \xe2\x86\x92 temperature dendrite",
                      composed->answer ? "ok" : "deferred",
                      {{"pathways", trace["pathways"]},
                       {"edges", trace["edges"]},
                       {"dendrite", trace["link"]},
                       {"bindings", trace["bindings"]},
                       {"reason", reason}});
            std::string route = composed->answer ? "ANPM + OCR" : "ANPM \xe2\x86\x92 Inkling fallback + OCR";
            if (!trace["nodes"].empty()) {
                std::map<std::string, json> values;
                for (const auto &n : trace["nodes"]) values[n["id"].get<std::string>()] = n["value"];
                for (const auto &path : trace["pathways"]) {
                    std::string pcid = path["contract_id"].get<std::string>();
                    std::vector<json> executed;
                    for (const auto &n : trace["nodes"]) {
                        if (n["contract_id"].get<std::string>() == pcid) executed.push_back(n);
                    }
                    if (!executed.empty()) {
                        add_admission("hit", path["role"].get<std::string>(), "ok",
                                      {{"contract", path["contract"]}, {"execution_route", route}});
                        for (const auto &node : executed) {
                            json consumed = json::array();
                            std::string op = node["op"].get<std::string>();
                            if (op == "source_celsius" || op == "source_fahrenheit") {
                                consumed = json::array({trace["bindings"]["number"],
                                                        trace["bindings"]["source_unit"]});
                            } else if (op == "source_png") {
                                consumed = json::array({img.path});
                            } else {
                                for (const auto &inp_id : node["inputs"]) {
                                    consumed.push_back(values[inp_id.get<std::string>()]);
                                }
                            }
                            std::string label = replace_all(op, "_", " ");
                            if (!label.empty()) label[0] = static_cast<char>(std::toupper(static_cast<unsigned char>(label[0])));
                            add_stage("node_" + node["id"].get<std::string>(), label, "ok",
                                      {{"node", node["local_index"]},
                                       {"node_id", node["id"]},
                                       {"operation", op},
                                       {"operand_nodes", node["inputs"]},
                                       {"input_value", consumed},
                                       {"output_value", node["value"]},
                                       {"execution_us", node["execution_us"]},
                                       {"candidate_only", false}});
                        }
                    }
                }
            }
            if (composed->answer) {
                json prog = json::array();
                for (const auto &n : trace["nodes"]) prog.push_back(n["op"]);
                run["accepted"] = true;
                run["route"] = "moc";
                run["route_kind"] = "anpm_evidence";
                run["execution_route"] = route;
                run["answer"] = *composed->answer;
                run["program"] = prog;
                add_stage("native", "Inkling inference", "skipped", {{"execution", reason}});
                add_stage("finish", "Answer from oven and temperature pathways", "ok",
                          {{"answer", run["answer"]}});
                run["stages"] = stages;
                run["admissions"] = admissions;
                *json_out = dup_string(run.dump());
                return 1;
            }
        }

        /* Branch 2: Direct admitted grounded graph hit */
        if (result.has_value() && context.has_value()) {
            std::string medium;
            if (domain == "oven" || domain == "museum" || domain == "radio") medium = "OCR";
            else if (domain == "retail") medium = "retail quote";
            else if (domain == "calendar") medium = "clock";
            run["execution_route"] = medium.empty() ? "ANPM only" : ("ANPM + " + medium);
            run["route_kind"] = medium.empty() ? "anpm_only" : "anpm_evidence";
            auto saved = store_lookup_execution_cpp(store.ptr, *context);
            json graph = saved ? (*saved)["graph"] : json::object();
            json names = json::array();
            json operand_edges = json::array();
            if (graph.contains("nodes")) {
                for (const auto &n : graph["nodes"]) {
                    names.push_back(n["op"]);
                    operand_edges.push_back(n["inputs"]);
                }
            }
            add_admission("hit", "Previously validated procedure", "ok",
                          {{"contract", *context}, {"execution_route", run["execution_route"]}});
            run["accepted"] = true;
            run["route"] = "moc";
            run["answer"] = result->answer;
            run["program"] = names;
            run["compiled_graph"] = graph;
            add_stage("plan", "Load typed graph", "ok",
                      {{"program", names},
                       {"candidate_only", false},
                       {"origin", "teacher_graph"},
                       {"operand_edges", operand_edges}});
            for (const auto &node : result->trace) {
                int i = node["node"].get<int>();
                std::string op = node["op"].get<std::string>();
                json in_vals = json::array();
                for (const auto &j : node["inputs"]) {
                    int ji = j.get<int>();
                    for (const auto &prev : result->trace) {
                        if (prev["node"].get<int>() == ji) {
                            in_vals.push_back(prev["output"]);
                            break;
                        }
                    }
                }
                std::string label = replace_all(op, "_", " ");
                if (!label.empty()) label[0] = static_cast<char>(std::toupper(static_cast<unsigned char>(label[0])));
                add_stage("node_" + std::to_string(i) + "_" + op, label, "ok",
                          {{"node", i},
                           {"operation", op},
                           {"input_value", in_vals},
                           {"output_value", node["output"]},
                           {"operand_nodes", node["inputs"]},
                           {"candidate_only", false}});
            }
            add_stage("native", "Inkling inference", "skipped", {{"execution", reason}});
            add_stage("finish", "Answer from admitted procedure", "ok", {{"answer", run["answer"]}});
            run["stages"] = stages;
            run["admissions"] = admissions;
            *json_out = dup_string(run.dump());
            return 1;
        }

        /* Branch 3: Miss -> gather OCR, try admitted clarification, else fallback payload */
        json miss_details = {{"reason", reason}};
        if (context) miss_details["contract"] = *context;
        add_admission(request ? "miss" : "unrecognized", "ANPM deferred to Inkling", "miss",
                      miss_details);

        json teacher_inputs = sources;
        std::vector<OcrLine> ocr_lines;
        bool has_ocr = false;
        if (img.present) {
            try {
                if (composed && composed->has_lines) {
                    ocr_lines = composed->lines;
                    has_ocr = true;
                } else {
                    ocr_lines = read_ocr_from_input(img);
                    has_ocr = true;
                }
                json ocr_arr = json::array();
                for (const auto &l : ocr_lines) {
                    ocr_arr.push_back(
                        {{"text", l.text}, {"bounds", json::array({l.left, l.top, l.right, l.bottom})}});
                }
                teacher_inputs["OCR from the attached PNG"] = ocr_arr;
            } catch (const std::exception &e) {
                teacher_inputs["OCR error"] = e.what();
            }
        }

        auto missing = clarification_oven_observation(target, img.present,
                                                      has_ocr ? &ocr_lines : nullptr);
        if (missing.has_value()) {
            json c_ctx = missing->contract();
            std::string c_key = contract_id_cpp(c_ctx);
            try {
                auto rec = store_lookup_execution_cpp(store.ptr, c_ctx);
                if (rec && rec->contains("graph") &&
                    (*rec)["graph"] == clarification_graph_for(missing->reason)) {
                    const json &g = (*rec)["graph"];
                    std::string out_op =
                        g["nodes"][static_cast<size_t>(g["output"].get<int>())]["op"].get<std::string>();
                    std::string ans = clarification_render(out_op, missing->value);
                    std::string med = (missing->reason == "oven_unreadable_setting") ? " + OCR" : "";
                    run["route"] = "moc";
                    run["route_kind"] = "anpm_clarification";
                    run["execution_route"] = "ANPM clarification" + med;
                    run["negative_lesson"] = {
                        {"decision", "hit"}, {"reason", missing->reason}, {"contract", c_ctx}};
                    run["accepted"] = true;
                    run["answer"] = ans;
                    run["compiled_graph"] = g;
                    run["program"] = (*rec)["program"];
                    add_admission("hit", "Admitted clarification", "ok",
                                  {{"contract", c_ctx}, {"reason", missing->reason}});
                    for (size_t i = 0; i < g["nodes"].size(); ++i) {
                        const auto &nd = g["nodes"][i];
                        std::string op = nd["op"].get<std::string>();
                        std::string label = replace_all(op, "_", " ");
                        if (!label.empty()) label[0] = static_cast<char>(std::toupper(static_cast<unsigned char>(label[0])));
                        add_stage("node_" + std::to_string(i) + "_" + op, label, "ok",
                                  {{"node", static_cast<int>(i)},
                                   {"node_id", c_key + "/" + std::to_string(i)},
                                   {"operation", op},
                                   {"operand_nodes", nd["inputs"]},
                                   {"input_value", json::array({missing->value})},
                                   {"output_value", i == 0 ? missing->value : ans},
                                   {"candidate_only", false}});
                    }
                    add_stage("native", "Inkling inference", "skipped",
                              {{"execution", "Verified clarification with current evidence"}});
                    add_stage("finish", "Answer from the clarification pathway", "ok",
                              {{"answer", ans}});
                    run["stages"] = stages;
                    run["admissions"] = admissions;
                    *json_out = dup_string(run.dump());
                    return 1;
                }
            } catch (const std::exception &e) {
                run["negative_lesson"] = {
                    {"decision", "unavailable"}, {"reason", missing->reason}, {"error", e.what()}};
            }
        }

        teacher_inputs["missing information or gate decision"] = reason;
        std::string medium;
        if (teacher_inputs.contains("OCR from the attached PNG")) medium = "OCR";
        else if (evidence.contains("quote")) medium = "retail quote";
        else if (domain == "calendar") medium = "clock";
        run["accepted"] = false;
        run["route"] = "fallback";
        run["route_kind"] = "fallback";
        run["execution_route"] =
            "ANPM \xe2\x86\x92 Inkling fallback" + (medium.empty() ? "" : (" + " + medium));
        run["teacher_inputs"] = teacher_inputs;
        run["clarification_candidate"] = missing.has_value();
        if (missing) {
            run["clarification_observation"] = {
                {"reason", missing->reason}, {"value", missing->value}, {"contract", missing->contract()}};
        }
        run["stages"] = stages;
        run["admissions"] = admissions;
        *json_out = dup_string(run.dump());
        return 0;
    } catch (const std::exception &e) {
        set_error(e.what());
        return -1;
    }
}

} // extern "C"
