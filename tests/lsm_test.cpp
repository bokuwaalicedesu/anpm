#include "lsm_internal.hpp"
#include <atomic>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <limits>
#include <thread>
#include <unistd.h>

namespace fs = std::filesystem;
using namespace anpm::lsm;
namespace {
void check(bool ok, const char *where) {
    if (!ok)
        throw std::runtime_error(where);
}
Model fixture(unsigned n) {
    Model m;
    m.spans.n = labels.size();
    m.links.n = edges.size();
    m.spans.features["bias"] = Weights(labels.size());
    m.spans.features["bias"][n] = 15.f;
    m.links.features["bias"] = Weights(edges.size());
    m.corpus = digest("fixture");
    return m;
}
} // namespace
int main() {
    auto path = fs::temp_directory_path() / ("anpm-lsm-" + std::to_string(getpid()));
    if (!fs::create_directory(path))
        return 1;
    struct Cleanup {
        fs::path dir;
        ~Cleanup() {
            std::error_code ec;
            fs::remove_all(dir, ec);
        }
    } cleaner{path};
    const auto target = path / "active.lsm";
    auto save = [&](const std::string &bytes) {
        auto temp = path / "pending";
        std::ofstream(temp, std::ios::binary) << bytes;
        fs::rename(temp, target);
    };
    auto data = serialize(fixture(1)), other = serialize(fixture(2));
    check(data.size() == other.size(), "test requires equal-size images");
    auto reject_payload = [](std::string candidate) {
        bool invalid = false;
        try {
            (void)load_bytes("ALSM01" + digest(candidate) + candidate);
        } catch (const std::exception &) {
            invalid = true;
        }
        check(invalid, "malformed CBOR with valid digest");
    };
    const auto payload = data.substr(70);
    reject_payload(payload + "extra");
    reject_payload(payload.substr(0, payload.size() - 1));
    reject_payload(std::string(1, static_cast<char>(0xbf)) + payload.substr(1)); // Indefinite map
    auto nonfinite = fixture(1);
    nonfinite.spans.features["bias"][1] = std::numeric_limits<float>::quiet_NaN();
    reject_payload(serialize(nonfinite).substr(70));
    auto mismatched = fixture(1);
    mismatched.spans.features["bias"].pop_back();
    reject_payload(serialize(mismatched).substr(70));
    bool absent = false;
    try {
        (void)predict(target, "test");
    } catch (const std::exception &) {
        absent = true;
    }
    check(absent, "missing model");
    save(data);
    auto first = predict(target, "Zoë $31.75");
    check(first["spans"][0]["end"] == 4 && first["spans"][1]["begin"] == 5 &&
              first["spans"][1]["end"] == 11,
          "UTF-8 offsets");
    check(first["loads"] == 1 && predict(target, "test")["loads"] == 0, "cache lifetime");
    auto budget = predict(target, std::string(5000, 'x'));
    check(budget["status"] == "resource_limit" && budget["forwards"] == 0, "bounds");
    std::string full;
    for (int i = 0; i < 512; ++i)
        full += "x ";
    check(tokens(full).size() == 512, "full token budget");
    auto crowded = predict(target, full);
    check(crowded.at("reason") == "span budget" && crowded.at("spans").empty() &&
              crowded.at("relations").empty(),
          "bounded evidence");
    auto over = predict(target, full + "x");
    check(over.at("reason") == "token budget" && over.at("forwards") == 0,
          "token limit before inference");
    auto repeated = tokenize("apples apple apple pears");
    check(repeated[0].repeated == Token::later && repeated[1].repeated == Token::previous &&
              repeated[2].repeated == Token::previous && repeated[3].repeated == Token::none,
          "preserve original first-match direction");
    std::atomic<bool> ok{true};
    auto serve = [&] {
        try {
            for (int i = 0; i < 100; ++i) {
                auto run = predict(target, "one two");
                auto &spans = run["spans"];
                if (spans.size() != 2 || spans[0]["label"] != spans[1]["label"])
                    ok = false;
            }
        } catch (const std::exception &) {
            ok = false;
        }
    };
    std::thread a(serve), b(serve);
    for (int i = 0; i < 60; ++i)
        save(i % 2 ? data : other);
    a.join();
    b.join();
    check(ok, "inconsistent generation");
    data.back() ^= 1;
    save(data);
    bool rejected = false;
    try {
        (void)predict(target, "test");
    } catch (const std::exception &) {
        rejected = true;
    }
    check(rejected, "corrupt replacement reused a trusted version");
    std::cout << "LSM byte alignment, limits, pinning, atomic replacement and integrity passed\n";
}
