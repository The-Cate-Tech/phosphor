// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Dennis Godowsky
import java.util.Properties

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.compose")
    id("org.jetbrains.kotlin.plugin.serialization")
}

// the same release key as Phosphor Link (android/README.md): keystore.properties here,
// or the release build's secrets on GitHub
val signing = Properties().apply {
    val f = rootProject.file("keystore.properties")
    if (f.exists()) f.inputStream().use { load(it) }
    System.getenv("PHOSPHOR_KEYSTORE")?.let { setProperty("storeFile", it) }
    System.getenv("PHOSPHOR_KEYSTORE_PASSWORD")?.let { setProperty("storePassword", it) }
    System.getenv("PHOSPHOR_KEY_ALIAS")?.let { setProperty("keyAlias", it) }
    System.getenv("PHOSPHOR_KEY_PASSWORD")?.let { setProperty("keyPassword", it) }
}

android {
    namespace = "org.catetech.phosphor.u"
    compileSdk = 35
    ndkVersion = "27.2.12479018"

    defaultConfig {
        applicationId = "org.catetech.phosphor.u"
        minSdk = 31
        targetSdk = 35
        versionCode = 1805
        versionName = "0.18.5"  // released with Phosphor, same number
        ndk { abiFilters += "arm64-v8a" }  // phones; the voice and engines ship arm64 only
        externalNativeBuild {
            cmake {
                arguments += listOf("-DCMAKE_BUILD_TYPE=Release", "-DANDROID_STL=c++_shared")
                System.getenv("LLAMA_SRC")?.let { arguments += "-DLLAMA_SRC=$it" }
            }
        }
    }
    externalNativeBuild {
        cmake {
            path = file("src/main/cpp/CMakeLists.txt")
            version = "3.22.1"
        }
    }

    signingConfigs {
        if (signing.getProperty("storeFile") != null) {
            create("release") {
                storeFile = file(signing.getProperty("storeFile"))
                storePassword = signing.getProperty("storePassword")
                keyAlias = signing.getProperty("keyAlias")
                keyPassword = signing.getProperty("keyPassword")
            }
        }
    }
    buildTypes {
        release {
            isMinifyEnabled = false  // LiteRT-LM and sherpa-onnx reach their classes by name
            signingConfigs.findByName("release")?.let { signingConfig = it }
        }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    buildFeatures {
        compose = true
        buildConfig = true  // the version on the About line
    }
    dependenciesInfo {
        includeInApk = false
        includeInBundle = false
    }
    packaging {
        resources.excludes += "/META-INF/{AL2.0,LGPL2.1}"
        jniLibs.useLegacyPackaging = false  // the models are mapped straight from the APK
    }
    androidResources { noCompress += listOf("onnx", "bin", "txt") }
}

dependencies {
    val composeBom = platform("androidx.compose:compose-bom:2024.12.01")
    implementation(composeBom)
    implementation("androidx.compose.material3:material3")
    implementation("androidx.compose.ui:ui")
    implementation("androidx.activity:activity-compose:1.9.3")
    implementation("androidx.lifecycle:lifecycle-viewmodel-compose:2.8.7")
    implementation("androidx.lifecycle:lifecycle-runtime-compose:2.8.7")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.9.0")
    implementation("org.jetbrains.kotlinx:kotlinx-serialization-json:1.7.3")
    // the second engine: Google's LiteRT-LM (Apache-2.0), .litertlm models on CPU or GPU
    implementation("com.google.ai.edge.litertlm:litertlm-android:0.16.1")
    // Whisper and Kokoro on the phone: sherpa-onnx (Apache-2.0), fetched by
    // scripts/fetch-u-parts.sh
    implementation(files("libs/sherpa-onnx-1.13.8.aar"))

    testImplementation("junit:junit:4.13.2")
}

kotlin {
    compilerOptions { jvmTarget.set(org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17) }
}
