// Standalone WSL reference capture against the pristine, pinned llama.cpp libraries.
#include "llama.h"
#include "ggml-backend.h"
#include "nlohmann/json.hpp"
#include "residual-add.h"

#include <algorithm>
#include <charconv>
#include <chrono>
#include <cmath>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <memory>
#include <optional>
#include <string>
#include <string_view>
#include <vector>

using json = nlohmann::json;
using clock_type = std::chrono::steady_clock;

static std::string metadata(const llama_model *model, const std::string &key) {
    char value[512] = {};
    int n = llama_model_meta_val_str(model, key.c_str(), value, sizeof(value));
    if (n < 0 || static_cast<size_t>(n) >= sizeof(value))
        throw std::runtime_error("Missing or oversized GGUF field " + key);
    return std::string(value, n);
}

static int suffix(std::string_view name, std::string_view marker) {
    if (!name.starts_with(marker)) return -1;
    int slot = -1;
    const auto [end, err] = std::from_chars(name.data()+marker.size(), name.data()+name.size(), slot);
    return err==std::errc() && end==name.data()+name.size() ? slot : -1;
}

#include "inkling-expert-corpus.h"

struct Capture {
    std::vector<json> visits;
    std::vector<int> slot_to_visit;
    std::optional<ResidualAdd> residual;
    bool active = false;
    std::string error;

    explicit Capture(const llama_model *model) {
        const auto arch = metadata(model, "general.architecture");
        if (arch != "inkling2_loop") throw std::runtime_error("Probe targets inkling2_loop GGUF");
        const int phys = std::stoi(metadata(model, arch + ".block_count"));
        const int first = std::stoi(metadata(model, arch + ".loop.start"));
        const int end = std::stoi(metadata(model, arch + ".loop.end"));
        const int count = std::stoi(metadata(model, arch + ".loop.count"));
        const int n = llama_model_n_layer(model);
        if (first <= 0 || first >= end || end > phys || count < 1 ||
                n != phys+(count-1)*(end-first))
            throw std::runtime_error("Unexpected Inkling loop geometry");
        slot_to_visit.resize(n, -1);
        auto visit = [&](int ip, int slot, int pass) {
            int index = static_cast<int>(visits.size());
            slot_to_visit.at(slot) = index;
            visits.push_back({{"visit",index},{"physical_layer",ip},{"cache_index",slot},
                {"loop_pass",pass ? json(pass) : json(nullptr)},
                {"activation",{{"observed",false}}},{"experts",{{"observed",false}}}});
        };
        // Mirror src/models/inkling2-loop.cpp. Tensor name suffixes are cache slots.
        for (int ip=0; ip<first; ++ip) visit(ip,ip,0);
        for (int pass=0; pass<count; ++pass) {
            for (int ip=first; ip<end; ++ip) {
                int slot = pass==0 ? ip : phys+(pass-1)*(end-first)+(ip-first);
                visit(ip,slot,pass+1);
            }
        }
        for (int ip=end; ip<phys; ++ip) visit(ip,ip,0);
    }

    void clear() {
        for (auto &v : visits) {
            v["activation"] = {{"observed",false}};
            v["experts"] = {{"observed",false}};
        }
        error.clear();
    }

    static bool eval(ggml_tensor *t, bool ask, void *data) {
        auto &self = *static_cast<Capture *>(data);
        if (!self.active || !self.error.empty()) return !ask;
        try {
            return self.tensor(t, ask);
        } catch (const std::exception &e) {
            self.error = e.what();
            return false;
        }
    }

    bool tensor(ggml_tensor *t, bool ask) {
        if (residual) {
            int role = residual->role(t);
            if (role >= 0) {
                if (ask) return true;
                residual->sample(role, t);
            }
        }
        int slot = suffix(t->name, "l_out-");
        bool activation = slot >= 0;
        if (!activation) slot = suffix(t->name, "ffn_moe_topk-");
        if (slot < 0) return !ask;
        if (ask) return true;
        json &row = visits.at(slot_to_visit.at(slot));
        json &item = row[activation ? "activation":"experts"];
        const int64_t width = t->ne[0], rows = t->ne[1];
        item = {{"observed",false},{"name",t->name},{"dtype",ggml_type_name(t->type)},
                {"shape",{width,rows,t->ne[2],t->ne[3]}},{"last_token_only",true}};
        auto buffer = t->view_src ? t->view_src->buffer : t->buffer;
        if (buffer) item["buffer"] = ggml_backend_buffer_name(buffer);
        if (width < 1 || width > 100000 || rows < 1 || t->ne[2] != 1 || t->ne[3] != 1) {
            item["reason"] = "Unexpected tensor shape";
            return true;
        }
        const size_t offset = (rows-1)*t->nb[1];
        if (!activation) {
            if (t->type!=GGML_TYPE_I32 || t->nb[0]!=sizeof(int32_t)) {
                item["reason"]="Expected scalar I32 routing IDs";
                return true;
            }
            std::vector<int32_t> ids(width);
            ggml_backend_tensor_get(t,ids.data(),offset,ids.size()*sizeof(int32_t));
            item["ids"] = ids;
        } else {
            std::vector<float> values(width);
            if (t->type==GGML_TYPE_F32 && t->nb[0]==sizeof(float)) {
                ggml_backend_tensor_get(t,values.data(),offset,values.size()*sizeof(float));
            } else if (t->type==GGML_TYPE_F16 && t->nb[0]==sizeof(ggml_fp16_t)) {
                std::vector<ggml_fp16_t> half(width);
                ggml_backend_tensor_get(t,half.data(),offset,half.size()*sizeof(ggml_fp16_t));
                for (size_t i=0;i<values.size();++i) values[i]=ggml_fp16_to_fp32(half[i]);
            } else {
                item["reason"]="Unsupported activation type/stride";
                return true;
            }
            double squares = 0;
            for (float x: values) {
                if (!std::isfinite(x)) throw std::runtime_error("Non-finite reference activation");
                squares += static_cast<double>(x)*x;
            }
            auto [lo, hi] = std::minmax_element(values.begin(),values.end());
            item["rms"]=std::sqrt(squares/values.size());
            item["min"]=*lo;
            item["max"]=*hi;
        }
        item["observed"]=true;
        return true;
    }
};

static json run_phase(llama_context *ctx, Capture &capture, const std::vector<llama_token> &ids,
                      int position, int n_vocab) {
    capture.clear();
    auto begin = clock_type::now();
    const int ubatch = 16;
    auto batch = std::unique_ptr<llama_batch_ext, decltype(&llama_batch_ext_free)>(llama_batch_ext_init(ctx), llama_batch_ext_free);
    // One sequence in monotonic position order. Only the last chunk needs observation.
    for (size_t start=0; start<ids.size(); start+=ubatch) {
        const int count=std::min<size_t>(ubatch,ids.size()-start);
        llama_batch_ext_clear(batch.get());
        capture.active = start+count==ids.size();
        for (int j=0; j<count; ++j) {
            const int row=llama_batch_ext_add_token(batch.get(),0,ids[start+j]);
            const llama_pos pos=static_cast<llama_pos>(position+start+j);
            if (row<0 || !llama_batch_ext_set_pos(batch.get(),row,&pos) ||
                    !llama_batch_ext_set_output_logits(batch.get(),row,j==count-1 && capture.active))
                throw std::runtime_error("Could not construct a native input batch");
        }
        if (llama_process(ctx,LLAMA_PROCESS_TYPE_DECODE,batch.get())!=0 || !capture.error.empty())
            throw std::runtime_error("llama_process failed " + capture.error);
    }
    llama_synchronize(ctx);
    capture.active=false;
    const float *logits=llama_get_logits_ith(ctx,-1);
    if (!logits) throw std::runtime_error("Missing logits at end of phase");
    const int prediction=std::max_element(logits,logits+n_vocab)-logits;
    auto elapsed=std::chrono::duration<double,std::milli>(clock_type::now()-begin).count();
    return {{"token_id",ids.back()},{"position",position+ids.size()-1},{"input_count",ids.size()},
            {"argmax_next_token",prediction},{"instrumented_elapsed_ms",elapsed},{"visits",capture.visits}};
}

int main(int argc,char **argv) {
    try {
        const bool corpus_mode = argc==5 && std::string_view(argv[4])=="--expert-corpus";
        if (!corpus_mode && argc!=4 && argc!=7) throw std::runtime_error("Usage: probe model.gguf input.json output.json [prefill|decode slot model_sha256]");
        std::filesystem::path payload = std::string(argv[3]) + ".add.bin";
        if (argc==7 && std::filesystem::exists(payload)) throw std::runtime_error("Residual payload file already exists");
        if (std::filesystem::exists(argv[3])) throw std::runtime_error("Output file already exists");
        json input=json::parse(std::ifstream(argv[2]));
        std::vector<llama_token> ids;
        if (!corpus_mode) ids=input.at("prompt_ids").get<std::vector<llama_token>>();
        if (!corpus_mode && (ids.empty() || ids.size()>512)) throw std::runtime_error("Expected 1 to 512 genuine prompt IDs");
        llama_backend_init();
        struct EngineCleanup {~EngineCleanup(){llama_backend_free();}} free_engine;
        ggml_backend_load_all();
        auto gpu=ggml_backend_dev_by_type(GGML_BACKEND_DEVICE_TYPE_GPU);
        if (!gpu) throw std::runtime_error("No GPU backend in this build");
        ggml_backend_dev_t devices[]={gpu,nullptr};
        auto mp=llama_model_default_params(); mp.devices=devices; mp.n_gpu_layers=99;
        auto model=std::unique_ptr<llama_model,decltype(&llama_model_free)>(
            llama_model_load_from_file(argv[1],mp),llama_model_free);
        if (!model) throw std::runtime_error("Model load failed");
        Capture capture(model.get());
        if (argc==7) {
            std::string phase = argv[4];
            if (phase!="prefill" && phase!="decode") throw std::runtime_error("Unknown residual phase");
            if (phase=="decode" && (!input.contains("continuation_token_id") || input.at("continuation_token_id").is_null()))
                throw std::runtime_error("Decode residual capture requires a continuation ID");
            std::string digest = argv[6];
            if (digest.size()!=64 || digest.find_first_not_of("0123456789abcdef")!=std::string::npos)
                throw std::runtime_error("Expected lowercase model SHA-256");
            std::string index = argv[5];
            int slot = -1;
            auto [end, err] = std::from_chars(index.data(), index.data()+index.size(), slot);
            if (err!=std::errc() || end!=index.data()+index.size() || slot<0 ||
                static_cast<size_t>(slot)>=capture.slot_to_visit.size())
                throw std::runtime_error("Unknown residual cache slot");
            capture.residual.emplace(slot, phase);
            capture.residual->enabled = phase=="prefill";
        }
        auto cp=llama_context_default_params();
        cp.n_ctx=2048; cp.n_batch=64; cp.n_ubatch=16; cp.n_threads=4; cp.n_threads_batch=4;
        cp.flash_attn_type=LLAMA_FLASH_ATTN_TYPE_AUTO; cp.type_k=GGML_TYPE_F16; cp.type_v=GGML_TYPE_F16;
        cp.cb_eval=Capture::eval; cp.cb_eval_user_data=&capture;
        std::optional<ExpertCorpus> corpus;
        if (corpus_mode) {
            corpus.emplace(capture.visits.size(),std::stoi(metadata(model.get(),"inkling2_loop.expert_count")),
                           std::stoi(metadata(model.get(),"inkling2_loop.expert_used_count")));
            cp.cb_eval=ExpertCorpus::eval; cp.cb_eval_user_data=&*corpus;
        }
        auto ctx=std::unique_ptr<llama_context,decltype(&llama_free)>(llama_init_from_model(model.get(),cp),llama_free);
        if (!ctx) throw std::runtime_error("Context creation failed");
        const int n=llama_vocab_n_tokens(llama_model_get_vocab(model.get()));
        if (corpus_mode) {
            auto report=expert_corpus_run(ctx.get(), *corpus, input, capture.visits, n);
            report["device"]=ggml_backend_dev_name(gpu);
            report["model_path"]=argv[1];
            std::ofstream out(argv[3]);
            out << report.dump() << '\n';
            out.close();
            if (!out) throw std::runtime_error("Corpus output write failed");
            return 0;
        }
        auto check=[&](int id){ if (id<0 || id>=n) throw std::runtime_error("Invalid vocabulary ID"); };
        for (auto id:ids) check(id);
        json result={{"schema","anpm.inkling-layer-reference.v1"},
            {"engine_commit","19bc41dbb41e858eebc269b49ccdec1f0d28880c"},
            {"model_name",std::filesystem::path(argv[1]).filename().string()},{"model_path",argv[1]},
            {"source_request_id",input.at("request_id")},{"label",input.at("label")},{"source_prompt",input.value("prompt","")},
            {"capture_unix_seconds",std::chrono::system_clock::to_time_t(std::chrono::system_clock::now())},
            {"device",ggml_backend_dev_name(gpu)},{"prompt_ids",ids},
            {"settings",{{"context",2048},{"batch",64},{"microbatch",16},{"threads",4},{"gpu_layers_requested",99}}},
            {"notice","Separate instrumented reference run. Synchronization and tensor copies perturb timing. RMS and expert IDs describe the last token in each phase. Visit order and physical/slot mappings come from checkpoint geometry; observed fields require an actual backend callback."}};
        result["prefill"]=run_phase(ctx.get(),capture,ids,0,n);
        result["decode"]=nullptr;
        result["continuation_token_id"]=nullptr;
        if (input.contains("continuation_token_id") && !input.at("continuation_token_id").is_null()) {
            const int id=input.at("continuation_token_id"); check(id);
            result["continuation_token_id"]=id;
            result["prefill"]["argmax_matches_recorded_next"]=result["prefill"]["argmax_next_token"]==id;
            if (capture.residual) capture.residual->enabled = capture.residual->phase=="decode";
            result["decode"]=run_phase(ctx.get(),capture,{id},ids.size(),n);
            if (input.contains("expected_following_token_id"))
                result["decode"]["argmax_matches_recorded_next"]=result["decode"]["argmax_next_token"]==input["expected_following_token_id"];
        }
        if (capture.residual) {
            auto &op = *capture.residual;
            auto report = op.save(payload);
            const auto &phase = result.at(op.phase);
            const auto &visit = phase.at("visits").at(capture.slot_to_visit.at(op.slot));
            for (auto key : {"visit", "physical_layer", "loop_pass"}) report[key] = visit.at(key);
            for (auto key : {"position", "token_id"}) report[key] = phase.at(key);
            report["model_sha256"] = argv[6];
            report["source_request_id"] = result.at("source_request_id");
            result["residual"] = std::move(report);
        }
        std::ofstream out(argv[3]);
        out << result.dump(2) << '\n';
        out.close();
        if (!out) throw std::runtime_error("Output write failed");
        return 0;
    } catch (const std::exception &e) {
        std::cerr << "probe: " << e.what() << '\n';
        return 1;
    }
}
