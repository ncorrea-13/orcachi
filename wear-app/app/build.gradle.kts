plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.plugin.compose")
}

// La configuración de red va por variables de entorno, igual que el demonio (ver .env.example).
fun env(name: String, fallback: String = ""): String = System.getenv(name) ?: fallback

fun quoted(value: String): String = "\"" + value.replace("\\", "\\\\").replace("\"", "\\\"") + "\""

android {
    namespace = "com.orcachi.orquita"

    // Compose 1.13 exige compilar contra la API 37.1 o más; targetSdk sigue en 36, el Android real del reloj.
    compileSdk {
        version = release(37) { minorApiLevel = 2 }
    }

    defaultConfig {
        applicationId = "com.orcachi.orquita"
        minSdk = 30
        targetSdk = 36
        versionCode = (findProperty("versionCode") as String? ?: "1").toInt()
        versionName = findProperty("versionName") as String? ?: "0.1.0"

        buildConfigField("String", "DEFAULT_HOSTS", quoted(env("ORCACHI_WATCH_HOSTS")))
        buildConfigField("String", "DEFAULT_PROXY", quoted(env("ORCACHI_WATCH_PROXY")))
        buildConfigField("String", "DEFAULT_TOKEN", quoted(env("ORCACHI_TOKEN")))
        buildConfigField("String", "DEFAULT_AUDIO_SOURCE", quoted(env("ORCACHI_WATCH_AUDIO_SOURCE", "mic")))
    }

    buildFeatures {
        buildConfig = true
        compose = true
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
}

dependencies {
    implementation(platform("androidx.compose:compose-bom:2026.12.00"))
    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.foundation:foundation")

    implementation("androidx.core:core-ktx:1.19.1")
    implementation("androidx.activity:activity-compose:1.13.0")
    implementation("androidx.lifecycle:lifecycle-service:2.11.1")
    implementation("androidx.lifecycle:lifecycle-runtime-compose:2.11.1")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.11.0")

    implementation("com.squareup.okhttp3:okhttp:5.5.1")
}
