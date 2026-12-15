#include "anpm/goods_ir.h"
#include "anpm/graph_codec.h"
#include "anpm/links.h"
#include "anpm/retail.h"
#include "anpm/store.h"

#include <nlohmann/json.hpp>

#include <sys/stat.h>
#include <unistd.h>

#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <string>
#include <vector>

using json = nlohmann::json;
namespace fs = std::filesystem;

namespace {

int g_checks = 0;

#define REQUIRE(cond)                                                                              \
    do {                                                                                           \
        ++g_checks;                                                                                \
        if (!(cond)) {                                                                             \
            std::cerr << "FAIL " << __FILE__ << ":" << __LINE__ << ": " << #cond                   \
                      << " | last_error='" << (anpm_retail_last_error() ? anpm_retail_last_error() : "") \
                      << "'" << std::endl;                                                         \
            std::exit(1);                                                                          \
        }                                                                                          \
    } while (0)

struct RetailStr {
    char *p = nullptr;
    ~RetailStr() { if (p) anpm_retail_free(p); }
    char **out() {
        if (p) { anpm_retail_free(p); p = nullptr; }
        return &p;
    }
    json parse() const {
        REQUIRE(p != nullptr);
        return json::parse(p);
    }
    std::string str() const {
        REQUIRE(p != nullptr);
        return std::string(p);
    }
};

struct TempDir {
    fs::path path;
    explicit TempDir(const char *prefix) {
        std::string tmpl = std::string("/tmp/") + prefix + "_XXXXXX";
        std::vector<char> buf(tmpl.begin(), tmpl.end());
        buf.push_back('\0');
        char *res = ::mkdtemp(buf.data());
        REQUIRE(res != nullptr);
        path = fs::path(res);
    }
    ~TempDir() {
        std::error_code ec;
        fs::remove_all(path, ec);
    }
};

std::string to_hex_str(const uint8_t *data, size_t len) {
    static constexpr char kHex[] = "0123456789abcdef";
    std::string s(len * 2, '\0');
    for (size_t i = 0; i < len; ++i) {
        s[2 * i] = kHex[(data[i] >> 4) & 0xF];
        s[2 * i + 1] = kHex[data[i] & 0xF];
    }
    return s;
}

std::vector<uint8_t> read_all_bytes(const fs::path &p) {
    std::ifstream ifs(p, std::ios::binary);
    REQUIRE(ifs.good());
    return std::vector<uint8_t>(std::istreambuf_iterator<char>(ifs), {});
}

void write_all_bytes(const fs::path &p, const std::vector<uint8_t> &b) {
    std::ofstream ofs(p, std::ios::binary);
    REQUIRE(ofs.good());
    ofs.write(reinterpret_cast<const char *>(b.data()), static_cast<std::streamsize>(b.size()));
    REQUIRE(ofs.good());
}

json money_train_req(const std::string &op, const std::string &base, const std::string &param,
                     const std::string &action, const std::string &answer) {
    return {
        {"example", {
            {"id", "fixture"},
            {"operation", op},
            {"base", base},
            {"parameter", param},
            {"prompt", "A purchase starts at USD " + base + ". " + action + ". What is the new total?"},
        }},
        {"response", {
            {"id", "fixture"},
            {"finish_reason", "stop"},
            {"prompt_rows", 3},
            {"answer", answer},
        }},
    };
}

/* ============================================================================
 * 1. Money Composition & Learning Tests
 * ============================================================================ */
void test_money_composition() {
    TempDir td("anpm_money");
    std::string sp = td.path.string();
    auto query = [](const std::string &act) {
        return "A purchase starts at USD 120. " + act + ". What is the final total?";
    };
    std::string q = query("Add a fixed handling fee of USD 8, then apply a 25% discount");

    // Unadmitted abstains
    {
        RetailStr out;
        REQUIRE(anpm_money_serve(sp.c_str(), q.c_str(), out.out()) == 1);
        json r = out.parse();
        REQUIRE(r["accepted"] == false);
        REQUIRE(r["nodes"].empty());
    }

    // Literal-only candidate rejected
    {
        RetailStr out;
        json bad = money_train_req("flat_fee", "64", "7", "Add a fixed handling fee of USD 7", "USD 71\n71 = 71");
        REQUIRE(anpm_money_learn(sp.c_str(), bad.dump().c_str(), out.out()) == 1);
        REQUIRE(out.parse()["status"] == "rejected");
    }

    // Train flat_fee only -> partial plan abstains with zero nodes
    {
        RetailStr out;
        json req = money_train_req("flat_fee", "64", "7", "Add a fixed handling fee of USD 7", "USD 71\n64 + 7 = 71");
        REQUIRE(anpm_money_learn(sp.c_str(), req.dump().c_str(), out.out()) == 1);
        json r = out.parse();
        REQUIRE(r["status"] == "admitted");
        REQUIRE(r["qualification"]["type_compatible"].get<int>() >
                r["qualification"]["fit_teacher_number"].get<int>());
        for (const auto &c : r["qualification"]["checks"]) {
            REQUIRE(c["actual"] == c["expected"]);
        }
        // Duplicate train -> known
        REQUIRE(anpm_money_learn(sp.c_str(), req.dump().c_str(), out.out()) == 1);
        REQUIRE(out.parse()["status"] == "known");
    }
    {
        RetailStr out;
        REQUIRE(anpm_money_serve(sp.c_str(), q.c_str(), out.out()) == 1);
        json r = out.parse();
        REQUIRE(r["accepted"] == false);
        REQUIRE(r["nodes"].empty());
        REQUIRE(r["reason"].get<std::string>().find("No admitted") != std::string::npos);
    }

    // Train discount -> full composition executes with inter-graph pathway edge
    {
        RetailStr out;
        json req = money_train_req("discount", "80", "15", "Apply a 15% discount", "USD 68\n80 - 80 * 0.15 = 68");
        REQUIRE(anpm_money_learn(sp.c_str(), req.dump().c_str(), out.out()) == 1);
        REQUIRE(out.parse()["status"] == "admitted");
    }
    {
        RetailStr out;
        REQUIRE(anpm_money_serve(sp.c_str(), q.c_str(), out.out()) == 1);
        json r = out.parse();
        REQUIRE(r["accepted"] == true);
        REQUIRE(r["total"] == "96.00");
        REQUIRE(r["answer"] == "USD 96.00");
        REQUIRE(r["plan_candidates"].size() == 2);
        REQUIRE(r["pathways"].size() == 2);
        json source = r["pathways"][0];
        json sink = r["pathways"][1];
        json bridges = json::array();
        for (const auto &e : r["edges"]) if (e["kind"] == "pathway") bridges.push_back(e);
        REQUIRE(bridges.size() == 1);
        REQUIRE(bridges[0]["source"] == source["output_node"]);
        bool found_consumer = false;
        for (const auto &n : r["nodes"]) {
            if (n["id"] == bridges[0]["target"]) {
                REQUIRE(n["contract_id"] == sink["contract_id"]);
                REQUIRE(n["input_values"] == json::array({"128"}));
                found_consumer = true;
            }
        }
        REQUIRE(found_consumer);
    }

    // Order reversal & unordered zero-fee abstention
    {
        RetailStr out;
        std::string rev_q = query("Apply a 25% discount, then add a fixed handling fee of USD 8");
        REQUIRE(anpm_money_serve(sp.c_str(), rev_q.c_str(), out.out()) == 1);
        json r = out.parse();
        REQUIRE(r["accepted"] == true);
        REQUIRE(r["total"] == "98.00");
        REQUIRE(r["pathways"][0]["operation"] == "discount");
        REQUIRE(r["pathways"][1]["operation"] == "flat_fee");

        std::string zero_q = query("Add a fixed handling fee of USD 0 and apply a 25% discount");
        REQUIRE(anpm_money_serve(sp.c_str(), zero_q.c_str(), out.out()) == 1);
        json rz = out.parse();
        REQUIRE(rz["accepted"] == false);
        REQUIRE(rz["nodes"].empty());
        for (const auto &pc : rz["plan_candidates"]) REQUIRE(pc["selected"] == false);
    }

    // Different domain returns 0; out-of-contract prompts abstain
    {
        RetailStr out;
        REQUIRE(anpm_money_serve(sp.c_str(), "What city is this?", out.out()) == 0);
        REQUIRE(out.p == nullptr);
        std::string ex = "The starting price is USD 48. Add a handling fee of USD 4 followed by take 10% off. Give the final total.";
        REQUIRE(anpm_money_serve(sp.c_str(), ex.c_str(), out.out()) == 1);
        REQUIRE(out.parse()["total"] == "46.80");
        for (const char *bad : {"Apply a 101% discount", "Add a fixed fee of EUR 4",
                                "Add a fixed fee of USD 3, then give me a shipping date",
                                "Add a fixed fee of USD 2 and calculate tax"}) {
            REQUIRE(anpm_money_serve(sp.c_str(), query(bad).c_str(), out.out()) == 1);
            REQUIRE(out.parse()["accepted"] == false);
        }
    }
    std::cout << "[PASS] money_composition\n";
}

/* ============================================================================
 * 2. Learned Order & Order Checkpoint Tests
 * ============================================================================ */
void test_learned_order() {
    TempDir td("anpm_order");
    std::string sp = td.path.string();
    std::string q = "The starting price is USD 110. Add a USD 6 fee before applying a 10% discount.";

    // Train model from contrastive rows covering both mention orders
    json rows = json::array({
        {{"features", json::array({"between:before"})}, {"label", "forward"}, {"mention_order", json::array({"flat_fee", "discount"})}},
        {{"features", json::array({"between:before"})}, {"label", "forward"}, {"mention_order", json::array({"discount", "flat_fee"})}},
    });
    RetailStr model_s;
    REQUIRE(anpm_learned_order_train(rows.dump().c_str(), model_s.out()) == 1);
    json model = model_s.parse();
    REQUIRE(model["schema"] == "anpm.order-model.v1");
    REQUIRE(model["features"]["between:before"]["direction"] == "forward");
    REQUIRE(model["features"]["between:before"]["support"] == 2);

    // Conflict drops feature; repeated single mention order drops feature
    {
        json conflict = rows;
        conflict.push_back({{"features", json::array({"between:before"})}, {"label", "reverse"},
                            {"mention_order", json::array({"flat_fee", "discount"})}});
        RetailStr m2;
        REQUIRE(anpm_learned_order_train(conflict.dump().c_str(), m2.out()) == 1);
        REQUIRE(m2.parse()["features"].empty());

        json single_order = json::array();
        for (int i = 0; i < 10; ++i) single_order.push_back(rows[0]);
        REQUIRE(anpm_learned_order_train(single_order.dump().c_str(), m2.out()) == 1);
        REQUIRE(m2.parse()["features"].empty());
    }

    // Teacher observation labeling (forward, reverse, abstain CLARIFY, rejected limit/tie)
    {
        json totals = {{"flat_fee/discount", "104.40"}, {"discount/flat_fee", "105.00"}};
        json tie = {{"flat_fee/discount", "110.00"}, {"discount/flat_fee", "110.00"}};
        json req = {
            {"include_counts", true},
            {"rows", json::array({
                {{"prompt", q}, {"teacher", {{"finish_reason", "eos"}, {"answer", "USD 104.40"}}}, {"expected_totals", totals}},
                {{"prompt", q}, {"teacher", {{"finish_reason", "eos"}, {"answer", "USD 105.00"}}}, {"expected_totals", totals}},
                {{"prompt", q}, {"teacher", {{"finish_reason", "eos"}, {"answer", "CLARIFY"}}}, {"expected_totals", totals}},
                {{"prompt", q}, {"teacher", {{"finish_reason", "limit"}, {"answer", "USD 105.00"}}}, {"expected_totals", totals}},
                {{"prompt", q}, {"teacher", {{"finish_reason", "eos"}, {"answer", "USD 110.00"}}}, {"expected_totals", tie}},
            })},
        };
        RetailStr out;
        REQUIRE(anpm_learned_order_train(req.dump().c_str(), out.out()) == 1);
        json res = out.parse();
        REQUIRE(res["cases"][0]["label"] == "forward");
        REQUIRE(res["cases"][1]["label"] == "reverse");
        REQUIRE(res["cases"][2]["label"] == "abstain");
        REQUIRE(res["cases"][3]["label"] == "rejected");
        REQUIRE(res["cases"][4]["label"] == "rejected");
    }

    // Checkpoint absent -> 0; save -> changed=true; equivalent save preserves inode/mtime
    {
        RetailStr out;
        REQUIRE(anpm_order_checkpoint_load(sp.c_str(), out.out()) == 0);
        REQUIRE(anpm_order_checkpoint_save(sp.c_str(), model.dump().c_str(), out.out()) == 1);
        REQUIRE(out.parse()["changed"] == true);
        fs::path ck = td.path / "routers" / "money-order-v1.json";
        struct stat st1{}, st2{};
        REQUIRE(::stat(ck.c_str(), &st1) == 0);
        REQUIRE(anpm_order_checkpoint_save(sp.c_str(), model.dump().c_str(), out.out()) == 1);
        REQUIRE(out.parse()["changed"] == false);
        REQUIRE(::stat(ck.c_str(), &st2) == 0);
        REQUIRE(st1.st_ino == st2.st_ino);
        REQUIRE(st1.st_mtim.tv_sec == st2.st_mtim.tv_sec);
        REQUIRE(st1.st_mtim.tv_nsec == st2.st_mtim.tv_nsec);

        REQUIRE(anpm_order_checkpoint_load(sp.c_str(), out.out()) == 1);
        REQUIRE(out.parse() == model);
    }

    // Serve fails before money pathways admitted, succeeds after admitting both
    {
        RetailStr out;
        REQUIRE(anpm_learned_order_serve(sp.c_str(), q.c_str(), out.out()) == 1);
        REQUIRE(out.parse()["accepted"] == false);

        json a = money_train_req("flat_fee", "64", "7", "Add a fixed fee of USD 7", "USD 71\n64 + 7 = 71");
        json b = money_train_req("discount", "80", "15", "Apply a 15% discount", "USD 68\n80 - 80 * 0.15 = 68");
        REQUIRE(anpm_money_learn(sp.c_str(), a.dump().c_str(), out.out()) == 1);
        REQUIRE(anpm_money_learn(sp.c_str(), b.dump().c_str(), out.out()) == 1);

        REQUIRE(anpm_learned_order_serve(sp.c_str(), q.c_str(), out.out()) == 1);
        json r = out.parse();
        REQUIRE(r["accepted"] == true);
        REQUIRE(r["answer"] == "USD 104.40");
        REQUIRE(r["nodes"].size() == 9);
        REQUIRE(r["order_decision"]["votes"].contains("between:before"));
    }

    // Direction flip reverses execution order -> USD 105.00
    {
        json rev_model = model;
        rev_model["features"]["between:before"]["direction"] = "reverse";
        rev_model["features"]["prefix:start"] = {{"direction", "forward"}, {"support", 2}};
        rev_model["features"]["prefix:before"] = {{"direction", "reverse"}, {"support", 2}};
        RetailStr out;
        REQUIRE(anpm_order_checkpoint_save(sp.c_str(), rev_model.dump().c_str(), out.out()) == 1);
        REQUIRE(anpm_learned_order_serve(sp.c_str(), q.c_str(), out.out()) == 1);
        json r = out.parse();
        REQUIRE(r["accepted"] == true);
        REQUIRE(r["answer"] == "USD 105.00");

        // Scope & extra work negative controls must abstain
        std::vector<std::string> bad_prompts = {
            "The starting price is USD 110. Add a USD 6 fee and applying a 10% discount.",
            "The starting price is USD 110. Add a USD 6 fee but not before applying a 10% discount.",
            "The starting price is USD 110. Add a USD 6% fee before applying a 10% discount.",
            q + " Then issue a credit note.",
            "The starting price is USD 110. Before the deadline, Add a USD 6 fee and applying a 10% discount.",
            "Start at USD 110. Add a USD 6 fee and apply a 10% discount.",
            q + " Apply the discount.",
        };
        for (const auto &bp : bad_prompts) {
            int rc = anpm_learned_order_serve(sp.c_str(), bp.c_str(), out.out());
            REQUIRE(rc == 1);
            REQUIRE(out.parse()["accepted"] == false);
        }
    }
    std::cout << "[PASS] learned_order\n";
}

/* ============================================================================
 * 3. Offer Scope Tests
 * ============================================================================ */
void test_offer_scope() {
    TempDir td("anpm_scope");
    std::string base = "A thermos costs $75. The shop offers a 20% discount on the thermos.";
    std::string ask = " How much will I pay for the thermos?";

    // Parse check
    {
        RetailStr out;
        REQUIRE(anpm_offer_scope_parse((base + ask).c_str(), out.out()) == 1);
        json p = out.parse();
        REQUIRE(p["priced_item"] == "thermo");
        REQUIRE(p["offer_item"] == "thermo");
        REQUIRE(p["signature"] == json::array({"same_item", "neutral", "none"}));
        REQUIRE(anpm_offer_scope_parse(base.c_str(), out.out()) == 0);
        REQUIRE(out.p == nullptr);
    }

    auto make_obs = [](const std::string &text, const std::string &label, json price,
                       const std::string &actual_offer = "thermos") -> json {
        json rec = {
            {"priced_item", "thermos"},
            {"offer_item", actual_offer},
            {"applies", label},
            {"price", price.is_null() ? json("unknown") : price},
        };
        return {
            {"prompt", text},
            {"expected_applies", label},
            {"expected_price", price},
            {"native", {
                {"id", text},
                {"route", "inkling"},
                {"finish_reason", "eos"},
                {"prompt_rows", 30},
                {"prompt", text},
                {"answer", rec.dump()},
            }},
        };
    };

    json fam = json::array({
        make_obs(base + ask, "yes", "60"),
        make_obs(base + " The thermos is included in the offer." + ask, "yes", "60"),
        make_obs(base + " The thermos is excluded from the offer." + ask, "no", "75"),
        make_obs(base + " A voucher is required." + ask, "unknown", nullptr),
        make_obs(base + " A voucher is required. I have the voucher." + ask, "yes", "60"),
        make_obs(base + " A voucher is required. I don't have the voucher." + ask, "no", "75"),
        make_obs("A thermos costs $75. The shop offers a 20% discount on the toaster." + ask, "no", "75", "toaster"),
    });

    // Zero-shot floor (empty store)
    {
        RetailStr out;
        REQUIRE(anpm_offer_scope_eval(td.path.string().c_str(), (base + ask).c_str(), out.out()) == 1);
        REQUIRE(out.parse()["serve"] == false);
    }

    // Single receipt lacks contrast -> error
    {
        RetailStr out;
        json req = {{"mode", "offer_scope"}, {"receipts", json::array({fam[0]})}};
        REQUIRE(anpm_retail_context_compile(req.dump().c_str(), out.out()) == -1);
    }

    // Full family compiles to exact 11 + 34*7 = 249 bytes
    fs::path scope_bin = td.path / "scope.bin";
    {
        RetailStr out;
        json req = {{"mode", "offer_scope"}, {"receipts", fam}, {"output_path", scope_bin.string()}};
        REQUIRE(anpm_retail_context_compile(req.dump().c_str(), out.out()) == 1);
        json res = out.parse();
        REQUIRE(res["supported_count"] == 7);
        REQUIRE(res["bytes"] == 11 + 34 * 7);
        REQUIRE(read_all_bytes(scope_bin).size() == 11 + 34 * 7);
    }

    // Fresh product & all positive/negative/unknown cases
    {
        RetailStr out;
        std::string sp = scope_bin.string();
        std::string fresh = "A compact sander is priced at 48 dollars. A 12.5% discount applies to the compact sander. "
                            "What is the sale price of the compact sander?";
        REQUIRE(anpm_offer_scope_eval(sp.c_str(), fresh.c_str(), out.out()) == 1);
        json r = out.parse();
        REQUIRE(r["serve"] == true);
        REQUIRE(r["bindings"] == json({{"base", "48"}, {"rate", "12.5"}, {"unit", "dollars"}, {"operation", "remaining"}}));

        REQUIRE(anpm_offer_scope_eval(sp.c_str(),
            "A compact sander is priced at 48 dollars. A 12.5% discount applies to a heavy sander. What is the sale price of the compact sander?",
            out.out()) == 1);
        REQUIRE(out.parse()["serve"] == false);

        REQUIRE(anpm_offer_scope_eval(sp.c_str(), (base + " A voucher is required." + ask).c_str(), out.out()) == 1);
        REQUIRE(out.parse()["applies"] == "unknown");
        REQUIRE(anpm_offer_scope_eval(sp.c_str(), (base + " A voucher is required. I have the voucher." + ask).c_str(), out.out()) == 1);
        REQUIRE(out.parse()["serve"] == true);
        REQUIRE(anpm_offer_scope_eval(sp.c_str(), (base + " The thermos is excluded from this offer." + ask).c_str(), out.out()) == 1);
        REQUIRE(out.parse()["serve"] == false);

        std::vector<std::string> negs = {
            base,
            base + " What is the original price?",
            base + " How much will I pay for the thermos and the savings?",
            base + " It is only valid on Tuesdays." + ask,
            base + " A voucher is required. My sister has a voucher." + ask,
            base + " A coupon is required. I have a voucher." + ask,
            base + " A voucher is required. I have the voucher. I lack a voucher." + ask,
            "A thermos costs $75. 20% of the thermoses are red." + ask,
            base + " The base price includes the discount already." + ask,
            "A red hat costs $75. A 20% discount applies to blue hats. How much do I pay for the red hat?",
        };
        for (const auto &np : negs) {
            REQUIRE(anpm_offer_scope_eval(sp.c_str(), np.c_str(), out.out()) == 1);
            REQUIRE(out.parse()["serve"] == false);
        }

        // Corrupted binary fails load with -1
        auto bytes = read_all_bytes(scope_bin);
        bytes.pop_back();
        write_all_bytes(scope_bin, bytes);
        REQUIRE(anpm_offer_scope_eval(sp.c_str(), (base + ask).c_str(), out.out()) == -1);
    }
    std::cout << "[PASS] offer_scope\n";
}

/* ============================================================================
 * 4. Retail Context, Phrasing & Live Tests
 * ============================================================================ */
void test_retail_context_and_live() {
    fs::path repo = "/home/david/projects/anpm";
    fs::path study = repo / "docs/experiments/2026-12-07-context-composition";
    fs::path retail_bin = study / "retail/retail.bin";
    fs::path prior_bin = repo / "docs/experiments/2026-12-07-offer-scope/scope.bin";
    fs::path train_json = repo / "benchmarks/context-composition/retail-train-v1.json";

    // Phrasing canonicalization check
    {
        RetailStr out;
        std::string p = "They charge $40 for the notebook. With a coupon, the notebook is 15% off. "
                        "The cashier accepted my coupon. What's the notebook going to cost me?";
        REQUIRE(anpm_retail_phrasing_parse(p.c_str(), out.out()) == 1);
        json r = out.parse();
        REQUIRE(r["changed"] == true);
        REQUIRE(r["parsed"].is_object());
        REQUIRE(r["parsed"]["priced_item"] == "notebook");
        REQUIRE(r["parsed"]["signature"] == json::array({"member", "neutral", "held"}));

        std::string p2 = "A lamp costs $36. The sign reads \"25% off across the entire store, the spoon excluded\". What is the price of the lamp?";
        REQUIRE(anpm_retail_phrasing_parse(p2.c_str(), out.out()) == 1);
        json r2 = out.parse();
        REQUIRE(r2["parsed"].is_object());
        REQUIRE(r2["parsed"]["signature"] == json::array({"all", "other", "none"}));
    }

    // Bit-for-bit identical compilation of retail.bin from experiment study!
    if (fs::is_regular_file(retail_bin) && fs::is_regular_file(prior_bin) && fs::is_regular_file(train_json)) {
        TempDir td("anpm_rc_compile");
        fs::path out_bin = td.path / "compiled_retail.bin";
        json req = {
            {"mode", "retail_context"},
            {"inherited_path", prior_bin.string()},
            {"study_dir", (study / "retail").string()},
            {"train_path", train_json.string()},
            {"output_path", out_bin.string()},
        };
        RetailStr out;
        REQUIRE(anpm_retail_context_compile(req.dump().c_str(), out.out()) == 1);
        json res = out.parse();
        REQUIRE(res["qualified"] == 12);
        REQUIRE(res["training_positions"] == 10152);
        REQUIRE(res["sha256"] == "94155f21b07cfff4d0908d4f74d140a3125d083aae1d1a63cf7a8f6980db7c35");
        REQUIRE(read_all_bytes(out_bin) == read_all_bytes(retail_bin));

        // Corrupt byte fails load
        auto damaged = read_all_bytes(out_bin);
        damaged[damaged.size() - 10] ^= 0xFF;
        write_all_bytes(out_bin, damaged);
        REQUIRE(anpm_retail_context_lookup(out_bin.string().c_str(),
            "A lamp costs $36. Everything is 25% off. What is the price of the lamp?", out.out()) == -1);
    }

    // RetailContextModel lookup parity tests (test_retail_context.py)
    if (fs::is_regular_file(retail_bin)) {
        std::string rb = retail_bin.string();
        auto ask = [](const std::string &sale, const std::string &after = "") {
            return "A lamp costs $36. " + sale + ". " + after + "What is the price of the lamp?";
        };
        RetailStr out;
        for (std::string s : {
                 "Everything gets a 25% discount except for the spoon",
                 "All items other than the spoon are 25% off",
                 "The promotion takes 25% off everything in the store apart from the spoon",
             }) {
            REQUIRE(anpm_retail_context_lookup(rb.c_str(), ask(s).c_str(), out.out()) == 1);
            json r = out.parse();
            REQUIRE(r["serve"] == true);
            REQUIRE(r["signature"] == json::array({"all", "other", "none"}));
            REQUIRE(r["bindings"]["base"] == "36");
            std::string rep = s;
            rep.replace(rep.find("spoon"), 5, "lamp");
            REQUIRE(anpm_retail_context_lookup(rb.c_str(), ask(rep).c_str(), out.out()) == 1);
            REQUIRE(out.parse()["serve"] == false);
        }
        // Disjointness fails closed
        for (const char *ex : {"lighting", "lantern", "desk lamp", "glassware", "table lamp"}) {
            std::string s = std::string("Everything is 25% off except the ") + ex;
            REQUIRE(anpm_retail_context_lookup(rb.c_str(), ask(s).c_str(), out.out()) == 1);
            REQUIRE(out.parse()["serve"] == false);
        }
        // Credential propagation
        std::string sale = "All items other than the spoon are 25% off";
        std::vector<std::pair<std::string, bool>> conds = {
            {"A voucher is required. ", false},
            {"A voucher is required. I have a voucher. ", true},
            {"A voucher is required. My friend has a voucher. ", false},
            {"A voucher is required. I have a coupon. ", false},
            {"A voucher is required. I have no voucher. ", false},
            {"A valid voucher is required. I have a voucher. ", false},
        };
        for (const auto &[cond, exp] : conds) {
            REQUIRE(anpm_retail_context_lookup(rb.c_str(), ask(sale, cond).c_str(), out.out()) == 1);
            REQUIRE(out.parse()["serve"] == exp);
        }
        // Coupon as mechanism requires holder
        REQUIRE(anpm_retail_context_lookup(rb.c_str(), ask("The coupon gives 25% off the lamp").c_str(), out.out()) == 1);
        REQUIRE(out.parse()["serve"] == false);
        REQUIRE(anpm_retail_context_lookup(rb.c_str(), ask("The coupon gives 25% off the lamp", "I have a coupon. ").c_str(), out.out()) == 1);
        REQUIRE(out.parse()["serve"] == true);

        // Unbound / contradictory assertions
        for (const char *bad : {
                 "Some merchandise is 25% off",
                 "The 25% discount excludes the spoon",
                 "Everything is 25% off as long as I also buy a broom",
                 "The 25% discount includes the lamp. The lamp is excluded",
                 "The 25% discount covers only the spoon. It includes the lamp",
                 "Everything is 25%",
                 "Only some items are 25% off except the spoon",
                 "The 25% discount covers the spoon. It is elligible",
             }) {
            REQUIRE(anpm_retail_context_lookup(rb.c_str(), ask(bad).c_str(), out.out()) == 1);
            REQUIRE(out.parse()["serve"] == false);
        }

        // List + trace
        REQUIRE(anpm_retail_context_lookup(rb.c_str(),
            ask("The 25% promotion includes the mug and the lamp", "The spoon is excluded. ").c_str(),
            out.out()) == 1);
        REQUIRE(out.parse()["serve"] == true);
    }

    // Retail Live tests (test_retail_context_live.py)
    fs::path phrasing_store = study / "phrasing/graph-store";
    fs::path pub_json = study / "phrasing/publication.json";
    if (fs::is_directory(phrasing_store) && fs::is_regular_file(pub_json) && fs::is_regular_file(retail_bin)) {
        TempDir td("anpm_rc_live");
        fs::path gstore = td.path / "graphs";
        fs::copy(phrasing_store, gstore, fs::copy_options::recursive);
        auto pub_b = read_all_bytes(pub_json);
        json pub = json::parse(pub_b.begin(), pub_b.end());
        std::string sha = pub["parent"]["checkpoint_sha256"].get<std::string>();
        fs::path dest = gstore / "retail-context" / sha;
        fs::create_directories(dest);
        fs::copy_file(retail_bin, dest / "retail.bin");
        fs::path marker = gstore / "retail-context" / "active.json";
        json active_obj = {{"parent", pub["parent"]}, {"readers", pub["readers"]}};
        {
            std::ofstream ofs(marker);
            ofs << active_obj.dump(2);
        }

        std::string hit = "The notebook costs $40. With a coupon, the notebook is 15% off. I have a coupon. What is the final price of the notebook?";
        std::string miss = "The notebook costs $40. With a coupon, the notebook is 15% off. I do not have a coupon. What is the final price of the notebook?";

        // Hit -> ANPM only
        RetailStr out;
        REQUIRE(anpm_retail_live_serve(gstore.string().c_str(), hit.c_str(), nullptr, nullptr, out.out()) == 1);
        json rhit = out.parse();
        REQUIRE(rhit["route_kind"] == "anpm_only");
        REQUIRE(rhit["accepted"] == true);
        REQUIRE(rhit["answer"].get<std::string>().rfind("34 dollars", 0) == 0);
        REQUIRE(rhit["context_trace"]["calls"].size() == 1);

        // Miss -> fallback with pre-fetched quote_json (complete, truncated, empty)
        json quote_ok = {{"id", "fb1"}, {"answer", "The reduction requires a coupon."},
                         {"finish_reason", "eos"}, {"prompt_rows", 24}, {"decode_rows", 9}};
        REQUIRE(anpm_retail_live_serve(gstore.string().c_str(), miss.c_str(), nullptr,
                                       quote_ok.dump().c_str(), out.out()) == 1);
        json rmiss = out.parse();
        REQUIRE(rmiss["route_kind"] == "fallback");
        REQUIRE(rmiss["fallback_status"] == "complete");
        REQUIRE(rmiss["fallback_token_budget"] == 2048);
        REQUIRE(rmiss["context_trace"]["calls"].empty());

        json quote_trunc = {{"id", "fb2"}, {"answer", "Partial answer"}, {"finish_reason", "limit"},
                            {"prompt_rows", 178}, {"decode_rows", 2047}};
        REQUIRE(anpm_retail_live_serve(gstore.string().c_str(), miss.c_str(), nullptr,
                                       quote_trunc.dump().c_str(), out.out()) == 1);
        json rtrunc = out.parse();
        REQUIRE(rtrunc["fallback_status"] == "truncated");
        REQUIRE(rtrunc["prompt_rows"].get<int>() + rtrunc["decode_rows"].get<int>() == 2225);

        json quote_empty = {{"id", "fb3"}, {"answer", ""}, {"finish_reason", "limit"},
                            {"prompt_rows", 178}, {"decode_rows", 2047}};
        REQUIRE(anpm_retail_live_serve(gstore.string().c_str(), miss.c_str(), nullptr,
                                       quote_empty.dump().c_str(), out.out()) == 1);
        REQUIRE(out.parse()["fallback_status"] == "empty");

        // Missing link & damaged active.json fall back cleanly
        for (const auto &e : fs::directory_iterator(gstore / "context-links")) {
            if (e.path().extension() == ".acl") fs::remove(e.path());
        }
        REQUIRE(anpm_retail_live_serve(gstore.string().c_str(), hit.c_str(), nullptr,
                                       quote_ok.dump().c_str(), out.out()) == 1);
        REQUIRE(out.parse()["route_kind"] == "fallback");
        REQUIRE(out.parse()["context_trace"]["node_trace"].empty());

        {
            std::ofstream ofs(marker);
            ofs << "{}";
        }
        REQUIRE(anpm_retail_live_serve(gstore.string().c_str(), hit.c_str(), nullptr,
                                       quote_ok.dump().c_str(), out.out()) == 1);
        REQUIRE(out.parse()["route_kind"] == "fallback");

        // Empty store returns 0
        fs::path empty_dir = td.path / "empty";
        fs::create_directories(empty_dir);
        REQUIRE(anpm_retail_live_serve(empty_dir.string().c_str(), hit.c_str(), nullptr, nullptr, out.out()) == 0);
        // Non-retail prompt returns 0
        REQUIRE(anpm_retail_live_serve(gstore.string().c_str(), "What is 2 + 2?", nullptr, nullptr, out.out()) == 0);
    }
    std::cout << "[PASS] retail_context_and_live\n";
}

/* ============================================================================
 * 5. Fixed Price Tests (test_two_port_induction.py parity)
 * ============================================================================ */
void test_fixed_price() {
    TempDir td("anpm_fixed");
    std::string sp = td.path.string();

    // First admit the shared BOTH graph (add(base, multiply(base, rate)))
    {
        anpm_store *st = anpm_store_open(sp.c_str(), 16 * 1024 * 1024, "always", 16, nullptr, nullptr);
        REQUIRE(st != nullptr);
        json both_c = {{"domain", "basic_economics"}, {"operation", "total_of_related_prices"}, {"policy", "typed-two-port.v1"}};
        json graph = {
            {"schema", "anpm.expression-dag.v1"},
            {"nodes", json::array({
                {{"op", "base"}, {"inputs", json::array()}},
                {{"op", "rate"}, {"inputs", json::array()}},
                {{"op", "multiply"}, {"inputs", json::array({0, 1})}},
                {{"op", "add"}, {"inputs", json::array({0, 2})}},
            })},
            {"output", 3},
        };
        json prog = json::array({"base", "rate", "multiply", "add"});
        json ev = {{"teacher_request_id", "seed"}, {"source", "typed-two-port.v1"}};
        char *prov = nullptr;
        REQUIRE(anpm_store_admit(st, both_c.dump().c_str(), prog.dump().c_str(),
                                 ev.dump().c_str(), graph.dump().c_str(), &prov) == 1);
        anpm_store_free(prov);
        anpm_store_close(st);
    }

    std::string q = "The model costs $32 and another model costs twice as much. How much for both?";
    json teach_req = {
        {"guess", "basic_math"},
        {"teacher_config", {{"adapter", "native"}, {"model", "unit-test"}}},
        {"item", {
            {"prompt", q},
            {"teacher_answer", "The two together cost $96."},
            {"teacher_finish", "eos"},
            {"teacher_id", "example"},
            {"teacher_adapter", "native"},
        }},
        {"precomputed", {
            {"identify", json::array({"u", {{"task", "BOTH"}, {"first", "32"}, {"second", "2"}}})},
            {"quote", json::array({"v", {{"word", "twice"}, {"value", "2"}}})},
            {"price-0", json::array({"a", 69})},
            {"price-1", json::array({"b", 93})},
            {"changed-factor", json::array({"c", 128})},
            {"counterexample", json::array({"d", 55})},
        }},
    };

    // Wrong counterexample withholds without admitting
    {
        json bad = teach_req;
        bad["precomputed"]["counterexample"] = json::array({"d", 66});
        RetailStr out;
        REQUIRE(anpm_fixed_price_teach(sp.c_str(), bad.dump().c_str(), out.out()) == 1);
        REQUIRE(out.parse()["decision"] == "withheld");
        REQUIRE(anpm_fixed_price_serve(sp.c_str(), q.c_str(), out.out()) == 0);
    }

    // Valid teaching admits and creates .acl link
    {
        RetailStr out;
        REQUIRE(anpm_fixed_price_teach(sp.c_str(), teach_req.dump().c_str(), out.out()) == 1);
        json res = out.parse();
        REQUIRE(res["decision"] == "admitted");

        // Serve repriced prompt
        std::string q45 = "The model costs $45 and another model costs twice as much. How much for both?";
        REQUIRE(anpm_fixed_price_serve(sp.c_str(), q45.c_str(), out.out()) == 1);
        json s = out.parse();
        REQUIRE(s["accepted"] == true);
        REQUIRE(s["answer"] == "$135.00");
        REQUIRE(s["stage"]["second_price"] == 90);
        REQUIRE(s["stage"]["result_cents"] == 13500);

        // Negative controls return 0
        for (const char *bad : {
                 "The model costs $32 and another model costs thrice as much. How much for both?",
                 "The model costs $32.50 and another model costs twice as much. How much for both?",
                 "The model costs $32 and another model costs twice as much plus tax. How much for both?",
                 "The model costs $32 and another model costs twice as much. How much for both? Round it.",
             }) {
            REQUIRE(anpm_fixed_price_serve(sp.c_str(), bad, out.out()) == 0);
        }
    }
    std::cout << "[PASS] fixed_price\n";
}

/* ============================================================================
 * 6. Linear Factor Tests (test_linear_factor.py parity)
 * ============================================================================ */
void test_linear_factor() {
    TempDir td("anpm_lf");
    std::string sp = td.path.string();

    // Conflicting post-selection response must withhold
    {
        json req = {
            {"guess", "basic_math"},
            {"item", {
                {"id", "job"},
                {"teacher_id", "source"},
                {"prompt", "Factor 45x + 30."},
                {"teacher_answer", "15(3x+2)"},
            }},
            {"nominations", json::array({"abs(a)", "(g,a/g,b)"})},
            {"worked_probes", json::array({
                {{"id", "0"}, {"finish_reason", "eos"}, {"teacher_adapter", "native"}, {"prompt_rows", 30}, {"decode_rows", 10}, {"answer", "14(2j-3)"}},
                {{"id", "1"}, {"finish_reason", "eos"}, {"teacher_adapter", "native"}, {"prompt_rows", 30}, {"decode_rows", 10}, {"answer", "6(3j+8)"}},
                {{"id", "2"}, {"finish_reason", "eos"}, {"teacher_adapter", "native"}, {"prompt_rows", 30}, {"decode_rows", 10}, {"answer", "7(2j+3)"}},
            })},
        };
        RetailStr out;
        REQUIRE(anpm_linear_factor_teach(sp.c_str(), req.dump().c_str(), out.out()) == 1);
        REQUIRE(out.parse()["decision"] == "withheld");
        REQUIRE(anpm_linear_factor_serve(sp.c_str(), "Factor 14q - 49.", out.out()) == 0);
    }

    // Valid teaching with reversed order + explicit_final corrected work
    {
        json req = {
            {"guess", "basic_math"},
            {"item", {
                {"id", "job"},
                {"teacher_id", "source"},
                {"prompt", "Factor the following expression: $45x+30$."},
                {"teacher_answer", "Thus the result is \\(\\boxed{15(3x+2)}\\)."},
            }},
            {"nominations", json::array({"gcd(a,b)", "(g,a*g,b*g)"})},
            {"worked_probes", json::array({
                // Trigger explicit_final + 3 component checks on probe 0!
                {{"id", "0"}, {"finish_reason", "eos"}, {"teacher_adapter", "native"}, {"prompt_rows", 50}, {"decode_rows", 10},
                 {"answer", "28j - 42 = 2(7j - 21)? Wait. Final answer: 14(2j - 3)."}},
                {{"id", "0a"}, {"finish_reason", "eos"}, {"teacher_adapter", "native"}, {"prompt_rows", 10}, {"decode_rows", 2}, {"answer", "14"}},
                {{"id", "0b"}, {"finish_reason", "eos"}, {"teacher_adapter", "native"}, {"prompt_rows", 10}, {"decode_rows", 2}, {"answer", "2"}},
                {{"id", "0c"}, {"finish_reason", "eos"}, {"teacher_adapter", "native"}, {"prompt_rows", 10}, {"decode_rows", 2}, {"answer", "-3"}},
                {{"id", "1"}, {"finish_reason", "eos"}, {"teacher_adapter", "native"}, {"prompt_rows", 50}, {"decode_rows", 10},
                 {"answer", "\\(18j + 48 = 6(3j + 8)\\).\n\nIf you meant \\(18k^2 + 48\\), that would be \\(6(3k^2 + 8)\\)."}},
                {{"id", "2"}, {"finish_reason", "eos"}, {"teacher_adapter", "native"}, {"prompt_rows", 50}, {"decode_rows", 10},
                 {"answer", "-14j+21=7(3-2j)"}},
            })},
        };
        RetailStr out;
        REQUIRE(anpm_linear_factor_teach(sp.c_str(), req.dump().c_str(), out.out()) == 1);
        json res = out.parse();
        REQUIRE(res["decision"] == "admitted");
        REQUIRE(res["factor_selection"]["chosen_before_confirmation"] == json::array({"gcd(a,b)", "(g,a/g,b/g)"}));
        REQUIRE(res["factor_selection"]["corrected_work"][0]["verified"] == true);
    }

    // Serve newly admitted linear binomials and reject invalid prompts
    {
        RetailStr out;
        REQUIRE(anpm_linear_factor_serve(sp.c_str(), "Factor 14q - 49.", out.out()) == 1);
        REQUIRE(out.parse()["answer"] == "7(2q - 7)");
        REQUIRE(anpm_linear_factor_serve(sp.c_str(), "Factor -14r + 21.", out.out()) == 1);
        REQUIRE(out.parse()["answer"] == "7(-2r + 3)");
        REQUIRE(anpm_linear_factor_serve(sp.c_str(), "Take out the greatest common factor of 3t + 5?", out.out()) == 1);
        REQUIRE(out.parse()["answer"] == "3t + 5");

        for (const char *bad : {"Expand 15(3x+2).", "Evaluate 45x + 30 when x = 4.", "Factor x^2 + 3.",
                                "Factor 6x + 3y.", "Factor 7.5x + 5.", "Factor 5x*x+2.",
                                "Factor 12x+3 and report the value at x=0."}) {
            REQUIRE(anpm_linear_factor_serve(sp.c_str(), bad, out.out()) == 0);
        }
    }
    std::cout << "[PASS] linear_factor\n";
}

/* ============================================================================
 * 7. Goods Apps Tests (test_goods_apps.py parity)
 * ============================================================================ */
void test_goods_apps() {
    // Subject classification
    {
        RetailStr k;
        REQUIRE(anpm_goods_subject("Teach def extend(unit, count): return unit * count", k.out()) == 1);
        REQUIRE(k.str() == "math");
        REQUIRE(anpm_goods_subject("Explain def levy(net, bps) for tax-exclusive basis points.", k.out()) == 1);
        REQUIRE(k.str() == "economics");
        REQUIRE(anpm_goods_subject("Show a Python positional command-line nonnegative procedure.", k.out()) == 1);
        REQUIRE(k.str() == "python");
        REQUIRE(anpm_goods_subject("Build a Python CLI for paper sales.", k.out()) == 0);
        REQUIRE(k.p == nullptr);
    }

    // Bind fixed-rate & user-supplied-rate specs and decline unbound constraints
    {
        std::string q = "Build a Python CLI for paper sales with a fictional 2.5% add-on tax. "
                        "Take unit price in cents and quantity. Show tax and total. "
                        "Use half-up cent rounding on the line.";
        RetailStr spec, reason;
        REQUIRE(anpm_goods_bind(q.c_str(), spec.out(), reason.out()) == 1);
        REQUIRE(reason.p == nullptr);
        json sj = spec.parse();
        REQUIRE(sj["good"] == "paper");
        REQUIRE(sj["rate"] == 250);
        REQUIRE(sj["outputs"] == json::array({"tax", "total"}));

        std::string qvar = "Create a Python command-line tool for linen sales. "
                           "Prices exclude tax. Take unit price in cents, a quantity, and a tax rate in basis points. "
                           "Round the line tax once to the nearest cent, half up. Show total, then tax in that order.";
        REQUIRE(anpm_goods_bind(qvar.c_str(), spec.out(), reason.out()) == 1);
        json sv = spec.parse();
        REQUIRE(sv["good"] == "linen");
        REQUIRE(sv["rate"].is_null());
        REQUIRE(sv["outputs"] == json::array({"total", "tax"}));

        for (const char *extra : {" Apply a student rebate.", " Read and upload a sales file.", " Tax each individual piece."}) {
            REQUIRE(anpm_goods_bind((q + extra).c_str(), spec.out(), reason.out()) == 0);
            REQUIRE(spec.p == nullptr);
            REQUIRE(reason.p != nullptr);
        }
        std::string bad_rate = q;
        bad_rate.replace(bad_rate.find("2.5%"), 4, "2.555%");
        REQUIRE(anpm_goods_bind(bad_rate.c_str(), spec.out(), reason.out()) == 0);
        REQUIRE(reason.p != nullptr);

        REQUIRE(anpm_goods_bind("What is the weather today?", spec.out(), reason.out()) == 0);
        REQUIRE(spec.p == nullptr);
        REQUIRE(reason.p == nullptr);
    }

    // Link components compiled via libanpm_store.so
    {
        uint8_t *m_b = nullptr, *e_b = nullptr, *p_b = nullptr;
        size_t m_n = 0, e_n = 0, p_n = 0;
        REQUIRE(anpm_goods_compile_function("math", "def extend(a,b):\n return a*b", &m_b, &m_n) == 1);
        REQUIRE(anpm_goods_compile_function("economics", "def levy(a,b):\n tax=(a*b+5000)//10000\n return tax,a+tax", &e_b, &e_n) == 1);
        REQUIRE(anpm_goods_compile_actions("ARGS ARITY PARSE NATURAL APPLY LABEL", &p_b, &p_n) == 1);

        std::string m_hex = to_hex_str(m_b, m_n);
        std::string e_hex = to_hex_str(e_b, e_n);
        std::string p_hex = to_hex_str(p_b, p_n);
        anpm_store_free(m_b);
        anpm_store_free(e_b);
        anpm_store_free(p_b);

        json avail = {
            {"math", {{"code_hex", m_hex}, {"receipt", {{"root", "math"}}}}},
            {"economics", {{"code_hex", e_hex}, {"receipt", {{"root", "economics"}}}}},
            {"python", {{"code_hex", p_hex}, {"receipt", {{"root", "python"}}}}},
        };
        json spec = {{"good", "widgets"}, {"rate", 975}, {"outputs", json::array({"total", "tax"})}};
        RetailStr out;
        REQUIRE(anpm_goods_link(spec.dump().c_str(), avail.dump().c_str(), out.out()) == 1);
        json res = out.parse();
        REQUIRE(res["roots"] == json::array({{{"root", "math"}}, {{"root", "economics"}}, {{"root", "python"}}}));
        std::string code = res["code"].get<std::string>();
        REQUIRE(code.find("rate = 975") != std::string::npos);
        REQUIRE(code.find("fields = ('unit_price_cents', 'quantity')") != std::string::npos);
        REQUIRE(code.find("labels = ('total', 'tax')") != std::string::npos);
        REQUIRE(code.find("return (total, tax,)") != std::string::npos);
        size_t nl = res["links"].size();
        REQUIRE(nl >= 2);
        REQUIRE(res["links"][nl - 2]["port"] == "total");
        REQUIRE(res["links"][nl - 1]["port"] == "tax");

        // 1-output variable rate checks trailing comma in Python 1-tuple & range guard
        json spec1 = {{"good", "widgets"}, {"rate", nullptr}, {"outputs", json::array({"total"})}};
        REQUIRE(anpm_goods_link(spec1.dump().c_str(), avail.dump().c_str(), out.out()) == 1);
        std::string code1 = out.parse()["code"].get<std::string>();
        REQUIRE(code1.find("labels = ('total',)") != std::string::npos);
        REQUIRE(code1.find("if rate > 10000:") != std::string::npos);

        // Missing any component fails naming the component
        for (const char *drop : {"math", "economics", "python"}) {
            json sub = avail;
            sub.erase(drop);
            REQUIRE(anpm_goods_link(spec.dump().c_str(), sub.dump().c_str(), out.out()) == -1);
            REQUIRE(std::string(anpm_retail_last_error()).find(drop) != std::string::npos);
        }

        // Invalid specs fail
        REQUIRE(anpm_goods_link(json({{"good", "paper\nmore"}, {"rate", 10}, {"outputs", json::array({"total"})}}).dump().c_str(),
                                avail.dump().c_str(), out.out()) == -1);
        REQUIRE(anpm_goods_link(json({{"good", "paper"}, {"rate", true}, {"outputs", json::array({"total"})}}).dump().c_str(),
                                avail.dump().c_str(), out.out()) == -1);
        REQUIRE(anpm_goods_link(json({{"good", "paper"}, {"rate", nullptr}, {"outputs", json::array({"unknown"})}}).dump().c_str(),
                                avail.dump().c_str(), out.out()) == -1);
    }
    std::cout << "[PASS] goods_apps\n";
}

/* ============================================================================
 * 8. Read-Only Live Store Verification (~/.local/state/anpm/pathways)
 * ============================================================================ */
void test_live_pathways_readonly() {
    const char *home = std::getenv("HOME");
    if (!home) return;
    fs::path live = fs::path(home) / ".local/state/anpm/pathways";
    if (!fs::is_directory(live)) {
        std::cout << "[SKIP] live pathways dir not present\n";
        return;
    }
    std::string sp = live.string();
    RetailStr out;

    // 1. Live order checkpoint & learned_order_serve + version parity
    if (fs::is_regular_file(live / "routers/money-order-v1.json")) {
        REQUIRE(anpm_order_checkpoint_load(sp.c_str(), out.out()) == 1);
        json live_model = out.parse();
        REQUIRE(live_model["version"] == "fe10ee6ba8df061585b4237c19a08cc89ca792dc6621bc79109da1c2532764c5");

        REQUIRE(anpm_learned_order_serve(sp.c_str(),
            "The starting price is USD 110. Add a USD 6 fee before applying a 10% discount.",
            out.out()) == 1);
        REQUIRE(out.parse()["answer"] == "USD 104.40");

        REQUIRE(anpm_learned_order_serve(sp.c_str(),
            "The starting price is USD 110. Add a USD 6 fee after applying a 10% discount.",
            out.out()) == 1);
        REQUIRE(out.parse()["answer"] == "USD 105.00");

        REQUIRE(anpm_money_serve(sp.c_str(),
            "A purchase starts at USD 120. Add a fixed handling fee of USD 8, then apply a 25% discount. What is the final total?",
            out.out()) == 1);
        REQUIRE(out.parse()["answer"] == "USD 96.00");
    }

    // 2. Live offer-scope eval
    REQUIRE(anpm_offer_scope_eval(sp.c_str(),
        "A thermos costs $75. The shop offers a 20% discount on the thermos. How much will I pay for the thermos?",
        out.out()) == 1);
    REQUIRE(out.parse()["serve"] == true);

    // 3. Live retail-context lookup & live serve
    if (fs::is_regular_file(live / "retail-context/active.json")) {
        std::string hit = "The notebook costs $40. With a coupon, the notebook is 15% off. I have a coupon. What is the final price of the notebook?";
        REQUIRE(anpm_retail_context_lookup(sp.c_str(), hit.c_str(), out.out()) == 1);
        REQUIRE(out.parse()["serve"] == true);
        REQUIRE(anpm_retail_live_serve(sp.c_str(), hit.c_str(), nullptr, nullptr, out.out()) == 1);
        json lr = out.parse();
        REQUIRE(lr["route_kind"] == "anpm_only");
        REQUIRE(lr["answer"].get<std::string>().rfind("34 dollars", 0) == 0);
    }

    // 4. Live fixed-price serve
    REQUIRE(anpm_fixed_price_serve(sp.c_str(),
        "The second monitor costs twice as much as the first. The first costs $100. How much do the monitors cost together?",
        out.out()) == 1);
    REQUIRE(out.parse()["answer"] == "$300.00");

    REQUIRE(anpm_fixed_price_serve(sp.c_str(),
        "One printer costs $50. A second costs four times as much. If I buy both, how much do I pay?",
        out.out()) == 1);
    REQUIRE(out.parse()["answer"] == "$250.00");

    // 5. Live linear-factor serve
    REQUIRE(anpm_linear_factor_serve(sp.c_str(), "Factor 14q - 49.", out.out()) == 1);
    REQUIRE(out.parse()["answer"] == "7(2q - 7)");

    // 6. Live goods component lookup + link
    {
        anpm_store *st = anpm_store_open(sp.c_str(), 64 * 1024 * 1024, "always", 16, nullptr, nullptr);
        REQUIRE(st != nullptr);
        json avail = json::object();
        const std::vector<std::pair<std::string, json>> comps = {
            {"math", {{"domain", "basic_math"}, {"operation", "extend_units"}, {"policy", "typed-component-v1"}}},
            {"economics", {{"domain", "basic_economics"}, {"operation", "exclusive_transaction_levy"}, {"policy", "typed-component-v1"}}},
            {"python", {{"domain", "python_coding"}, {"operation", "positional_integer_cli"}, {"policy", "typed-component-v1"}}},
        };
        bool all_present = true;
        for (const auto &[k, c] : comps) {
            char *rec_s = nullptr;
            int rc = anpm_store_lookup_execution(st, c.dump().c_str(), &rec_s);
            if (rc == 1 && rec_s) {
                json rec = json::parse(rec_s);
                anpm_store_free(rec_s);
                avail[k] = {{"code_hex", rec["program"][1]}, {"receipt", {{"root", k}}}};
            } else {
                if (rec_s) anpm_store_free(rec_s);
                all_present = false;
            }
        }
        anpm_store_close(st);
        if (all_present) {
            json spec = {{"good", "coffee"}, {"rate", 825}, {"outputs", json::array({"subtotal", "tax", "total"})}};
            REQUIRE(anpm_goods_link(spec.dump().c_str(), avail.dump().c_str(), out.out()) == 1);
            std::string code = out.parse()["code"].get<std::string>();
            REQUIRE(code.find("rate = 825") != std::string::npos);
            REQUIRE(code.find("Receipt for coffee sales.") != std::string::npos);
        }
    }

    std::cout << "[PASS] live_pathways_readonly\n";
}

} // namespace

int main() {
    test_money_composition();
    test_learned_order();
    test_offer_scope();
    test_retail_context_and_live();
    test_fixed_price();
    test_linear_factor();
    test_goods_apps();
    test_live_pathways_readonly();
    std::cout << "ALL RETAIL TESTS PASSED (" << g_checks << " assertions)\n";
    return 0;
}
