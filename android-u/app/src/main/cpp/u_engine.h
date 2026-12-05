// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Dennis Godowsky
//
// Phosphor U's llama.cpp engine: one model, one conversation at a time, on the phone.
// Plain C++ (no JNI) so the same file is tested on a computer (test/host_test.cpp) and
// built into the app (jni.cpp wraps it).
#pragma once

#include <atomic>
#include <functional>
#include <memory>
#include <string>
#include <vector>

struct llama_model;
struct llama_context;
struct common_chat_templates;

namespace phosphor_u {

struct Message {
    std::string role;     // "system", "user" or "assistant"
    std::string content;
};

struct LoadOptions {
    int n_ctx = 4096;
    int n_threads = 0;     // 0: the phone's big cores, worked out here
    int n_gpu_layers = 0;  // the CPU build ignores it; kept for a GPU build
};

struct GenOptions {
    float temperature = 0.7f;
    float top_p = 0.95f;
    int top_k = 40;
    int max_tokens = 1024;
    // "off", "low", "medium", "high": Off switches thinking off where the template can
    // (Qwen3's enable_thinking); the levels reach gpt-oss as reasoning_effort
    std::string thinking = "medium";
    uint32_t seed = 0xFFFFFFFF;
};

struct Stats {
    int prompt_tokens = 0;    // the prompt's tokens that had to be read this turn
    int reused_tokens = 0;    // the start of the conversation the model already had
    int gen_tokens = 0;
    double prompt_s = 0, gen_s = 0;
    std::string stop_reason;  // "eos", "length", "stopped", "context", "error"
};

// what streams out: kind is "thought" or "answer", text a new piece of it
using OnPiece = std::function<void(const char * kind, const std::string & text)>;

class Engine {
  public:
    Engine();
    ~Engine();

    // empty string when loaded, else why not
    std::string load(const std::string & path, const LoadOptions & opts);
    void unload();
    bool loaded() const { return model_ != nullptr; }

    std::string description() const;  // "qwen3 · 1.7B · Q4_K_M · ctx 4096"
    bool template_thinks() const;      // the template has a thinking switch or channel

    // Answer the conversation (system prompt first, the user's message last). Blocks
    // until done or stop(); pieces stream through on_piece on this thread.
    Stats generate(const std::vector<Message> & messages, const GenOptions & opts,
                   const OnPiece & on_piece);
    void stop() { stop_.store(true); }

  private:
    llama_model * model_ = nullptr;
    llama_context * ctx_ = nullptr;
    common_chat_templates * tmpls_ = nullptr;
    std::vector<int32_t> cached_;  // the tokens in the context now, for reuse next turn
    std::atomic<bool> stop_{false};
    LoadOptions load_opts_;
    std::string path_;
};

// the phone's big cores: half the cores, at least 2, at most 8
int default_threads();

}  // namespace phosphor_u
