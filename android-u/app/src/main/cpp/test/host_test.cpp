// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Dennis Godowsky
//
// The phone's engine, run on a computer against a real model: what the app's llama.cpp
// path does, checked without a phone. test/host-test.sh builds and runs it.
//   u_host_test MODEL.gguf
#include <cstdio>
#include <cstdlib>
#include <string>

#include "u_engine.h"

using namespace phosphor_u;

static int fails = 0;
#define CHECK(c, what)                                   \
    do {                                                 \
        if (!(c)) {                                      \
            std::printf("FAIL: %s\n", what);             \
            fails++;                                     \
        } else {                                         \
            std::printf("ok:   %s\n", what);             \
        }                                                \
    } while (0)

int main(int argc, char ** argv) {
    if (argc < 2) {
        std::printf("usage: %s MODEL.gguf\n", argv[0]);
        return 2;
    }
    Engine e;
    LoadOptions lo;
    lo.n_ctx = 4096;
    std::string err = e.load(argv[1], lo);
    CHECK(err.empty(), ("loads: " + err).c_str());
    if (!err.empty()) return 1;
    std::printf("      %s · template thinks: %d\n", e.description().c_str(), e.template_thinks());

    std::vector<Message> chat = {{"system", "You are a helpful assistant. Keep answers short."},
                                 {"user", "What is the capital of France? One word."}};
    GenOptions go;
    go.temperature = 0.0f;
    go.max_tokens = 1500;
    go.thinking = "off";
    std::string thought, answer;
    Stats s = e.generate(chat, go, [&](const char * kind, const std::string & t) {
        (std::string(kind) == "thought" ? thought : answer) += t;
    });
    std::printf("      off: answer=[%s] thought=%zu chars · %d prompt tokens · %d generated · %s · %.1f tok/s\n",
                answer.c_str(), thought.size(), s.prompt_tokens, s.gen_tokens, s.stop_reason.c_str(),
                s.gen_tokens / (s.gen_s > 0 ? s.gen_s : 1));
    CHECK(answer.find("Paris") != std::string::npos, "thinking off: answers Paris");
    CHECK(thought.empty(), "thinking off: no thought");
    CHECK(answer.find("<think>") == std::string::npos && answer.find("<|im_end|>") == std::string::npos,
          "no template tags in the answer");
    CHECK(s.stop_reason == "eos", "stops on its own");

    // the next turn reuses what the model already read
    chat.push_back({"assistant", answer});
    chat.push_back({"user", "What is 17 times 23? Work it out, then give the number."});
    go.thinking = "medium";
    thought.clear();
    answer.clear();
    s = e.generate(chat, go, [&](const char * kind, const std::string & t) {
        (std::string(kind) == "thought" ? thought : answer) += t;
    });
    std::printf("      medium: answer=[%s] thought=%zu chars · reused %d · read %d · %s\n", answer.c_str(),
                thought.size(), s.reused_tokens, s.prompt_tokens, s.stop_reason.c_str());
    CHECK(answer.find("391") != std::string::npos, "thinking on: answers 391");
    CHECK(!thought.empty(), "thinking on: the thought streams separately");
    CHECK(thought.find("<think>") == std::string::npos, "no <think> tag in the thought");
    CHECK(s.reused_tokens > 20, "the earlier turn is reused, not read again");

    // stop from another thread cuts it off
    chat.push_back({"assistant", answer});
    chat.push_back({"user", "Write a long essay about the history of Rome."});
    go.thinking = "off";
    go.max_tokens = 2000;
    int pieces = 0;
    s = e.generate(chat, go, [&](const char *, const std::string &) {
        if (++pieces == 5) e.stop();
    });
    CHECK(s.stop_reason == "stopped" && s.gen_tokens < 10, "stop() cuts the answer off");

    std::printf(fails ? "\n%d FAILED\n" : "\nall passed\n", fails);
    return fails ? 1 : 0;
}
