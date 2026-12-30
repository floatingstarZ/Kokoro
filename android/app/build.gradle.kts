plugins {
    id("com.android.application") version "9.2.1"
}

// Ship just the shared views. Networking and pairing belong to the native app.
val mobileAssets = tasks.register<Sync>("mobileAssets") {
    from("../../src/kokoro/web/mobile") {
        include("app.js", "panels.js", "style.css", "panels.css", "index.html")
        filesMatching("index.html") {
            filter { line -> line.replace("/wire.js", "/native.js").replace("<script defer src=\"/mqtt.min.js\"></script>", "") }
        }
    }
    into(layout.buildDirectory.dir("mobile"))
}

android {
    namespace = "io.kokoro.mobile"
    compileSdk = 36
    defaultConfig {
        applicationId = "io.kokoro.mobile"
        minSdk = 29
        targetSdk = 36
        versionCode = 6
        versionName = "0.18.0"
    }
    buildFeatures { buildConfig = true }
    // Explicit local build for a previously debug-signed installation. Never distribute it.
    buildTypes {
        create("personal") {
            initWith(getByName("release"))
            signingConfig = signingConfigs.getByName("debug")
            versionNameSuffix = "-personal"
        }
    }
    sourceSets["personal"].kotlin.directories.add("src/release/java")
    // The JVM binding also bundles desktop binaries. Android loads JNI from the AAR.
    packaging.resources.excludes += setOf("darwin-*/libiroh_ffi.dylib", "win32-*/iroh_ffi.dll", "linux-*/libiroh_ffi.so")
    sourceSets["main"].assets.srcDir(layout.buildDirectory.dir("mobile").get().asFile)
}

dependencies {
    implementation("com.journeyapps:zxing-android-embedded:4.3.0")
    implementation("com.google.zxing:core:3.5.4")
    implementation("computer.iroh:iroh-android:2.0.0")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.9.0")
    implementation("androidx.activity:activity:1.12.4")
    implementation("androidx.webkit:webkit:1.12.1")
    implementation("com.squareup.okhttp3:okhttp:4.12.0")
    implementation("com.github.mwiede:jsch:2.28.10")
    testImplementation("junit:junit:4.13.2")
    testImplementation("org.robolectric:robolectric:4.16.1")
}
tasks.named("preBuild") { dependsOn(mobileAssets) }
