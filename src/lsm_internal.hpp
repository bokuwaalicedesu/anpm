#pragma once
#include "anpm/lsm.hpp"
#include <array>
#include <memory>
#include <unordered_map>
#include <vector>

namespace anpm::lsm {
using json = nlohmann::json;
using Features = std::vector<std::string>;
using Weights = std::vector<float>;
constexpr size_t max_tokens = 512, max_span_count = 32;
constexpr unsigned hidden_width = 32;
constexpr float confidence_floor = 0.47f;
inline const Features labels = {"O",        "TOTAL",  "QTY",      "ITEM",      "PRICE",      "OWNER",
                                "TARGET",   "UNIT",   "LINE",     "GOAL_UNIT", "GOAL_LINE",  "ACTOR",
                                "PLACE1",   "PLACE2", "ASK1",     "ASK2",      "QUALIFYING", "FINAL",
                                "CROSSING", "TIME",   "OFFICIAL", "VETO",      "CANCEL"};
inline const Features edges = {"none", "quantity_of", "price_of", "refers_to", "asks_about", "placed"};
struct Token {
    std::string word, shape;
    size_t begin, end, sentence;
    bool question = false;
    enum Repetition { none, previous, later };
    Repetition repeated = none;
};
using Tokens = std::vector<Token>;
struct Net {
    unsigned n = 0;
    unsigned width = 0;
    std::unordered_map<std::string, Weights> features;
    Weights classifier;
    Weights forward(const Features &f, Weights &h) const;
};
struct Model {
    Net spans, links;
    std::string id, corpus;
    Features tag_names = labels, edge_names = edges;
};
Tokens tokenize(const std::string &raw);
Features context(const Tokens &, size_t);
Features pair_features(const Tokens &, const std::vector<unsigned> &, size_t, size_t,
                       const Features &tag_names = labels);
bool valid_name(const std::string &name);
std::string digest(std::string_view);
std::string serialize(const Model &);
Model load_bytes(std::string_view);
json infer(const Model &, const std::string &, bool scores = false);
} // namespace anpm::lsm
