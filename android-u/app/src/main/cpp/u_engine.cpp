// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Dennis Godowsky
#include "u_engine.h"

#include <algorithm>
#include <chrono>
#include <cstdio>
#include <mutex>
#include <thread>

#include "chat.h"
#include "common.h"
#include "llama.h"

namespace phosphor_u {

namespace {

std::once_flag g_backend_once;

using clock_t_ = std::chrono::steady_clock;

double since(clock_t_::time_point t0) {
    return std::chrono::duration<double>(clock_t_::now() - t0).count();
}

// the new part of `now` after what was already sent; "" when the parser rewrote the
// start (it can, while a tag is still half-written), so nothing is sent twice
std::string delta(const std::string & now, std::string & sent) {
    if (now.size() <= sent.size() || now.compare(0, sent.size(), sent) != 0) {
        return "";
    }
    std::string out = now.substr(sent.size());
    sent = now;
    return out;
}

const char * effort_json(const std::string & level) {
    if (level == "high") return "\"high\"";
    if (level == "medium") return "\"medium\"";
    return "\"low\"";  // "low", and "off" for a model that can't stop thinking (gpt-oss)
}

}  // namespace

int default_threads() {
    unsigned n = std::thread::hardware_concurrency();
    if (n == 0) n = 4;
    return (int) std::clamp(n / 2, 2u, 8u);
}

Engine::Engine() {
    std::call_once(g_backend_once, [] { llama_backend_init(); });
}

Engine::~Engine() { unload(); }

void Engine::unload() {
    if (tmpls_) {
        common_chat_templates_free(tmpls_);
        tmpls_ = nullptr;
    }
    if (ctx_) {
        llama_free(ctx_);
        ctx_ = nullptr;
    }
    if (model_) {
        llama_model_free(model_);
        model_ = nullptr;
    }
    cached_.clear();
    path_.clear();
}

std::string Engine::load(const std::string & path, const LoadOptions & opts) {
    unload();
    llama_model_params mp = llama_model_default_params();
    mp.n_gpu_layers = opts.n_gpu_layers;
    model_ = llama_model_load_from_file(path.c_str(), mp);
    if (!model_) {
        return "llama.cpp couldn't read the model (a damaged file, or a kind it doesn't know)";
    }
    llama_context_params cp = llama_context_default_params();
    const int train = llama_model_n_ctx_train(model_);
    cp.n_ctx = (uint32_t) std::max(512, train > 0 ? std::min(opts.n_ctx, train) : opts.n_ctx);
    cp.n_batch = 512;
    cp.n_ubatch = 512;
    const int threads = opts.n_threads > 0 ? opts.n_threads : default_threads();
    cp.n_threads = threads;
    cp.n_threads_batch = threads;
    ctx_ = llama_init_from_model(model_, cp);
    if (!ctx_) {
        unload();
        return "not enough memory for this model with that much context (try less context)";
    }
    auto t = common_chat_templates_init(model_, "");
    tmpls_ = t.release();
    load_opts_ = opts;
    load_opts_.n_ctx = (int) cp.n_ctx;
    load_opts_.n_threads = threads;
    path_ = path;
    return "";
}

std::string Engine::description() const {
    if (!model_) return "";
    char desc[256];
    llama_model_desc(model_, desc, sizeof(desc));
    return std::string(desc) + " · ctx " + std::to_string(load_opts_.n_ctx) + " · " +
           std::to_string(load_opts_.n_threads) + " threads";
}

bool Engine::template_thinks() const {
    if (!model_) return false;
    const char * tpl = llama_model_chat_template(model_, nullptr);
    if (!tpl) return false;
    std::string s(tpl);
    return s.find("enable_thinking") != std::string::npos || s.find("<think>") != std::string::npos ||
           s.find("reasoning_effort") != std::string::npos ||
           s.find("<|channel|>") != std::string::npos;
}

Stats Engine::generate(const std::vector<Message> & messages, const GenOptions & opts,
                       const OnPiece & on_piece) {
    Stats st;
    stop_.store(false);
    if (!model_ || !ctx_) {
        st.stop_reason = "error";
        return st;
    }
    const llama_vocab * vocab = llama_model_get_vocab(model_);

    common_chat_templates_inputs in;
    for (const auto & m : messages) {
        common_chat_msg msg;
        msg.role = m.role;
        msg.content = m.content;
        in.messages.push_back(std::move(msg));
    }
    in.add_generation_prompt = true;
    in.use_jinja = true;
    in.enable_thinking = opts.thinking != "off";
    // the thought comes back apart from the answer (and the prompt's own empty
    // <think></think>, when thinking is off, is never part of the answer)
    in.reasoning_format = COMMON_REASONING_FORMAT_DEEPSEEK;
    in.chat_template_kwargs["reasoning_effort"] = effort_json(opts.thinking);
    common_chat_session session(tmpls_, vocab, in);
    const std::string prompt = session.prompt().str();

    // the template usually writes the BOS itself; add one only when it didn't
    bool add_bos = llama_vocab_get_add_bos(vocab);
    if (add_bos) {
        const std::string bos = common_token_to_piece(ctx_, llama_vocab_bos(vocab), true);
        if (!bos.empty() && prompt.compare(0, bos.size(), bos) == 0) add_bos = false;
    }
    std::vector<llama_token> tokens = common_tokenize(ctx_, prompt, add_bos, true);
    const int n_ctx = (int) llama_n_ctx(ctx_);
    if ((int) tokens.size() + 8 >= n_ctx) {
        st.stop_reason = "context";
        return st;
    }

    // reuse what the model already read: a chat grows at the end, so most of the prompt
    // is the same as last turn's
    size_t keep = 0;
    while (keep < cached_.size() && keep < tokens.size() && cached_[keep] == tokens[keep]) keep++;
    if (keep == tokens.size()) keep--;  // at least one token to read, for its logits
    llama_memory_t mem = llama_get_memory(ctx_);
    if (!llama_memory_seq_rm(mem, 0, (llama_pos) keep, -1)) {
        llama_memory_clear(mem, true);
        keep = 0;
    }
    cached_.assign(tokens.begin(), tokens.begin() + (long) keep);
    st.reused_tokens = (int) keep;
    st.prompt_tokens = (int) (tokens.size() - keep);

    common_batch batch(ctx_);
    auto t0 = clock_t_::now();
    for (size_t i = keep; i < tokens.size(); i += 512) {
        if (stop_.load()) {
            st.stop_reason = "stopped";
            return st;
        }
        batch.clear();
        const size_t end = std::min(tokens.size(), i + 512);
        for (size_t j = i; j < end; j++) {
            batch.add(tokens[j], (llama_pos) j, 0, j == tokens.size() - 1);
        }
        if (llama_process(ctx_, LLAMA_PROCESS_TYPE_DECODE, batch.get()) != 0) {
            llama_memory_clear(mem, true);
            cached_.clear();
            st.stop_reason = "error";
            return st;
        }
        cached_.insert(cached_.end(), tokens.begin() + (long) i, tokens.begin() + (long) end);
    }
    st.prompt_s = since(t0);

    llama_sampler * smpl = llama_sampler_chain_init(llama_sampler_chain_default_params());
    if (opts.temperature <= 0.0f) {
        llama_sampler_chain_add(smpl, llama_sampler_init_greedy());
    } else {
        llama_sampler_chain_add(smpl, llama_sampler_init_top_k(opts.top_k));
        llama_sampler_chain_add(smpl, llama_sampler_init_top_p(opts.top_p, 1));
        llama_sampler_chain_add(smpl, llama_sampler_init_temp(opts.temperature));
        llama_sampler_chain_add(smpl, llama_sampler_init_dist(opts.seed));
    }

    std::string sent_thought, sent_answer, text;
    const auto & stops = session.additional_stops();
    auto emit = [&](const common_chat_msg & msg) {
        std::string d = delta(msg.reasoning_content, sent_thought);
        if (!d.empty()) on_piece("thought", d);
        d = delta(msg.content, sent_answer);
        if (!d.empty()) on_piece("answer", d);
    };

    auto t1 = clock_t_::now();
    llama_pos pos = (llama_pos) tokens.size();
    st.stop_reason = "length";
    for (int n = 0; n < opts.max_tokens; n++) {
        if (stop_.load()) {
            st.stop_reason = "stopped";
            break;
        }
        if (pos + 1 >= n_ctx) {
            st.stop_reason = "context";
            break;
        }
        const llama_token tok = llama_sampler_sample(smpl, ctx_, -1);
        if (llama_vocab_is_eog(vocab, tok)) {
            st.stop_reason = "eos";
            break;
        }
        const std::string piece = common_token_to_piece(ctx_, tok, true);
        text += piece;
        common_chat_input chunk;
        chunk.append(piece, tok);
        emit(session.feed(chunk));
        st.gen_tokens++;

        bool hit = false;
        for (const auto & s : stops) {
            if (!s.empty() && text.size() >= s.size() &&
                text.compare(text.size() - s.size(), s.size(), s) == 0) {
                hit = true;
                break;
            }
        }
        batch.clear();
        batch.add(tok, pos, 0, true);
        if (llama_process(ctx_, LLAMA_PROCESS_TYPE_DECODE, batch.get()) != 0) {
            st.stop_reason = "error";
            break;
        }
        cached_.push_back(tok);
        pos++;
        if (hit) {
            st.stop_reason = "eos";
            break;
        }
    }
    st.gen_s = since(t1);
    llama_sampler_free(smpl);
    emit(session.finish());
    return st;
}

}  // namespace phosphor_u
