#pragma once
#include <nlohmann/json.hpp>
#include <chrono>
#include <filesystem>
#include <stdexcept>
#include <string>

namespace anpm::scene {
namespace fs = std::filesystem;
using std::string;
using json = nlohmann::json;
using Clock = std::chrono::steady_clock;
void require(bool cond, const string &why);
string file(const fs::path &, size_t);
void save(const fs::path &, const string &);
void write(const fs::path &, const json &);
string hash(const string &);
string id();
double ms(Clock::time_point);
struct Scratch {
    fs::path dir;
    Scratch();
    Scratch(const Scratch &) = delete;
    ~Scratch();
};
struct Renderer {
    int timeout = 25;
    string backend = "software";
    json invoke(string mode, string body, string selected);
    json render(const fs::path &dir, int width, int height);
    json parse(const string &source);
};
} // namespace anpm::scene
