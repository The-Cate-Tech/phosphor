# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Dennis Godowsky
#
# Phosphor U's native part: llama.cpp (MIT), fetched at a pinned commit, and the small
# engine around it. Built for the phone by Gradle (arm64-v8a), and for a computer by
# test/host-test.sh, which runs the same engine on a real model.
cmake_minimum_required(VERSION 3.22)
project(phosphor_u C CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

include(FetchContent)
# llama.cpp release b13019. LLAMA_SRC points at a checkout to build offline.
set(LLAMA_TAG b13019)
set(LLAMA_COMMIT 7f6ead10de4fdc3ddd5028db4de6d1dd3d8694b2)
if(DEFINED LLAMA_SRC)
    set(FETCHCONTENT_SOURCE_DIR_LLAMA ${LLAMA_SRC})
endif()
FetchContent_Declare(llama
    GIT_REPOSITORY https://github.com/ggml-org/llama.cpp.git
    GIT_TAG ${LLAMA_COMMIT}
    GIT_SHALLOW FALSE)

set(LLAMA_BUILD_COMMON ON CACHE BOOL "" FORCE)
set(LLAMA_BUILD_TESTS OFF CACHE BOOL "" FORCE)
set(LLAMA_BUILD_TOOLS OFF CACHE BOOL "" FORCE)
set(LLAMA_BUILD_EXAMPLES OFF CACHE BOOL "" FORCE)
set(LLAMA_BUILD_SERVER OFF CACHE BOOL "" FORCE)
set(LLAMA_BUILD_APP OFF CACHE BOOL "" FORCE)
set(LLAMA_OPENSSL OFF CACHE BOOL "" FORCE)
set(LLAMA_CURL OFF CACHE BOOL "" FORCE)
set(GGML_NATIVE OFF CACHE BOOL "" FORCE)
set(GGML_LLAMAFILE OFF CACHE BOOL "" FORCE)
set(BUILD_SHARED_LIBS OFF CACHE BOOL "" FORCE)
if(ANDROID)
    # the phone's CPU: ARM's KleidiAI kernels make quantized models much faster
    set(GGML_CPU_KLEIDIAI ON CACHE BOOL "" FORCE)
    set(GGML_OPENMP OFF CACHE BOOL "" FORCE)
    set(GGML_CPU_ARM_ARCH "armv8.2-a+dotprod+fp16" CACHE STRING "" FORCE)
endif()
FetchContent_MakeAvailable(llama)

add_library(u_engine STATIC u_engine.cpp)
target_link_libraries(u_engine PUBLIC llama-common llama)
target_include_directories(u_engine PUBLIC ${CMAKE_CURRENT_SOURCE_DIR})

if(ANDROID)
    add_library(phosphor_u SHARED jni.cpp)
    target_link_libraries(phosphor_u PRIVATE u_engine android log)
else()
    add_executable(u_host_test test/host_test.cpp)
    target_link_libraries(u_host_test PRIVATE u_engine)
endif()
