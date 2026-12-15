// Standalone histogram capture on the exact recorded token inputs, separate from serving.
#pragma once
#include <array>

struct ExpertCorpus {
    const int n_experts;
    const int selected;
    const int n_slots;
    std::vector<std::vector<int>> counts;
    std::vector<int> rows;
    std::vector<int32_t> values;
    std::string error;

    ExpertCorpus(int slots, int experts, int used)
        : n_experts(experts), selected(used), n_slots(slots),
          counts(slots, std::vector<int>(experts)), rows(slots) {
        if (slots!=48 || experts!=128 || used!=8)
            throw std::runtime_error("Unexpected routing dimensions for this checkpoint");
    }
    void reset() {
        for (auto &count : counts) std::fill(count.begin(), count.end(), 0);
        std::fill(rows.begin(), rows.end(), 0);
    }
    static bool eval(ggml_tensor *t, bool ask, void *user) {
        auto &self = *static_cast<ExpertCorpus *>(user);
        const int slot = suffix(t->name, "ffn_moe_topk-");
        if (slot < 0) return !ask;
        if (ask) return true;
        try {
            self.read(slot, t);
        } catch (const std::exception &e) {
            self.error = e.what();
            return false;
        }
        return true;
    }
    void read(int slot, ggml_tensor *t) {
        if (slot>=n_slots || t->type!=GGML_TYPE_I32 || t->ne[0]!=selected ||
            t->ne[1]<1 || t->ne[1]>2048 || t->ne[2]!=1 || t->ne[3]!=1 ||
            t->nb[0]!=sizeof(int32_t) || t->nb[1]%sizeof(int32_t))
            throw std::runtime_error("Unexpected expert-index tensor");
        const size_t stride=t->nb[1]/sizeof(int32_t);
        if (stride < static_cast<size_t>(selected) || stride > static_cast<size_t>(n_experts))
            throw std::runtime_error("Unsupported expert-index row stride");
        const size_t n=t->ne[1];
        // topk is a strided view of argsort; the padding contains unselected experts.
        values.resize((n-1)*stride+selected);
        ggml_backend_tensor_get(t, values.data(), 0, values.size()*sizeof(int32_t));
        for (size_t i=0; i<n; ++i) {
            std::array<bool, 128> seen{};
            for (int j=0; j<selected; ++j) {
                const int id=values[i*stride+j];
                if (id<0 || id>=n_experts || seen[id]) throw std::runtime_error("Invalid or duplicate expert ID");
                seen[id]=true;
                ++counts[slot][id];
            }
        }
        rows[slot]+=n;
    }
};

static json expert_phase(llama_context *ctx, ExpertCorpus &cap, llama_batch_ext *batch,
                         const std::vector<llama_token> &tokens, int begin, int count,
                         int position, int batch_size, int n_vocab,
                         const std::vector<llama_token> &expected, int target) {
    cap.reset();
    int matched=0, checked=0;
    for (int offset=0; offset<count; offset+=batch_size) {
        const int size=std::min(batch_size, count-offset);
        const bool request_logits=offset+size==count || batch_size==1;
        llama_batch_ext_clear(batch);
        for (int j=0; j<size; ++j) {
            const int row=llama_batch_ext_add_token(batch, 0, tokens.at(begin+offset+j));
            llama_pos pos=position+offset+j;
            if (row<0 || !llama_batch_ext_set_pos(batch,row,&pos) ||
                !llama_batch_ext_set_output_logits(batch,row,request_logits && j==size-1))
                throw std::runtime_error("Could not construct corpus batch");
        }
        if (llama_process(ctx,LLAMA_PROCESS_TYPE_DECODE,batch)!=0 || !cap.error.empty())
            throw std::runtime_error("Corpus inference failed: "+cap.error);
        if (request_logits) {
            const int expected_index=target+(batch_size==1 ? offset : 0);
            if (expected_index>=0 && expected_index<static_cast<int>(expected.size())) {
                const float *logits=llama_get_logits_ith(ctx,-1);
                if (!logits) throw std::runtime_error("Missing requested logits");
                const int next=std::max_element(logits,logits+n_vocab)-logits;
                matched+=next==expected.at(expected_index);
                ++checked;
            }
        }
    }
    llama_synchronize(ctx);
    if (std::any_of(cap.rows.begin(), cap.rows.end(), [count](int n){return n!=count;}))
        throw std::runtime_error("Missing or duplicate expert callbacks at one or more visits");
    return {{"rows",count},{"counts_by_cache_slot",cap.counts},
            {"argmax_checked",checked},{"argmax_matched",matched}};
}

static json expert_corpus_run(llama_context *ctx, ExpertCorpus &cap, const json &input,
                              const json &visits, int n_vocab) {
    auto batch=std::unique_ptr<llama_batch_ext,decltype(&llama_batch_ext_free)>(llama_batch_ext_init(ctx),llama_batch_ext_free);
    json report={{"schema","anpm.inkling-expert-corpus.v1"},{"n_experts",cap.n_experts},
                 {"selected",cap.selected},{"n_slots",cap.n_slots},{"visits",json::array()},
                 {"cases",json::array()},{"model_sha256",input.at("model_sha256")}};
    for (const auto &visit : visits) {
        report["visits"].push_back({{"visit",visit.at("visit")},{"physical_layer",visit.at("physical_layer")},
                                   {"cache_index",visit.at("cache_index")},{"loop_pass",visit.at("loop_pass")}});
    }
    for (const auto &c : input.at("cases")) {
        const auto prompt=c.at("prompt_ids").get<std::vector<llama_token>>();
        const auto output=c.at("output_ids").get<std::vector<llama_token>>();
        const int decode=c.at("decode_rows").get<int>();
        if (prompt.empty() || output.size() > 2048 || decode<0 || decode>static_cast<int>(output.size()) ||
            prompt.size()+decode>2048 || static_cast<int>(prompt.size())!=c.at("prompt_rows").get<int>())
            throw std::runtime_error("Invalid corpus input lengths");
        auto invalid=[n_vocab](int token){return token<0 || token>=n_vocab;};
        if (std::any_of(prompt.begin(),prompt.end(),invalid) || std::any_of(output.begin(),output.end(),invalid))
            throw std::runtime_error("Invalid token ID");
        llama_memory_clear(llama_get_memory(ctx), true);
        json row={{"id",c.at("id")},{"request_id",c.at("request_id")}};
        row["prompt"]=expert_phase(ctx,cap,batch.get(),prompt,0,prompt.size(),0,16,n_vocab,output,0);
        row["decode"]=expert_phase(ctx,cap,batch.get(),output,0,decode,prompt.size(),1,n_vocab,output,1);
        report["cases"].push_back(std::move(row));
        std::cerr<<"Measured corpus item "<<c.at("id")<<" ("<<prompt.size()<<" prompt, "<<decode<<" decode)"<<std::endl;
    }
    return report;
}
