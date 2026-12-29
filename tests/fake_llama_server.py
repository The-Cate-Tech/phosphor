#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
"""Stands in for llama.cpp's llama-server in tests: prints the log lines a real one
prints while loading (device buffers, layers, model info), then serves the few
endpoints Phosphor uses, with llama-server's `timings` in the last streamed chunk.

Environment knobs: FAKE_LLAMA_FAIL=1 exits during the load with an error line;
FAKE_LLAMA_SLOW=seconds delays the load."""

import json
import os
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

args = sys.argv[1:]
if "--version" in args:
    print("version: fake (build 0)")
    sys.exit(0)
if "--list-devices" in args:
    print("Available devices:")
    print("  CUDA0: NVIDIA GeForce RTX 4070 Ti SUPER (16376 MiB, 15000 MiB free)")
    print("  CUDA1: NVIDIA GeForce RTX 4060 (8188 MiB, 7900 MiB free)")
    sys.exit(0)


def opt(name, default=None):
    return args[args.index(name) + 1] if name in args else default


port = int(opt("--port", "8083"))
model = opt("-m", "model.gguf")
alias = opt("-a", os.path.basename(model))
ctx = int(opt("-c", "0")) or 4096
device = opt("--device", "auto")
ncmoe = int(opt("--n-cpu-moe", "0"))
log = sys.stdout


def say(line):
    log.write(line + "\n")
    log.flush()


say(f"0.00.010.000 I srv    load_model: loading model '{model}'")
say("0.00.020.000 I print_info: file format = GGUF V3 (latest)")
say("0.00.020.001 I print_info: file type   = Q4_K - Medium")
say("0.00.020.002 I print_info: file size   = 4.70 GiB (4.50 BPW)")
say("0.00.020.003 I print_info: arch                  = qwen3moe")
say("0.00.020.004 I print_info: n_ctx_train           = 40960")
say("0.00.020.005 I print_info: n_layer               = 48")
say("0.00.020.006 I print_info: n_expert              = 128")
say("0.00.020.007 I print_info: n_expert_used         = 8")
say("0.00.020.008 I print_info: model params          = 30.53 B")
time.sleep(float(os.environ.get("FAKE_LLAMA_SLOW", "0")))
_args = sys.argv[1:]
_ctx = int(_args[_args.index("-c") + 1]) if "-c" in _args else 0
if (os.environ.get("FAKE_LLAMA_FAIL_IF_TS") and "-ts" in _args) or (
        os.environ.get("FAKE_LLAMA_FAIL_CTX_OVER")
        and _ctx > int(os.environ["FAKE_LLAMA_FAIL_CTX_OVER"])):
    say("0.00.030.000 E ggml_backend_cuda_buffer_type_alloc_buffer: allocating 4992.16 MiB "
        "on device 0: cudaMalloc failed: out of memory")
    sys.exit(1)
if os.environ.get("FAKE_LLAMA_FAIL"):
    say("0.00.030.000 E load_model: failed to load model: out of memory (fake)")
    sys.exit(1)
say("0.00.030.000 I load_tensors: loading model tensors, this can take a while... (load_mode = mmap)")
devs = ["CUDA0"] if device == "auto" else [] if device == "none" else device.split(",")
say(f"0.00.031.000 I load_tensors: offloaded {49 if devs else 0}/49 layers to GPU")
if devs:
    share = 3800.0 / len(devs)
    for d in devs:
        say(f"0.00.032.000 I load_tensors:        {d} model buffer size =  {share:8.2f} MiB")
say(f"0.00.032.100 I load_tensors:   CPU_Mapped model buffer size =  {(1000.0 if devs else 4800.0) + ncmoe * 90:8.2f} MiB")
for d in devs or ["CPU"]:
    say(f"0.00.040.000 I llama_kv_cache:       {d} KV buffer size =   192.00 MiB")
    say(f"0.00.041.000 I sched_reserve:       {d} compute buffer size =   300.00 MiB")
say(f"0.00.050.000 I llama_context: n_ctx         = {ctx}")
say("0.00.060.000 I srv  server_run_i: model loaded")
say(f"0.00.061.000 I main: server is listening on http://127.0.0.1:{port}")


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _json(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/health":
            self._json({"status": "ok"})
        elif self.path == "/props":
            self._json({"default_generation_settings": {"n_ctx": ctx}, "total_slots": 1,
                        "model_path": model, "model_alias": alias,
                        "build_info": "fake"})
        elif self.path.startswith("/v1/models"):
            self._json({"object": "list", "data": [{"id": alias, "object": "model",
                                                     "owned_by": "llamacpp"}]})
        elif self.path == "/slots":
            self._json([{"id": 0, "n_ctx": ctx, "is_processing": False}])
        else:
            self._json({"error": "not found"}, 404)

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        req = json.loads(self.rfile.read(n) or b"{}")
        if self.path != "/v1/chat/completions":
            self._json({"error": "not found"}, 404)
            return
        words = ("A cathode ray tube paints the picture line by line with a beam of electrons "
                 "that sweeps across phosphor dots, which glow as it passes .").split()
        # FAKE_LLAMA_REPLIES: a JSON file of {question: answer}, for believable pictures
        script = os.environ.get("FAKE_LLAMA_REPLIES")
        if script:
            asked = str((req.get("messages") or [{}])[-1].get("content") or "")
            for q, a in json.loads(open(script, encoding="utf-8").read()).items():
                if q in asked:
                    words = a.split(" ")
        want = min(int(req.get("max_tokens") or 20), len(words)) if not script else len(words)
        delay = 1.0 / float(os.environ.get("FAKE_LLAMA_TPS", "500"))
        prompt_n = max(1, sum(len(m.get("content") or "") for m in req.get("messages", [])) // 4)
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        t0 = time.time()
        for i in range(want):
            chunk = {"choices": [{"index": 0, "delta": {"content": words[i] + " "},
                                  "finish_reason": None}], "object": "chat.completion.chunk"}
            self.wfile.write(f"data: {json.dumps(chunk)}\n\n".encode())
            self.wfile.flush()
            time.sleep(delay)
        ms = max(1.0, (time.time() - t0) * 1000)
        last = {"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
                "object": "chat.completion.chunk",
                "timings": {"cache_n": 0, "prompt_n": prompt_n,
                            "prompt_ms": prompt_n / float(os.environ.get("FAKE_LLAMA_PP", "2960")) * 1000,
                            "prompt_per_second": 2960.0, "predicted_n": want,
                            "predicted_ms": ms, "predicted_per_second": want / (ms / 1000)}}
        self.wfile.write(f"data: {json.dumps(last)}\n\ndata: [DONE]\n\n".encode())
        self.wfile.flush()


srv = ThreadingHTTPServer(("127.0.0.1", port), H)
try:
    srv.serve_forever()
except KeyboardInterrupt:
    pass
