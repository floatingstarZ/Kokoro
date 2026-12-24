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
        versionCode = 2
        versionName = "0.17.0"
    }
    sourceSets["main"].assets.srcDir(layout.buildDirectory.dir("mobile").get().asFile)
}

dependencies {
    implementation("androidx.activity:activity:1.12.4")
    implementation("androidx.webkit:webkit:1.12.1")
    implementation("com.journeyapps:zxing-android-embedded:4.3.0")
    implementation("com.google.zxing:core:3.5.4")
    implementation("com.squareup.okhttp3:okhttp:4.12.0")
    implementation("com.github.mwiede:jsch:2.28.10")
}
tasks.named("preBuild") { dependsOn(mobileAssets) }
