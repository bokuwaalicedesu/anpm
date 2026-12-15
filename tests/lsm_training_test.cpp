#include "anpm/lsm_training.hpp"
#include "lsm_internal.hpp"
#include <filesystem>
#include <fstream>
#include <iostream>
#include <map>
#include <numeric>
#include <thread>
#include <unistd.h>
namespace fs = std::filesystem;
using namespace anpm::lsm;
namespace {
void check(bool ok, const char *what) {
    if (!ok) throw std::runtime_error(what);
}
struct Scratch {
    fs::path path;
    Scratch() {
        auto dir = (fs::temp_directory_path() / "anpm-learn-XXXXXX").string();
        if (!mkdtemp(dir.data())) throw std::runtime_error("mkdtemp");
        path = dir;
    }
    ~Scratch() { std::error_code error; fs::remove_all(path, error); }
};
// Synthetic verifier boundary, with proof digests valid only for this unit test.
json row(std::string p, std::map<std::string,std::string> roles, std::string split="train") {
    json spans=json::array();
    for (auto &word : tokens(p)) {
        auto raw=word.at("text").get<std::string>();
        if (roles.contains(raw)) {
            word["label"]=roles.at(raw);
            spans.push_back(word);
        }
    }
    return {{"prompt",p},{"proof",digest("fixture:"+p)},{"split",split},{"spans",spans}};
}
json example(int a, int b, std::string split="train") {
    auto x=std::to_string(a), y=std::to_string(b);
    return row("The machine tessellates "+x+" panels over "+y+" cycles.",
               {{"tessellates","FN_FAB007"},{x,"ARG0"},{y,"ARG1"}}, split);
}
void reject(auto action, const char *where) {
    bool invalid=false;
    try {action();} catch(const std::exception &) {invalid=true;}
    check(invalid,where);
}
}
int main(int argc,char **argv) {
    if (argc!=2) return 2;
    Scratch store, other;
    auto work=[&](const json &batch) {return learn(store.path,argv[1],batch);};
    check(work(json::array())["decision"]=="no_verified_examples","empty");
    check(!fs::exists(store.path/"semantic-model.v2"),"empty created work");
    auto lesson=example(9,3), hold=example(7,12,"retention");
    auto malformed=lesson;
    malformed["spans"][0]["begin"]=2;
    reject([&]{work(json::array({malformed}));},"span inside token");
    malformed=lesson;
    malformed["relations"]={{{"from",0},{"to",7},{"label","assigned"}}};
    reject([&]{work(json::array({malformed}));},"broken relation");
    malformed=lesson;
    malformed["proof"]="claimed";
    reject([&]{work(json::array({malformed}));},"invalid proof");
    reject([&]{work(json::array({lesson,example(9,3,"retention")}));},"leaked example");
    auto gate=row("The sky is blue today.",{}); 
    reject([&]{work(json::array({gate}));},"development leakage");
    check(active_path(store.path).empty(),"unverified promotion");
    auto negative=row("The machine is idle.",{},"retention");
    json result=work(json::array({lesson,lesson,hold,negative}));
    std::cout<<result.dump()<<std::endl;
    check(result.at("decision")=="published","new role not fitted");
    auto file=active_path(store.path);
    check(!file.empty() && active_path(other.path).empty(),"crossed store");
    check(result["training_rows"]==1 && result["control_rows"]==2,"proof accounting");
    auto id=model_id(file);
    auto local=predict(file,example(18,6)["prompt"]);
    check(local["spans"].size()==3 && local["spans"][0]["label"]=="FN_FAB007" &&
          local["spans"][2]["text"]=="6","new number transfer");
    auto repeat=work(json::array({lesson,lesson}));
    check(repeat.at("decision")=="unchanged" && repeat.at("training_runs")==0 &&
          model_id(file)==id,"duplicate retraining");
    auto invalid=lesson;
    invalid["spans"][1]["label"]="ARG2";
    reject([&]{work(json::array({invalid}));},"contradictory prior");
    auto impossible=row("The machine tessellates 19 panels over 2 cycles.",
                        {{"tessellates","IMPOSSIBLE"}},"retention");
    auto bad=work(json::array({impossible}));
    check(bad["decision"]=="withheld" && model_id(file)==id,"regression published");
    auto motion=row("Zora reports 5 leagues in 4 beats.",
                    {{"reports","FN_2000"},{"5","VALUE_0"},{"4","VALUE_1"}});
    motion["relations"]={{{"from",0},{"to",1},{"label","distance_port"}}};
    auto hold_gate = [&](const Predictor &probe){
        auto data = probe("Zora reports 3 leagues in 6 beats.");
        return json{{"pass",false}, {"model", data.at("model_id")},
                    {"link",data.at("relations").at(0).at("label")}};
    };
    auto veto=learn(store.path,argv[1],json::array({motion}),hold_gate);
    check(veto.at("decision")=="withheld" && model_id(file)==id &&
          veto.at("serving").at("model")==veto.at("candidate") &&
          veto.at("serving").at("link")=="distance_port","serving veto");
    auto malformed_gate=learn(store.path,argv[1],json::array({motion}),
        [](const Predictor &){ return json{{"pass","true"}}; });
    check(malformed_gate.at("decision")=="withheld" && model_id(file)==id,"veto type");
    auto ok=learn(store.path,argv[1],json::array({motion}),[&](const Predictor &probe){
        auto report = hold_gate(probe);
        report["pass"]=report.at("link")=="distance_port";
        return report;
    });
    std::cout<<ok.dump()<<std::endl;
    check(ok.at("decision")=="published" && ok["training_rows"]==2,"new relation");
    check(predict(file,"Zora reports 3 leagues in 6 beats.")["relations"][0]["label"]==
          "distance_port","new relationship missing");
    check(predict(file,example(5,21)["prompt"])["spans"][0]["label"]=="FN_FAB007",
          "prior learning forgotten");
    auto path=fs::path(file).parent_path();
    check(model_id(path/"rollback.lsm")==id,"last-good missing");
    std::ofstream(path/(model_id(file)+".examples.cbor"),std::ios::app)<<"!";
    reject([&]{work(json::array({motion}));},"unverified ledger");
    check(model_id(file)==ok.at("model_id").get<std::string>(),"ledger failure touched active");
    std::cout<<"Store isolation, token alignment, leakage, repeated rows, retention, new roles and links passed.\n";
}

