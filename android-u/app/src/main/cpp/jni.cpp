// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Dennis Godowsky
//
// The JNI side of org.catetech.phosphor.u.engine.LlamaNative: a handle per Engine, and
// pieces streamed back to a Kotlin callback on the generating thread.
#include <jni.h>

#include <string>
#include <vector>

#include "u_engine.h"

using phosphor_u::Engine;

namespace {

std::string str(JNIEnv * env, jstring s) {
    if (!s) return "";
    const char * c = env->GetStringUTFChars(s, nullptr);
    std::string out(c);
    env->ReleaseStringUTFChars(s, c);
    return out;
}

// Java's "modified UTF-8" rejects some valid UTF-8 (4-byte emoji); build the string from
// bytes instead, and hold back a piece that ends mid-character
jstring jstr(JNIEnv * env, const std::string & s) {
    jbyteArray bytes = env->NewByteArray((jsize) s.size());
    env->SetByteArrayRegion(bytes, 0, (jsize) s.size(), (const jbyte *) s.data());
    jclass cls = env->FindClass("java/lang/String");
    jmethodID ctor = env->GetMethodID(cls, "<init>", "([BLjava/lang/String;)V");
    jstring enc = env->NewStringUTF("UTF-8");
    auto out = (jstring) env->NewObject(cls, ctor, bytes, enc);
    env->DeleteLocalRef(bytes);
    env->DeleteLocalRef(enc);
    env->DeleteLocalRef(cls);
    return out;
}

// how many bytes at the end of s are an incomplete UTF-8 character
size_t partial_tail(const std::string & s) {
    size_t n = s.size();
    for (size_t back = 1; back <= 4 && back <= n; back++) {
        unsigned char c = (unsigned char) s[n - back];
        if ((c & 0xC0) == 0x80) continue;  // a continuation byte: keep looking back
        size_t need = (c & 0x80) == 0 ? 1 : (c & 0xE0) == 0xC0 ? 2 : (c & 0xF0) == 0xE0 ? 3 : 4;
        return need > back ? back : 0;
    }
    return 0;
}

Engine * eng(jlong h) { return reinterpret_cast<Engine *>(h); }

}  // namespace

extern "C" {

JNIEXPORT jlong JNICALL Java_org_catetech_phosphor_u_engine_LlamaNative_create(JNIEnv *, jclass) {
    return reinterpret_cast<jlong>(new Engine());
}

JNIEXPORT void JNICALL Java_org_catetech_phosphor_u_engine_LlamaNative_destroy(JNIEnv *, jclass, jlong h) {
    delete eng(h);
}

JNIEXPORT jstring JNICALL Java_org_catetech_phosphor_u_engine_LlamaNative_load(
        JNIEnv * env, jclass, jlong h, jstring path, jint n_ctx, jint n_threads) {
    phosphor_u::LoadOptions o;
    o.n_ctx = n_ctx;
    o.n_threads = n_threads;
    return env->NewStringUTF(eng(h)->load(str(env, path), o).c_str());
}

JNIEXPORT void JNICALL Java_org_catetech_phosphor_u_engine_LlamaNative_unload(JNIEnv *, jclass, jlong h) {
    eng(h)->unload();
}

JNIEXPORT jstring JNICALL Java_org_catetech_phosphor_u_engine_LlamaNative_describe(JNIEnv * env, jclass, jlong h) {
    return jstr(env, eng(h)->description());
}

JNIEXPORT jboolean JNICALL Java_org_catetech_phosphor_u_engine_LlamaNative_templateThinks(JNIEnv *, jclass, jlong h) {
    return eng(h)->template_thinks();
}

JNIEXPORT void JNICALL Java_org_catetech_phosphor_u_engine_LlamaNative_stop(JNIEnv *, jclass, jlong h) {
    eng(h)->stop();
}

// roles/contents: the conversation; sink: an object with
//   void piece(String kind, String text)
// returns "stop_reason|prompt_tokens|reused|gen_tokens|prompt_s|gen_s"
JNIEXPORT jstring JNICALL Java_org_catetech_phosphor_u_engine_LlamaNative_generate(
        JNIEnv * env, jclass, jlong h, jobjectArray roles, jobjectArray contents, jfloat temp,
        jfloat top_p, jint top_k, jint max_tokens, jstring thinking, jobject sink) {
    std::vector<phosphor_u::Message> msgs;
    const jsize n = env->GetArrayLength(roles);
    for (jsize i = 0; i < n; i++) {
        auto r = (jstring) env->GetObjectArrayElement(roles, i);
        auto c = (jstring) env->GetObjectArrayElement(contents, i);
        msgs.push_back({str(env, r), str(env, c)});
        env->DeleteLocalRef(r);
        env->DeleteLocalRef(c);
    }
    phosphor_u::GenOptions o;
    o.temperature = temp;
    o.top_p = top_p;
    o.top_k = top_k;
    o.max_tokens = max_tokens;
    o.thinking = str(env, thinking);

    jclass cls = env->GetObjectClass(sink);
    jmethodID piece = env->GetMethodID(cls, "piece", "(Ljava/lang/String;Ljava/lang/String;)V");
    std::string held_thought, held_answer;
    auto send = [&](const char * kind, std::string & held, const std::string & text) {
        held += text;
        const size_t tail = partial_tail(held);
        if (held.size() == tail) return;
        std::string out = held.substr(0, held.size() - tail);
        held.erase(0, held.size() - tail);
        jstring k = env->NewStringUTF(kind);
        jstring t = jstr(env, out);
        env->CallVoidMethod(sink, piece, k, t);
        env->DeleteLocalRef(k);
        env->DeleteLocalRef(t);
        if (env->ExceptionCheck()) {  // the Kotlin side threw: stop, and let it surface
            eng(h)->stop();
        }
    };
    phosphor_u::Stats s = eng(h)->generate(msgs, o, [&](const char * kind, const std::string & t) {
        if (env->ExceptionCheck()) return;
        send(kind, std::string(kind) == "thought" ? held_thought : held_answer, t);
    });
    env->DeleteLocalRef(cls);
    char buf[160];
    snprintf(buf, sizeof(buf), "%s|%d|%d|%d|%.3f|%.3f", s.stop_reason.c_str(), s.prompt_tokens,
             s.reused_tokens, s.gen_tokens, s.prompt_s, s.gen_s);
    return env->NewStringUTF(buf);
}

}  // extern "C"
