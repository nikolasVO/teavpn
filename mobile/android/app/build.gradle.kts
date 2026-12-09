import java.util.Properties
import java.security.MessageDigest
import java.security.KeyStore
import groovy.json.JsonSlurper

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.compose")
}
fun publicValue(name: String, fallback: String = ""): String =
    (providers.gradleProperty(name).orNull ?: fallback)
        .replace("\\", "\\\\").replace("\"", "\\\"").replace("\n", "")

val signing = Properties().apply {
    val f = providers.environmentVariable("TEAVPN_ANDROID_SIGNING_PROPERTIES").orNull
        ?.let { rootProject.file(it) } ?: rootProject.file("keystore.properties")
    if (f.isFile) f.inputStream().use { load(it) }
}
val officialSigningLock = JsonSlurper().parse(rootProject.file("docs/native/android-signing-lock.json")) as Map<*, *>
val officialSigningSha256 = officialSigningLock["certificate_sha256"] as String
val signingFields = listOf("storeFile", "storePassword", "keyAlias", "keyPassword")
val completeOwnerSigning = signingFields.all { !signing.getProperty(it).isNullOrBlank() }
fun configuredSigningCertificate(): String {
    check(completeOwnerSigning) { "A complete owner signing configuration is required." }
    val store = KeyStore.getInstance(signing.getProperty("storeType", "JKS"))
    rootProject.file(signing.getProperty("storeFile")).inputStream().use {
        store.load(it, signing.getProperty("storePassword").toCharArray())
    }
    val certificate = checkNotNull(store.getCertificate(signing.getProperty("keyAlias"))) {
        "The configured signing alias has no certificate."
    }
    return MessageDigest.getInstance("SHA-256").digest(certificate.encoded)
        .joinToString("") { "%02x".format(it) }
}
val phoneCoreLock = JsonSlurper().parse(rootProject.file("docs/native/libXray-artifact-lock.json")) as Map<*, *>
val phoneCoreArtifact = (phoneCoreLock["aar_file"] as? String) ?: "libXray-26.10.31.aar"
check(phoneCoreArtifact.matches(Regex("libXray-[A-Za-z0-9._-]+\\.aar"))) { "Invalid locked core artifact name" }
val phoneCoreSha256 = phoneCoreLock["aar_sha256"] as String
val enableGost = providers.gradleProperty("enableGostTransport").orNull == "true"

android {
    namespace = "app.teavpn.android"
    compileSdk = 36
    testBuildType = if (providers.gradleProperty("testOfficialRelease").orNull == "true") "release" else "debug"
    defaultConfig {
        applicationId = "app.teavpn.android"
        minSdk = 26
        targetSdk = 36
        versionCode = 10
        versionName = "0.2.8"
        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
        buildConfigField("boolean", "DEMO_MODE", "false")
        buildConfigField("boolean", "GOST_TRANSPORT", enableGost.toString())
        for (key in listOf("WEBSITE_URL", "CHECKOUT_URL", "SUPPORT_USERNAME", "PRIVACY_URL", "TERMS_URL", "API_BASE_URL", "GOOGLE_CLIENT_ID", "TELEGRAM_CLIENT_ID")) {
            buildConfigField("String", key, "\"${publicValue("TEA_$key")}\"")
        }
    }
    flavorDimensions += "distribution"
    productFlavors {
        create("website") {
            dimension = "distribution"
            buildConfigField("boolean", "ALLOW_EXTERNAL_PURCHASE", "true")
            buildConfigField("String", "DISTRIBUTION_NAME", "\"Website APK\"")
        }
        create("googlePlay") {
            dimension = "distribution"
            buildConfigField("boolean", "ALLOW_EXTERNAL_PURCHASE", "false")
            buildConfigField("String", "DISTRIBUTION_NAME", "\"Google Play\"")
        }
        create("rustore") {
            dimension = "distribution"
            buildConfigField("boolean", "ALLOW_EXTERNAL_PURCHASE", "true")
            buildConfigField("String", "DISTRIBUTION_NAME", "\"RuStore\"")
        }
    }
    signingConfigs {
        if (completeOwnerSigning) create("ownerRelease") {
            storeFile = rootProject.file(signing.getProperty("storeFile"))
            storePassword = signing.getProperty("storePassword")
            keyAlias = signing.getProperty("keyAlias")
            keyPassword = signing.getProperty("keyPassword")
            storeType = signing.getProperty("storeType", "JKS")
        }
    }
    buildTypes {
        debug { applicationIdSuffix = ".demo" }
        release {
            isMinifyEnabled = true
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
            testProguardFiles("proguard-android-test.pro")
            if (completeOwnerSigning) signingConfig = signingConfigs.getByName("ownerRelease")
        }
    }
    buildFeatures { compose = true; buildConfig = true }
    compileOptions { sourceCompatibility = JavaVersion.VERSION_17; targetCompatibility = JavaVersion.VERSION_17 }
    kotlinOptions { jvmTarget = "17" }
    packaging { resources.excludes += "/META-INF/{AL2.0,LGPL2.1}" }
    lint { abortOnError = true; checkReleaseBuilds = true }
    if (enableGost) externalNativeBuild {
        cmake {
            path = rootProject.file("../../shared/network/gost-bridge/android/CMakeLists.txt")
            version = "4.5.1"
        }
    }
    if (enableGost) ndkVersion = "27.2.12479018"
}

// Packaging a signed candidate does not publish it or claim physical-device validation.
// The legacy override remains internal QA only; official candidates require the pinned owner key.
val verifyOfficialReleaseSigning by tasks.registering {
    doLast {
        val internalQa = providers.gradleProperty("allowDemoRelease").orNull == "true"
        if (!internalQa) {
            check(providers.gradleProperty("officialReleaseCandidate").orNull == "true") {
                "Release packaging requires -PofficialReleaseCandidate=true and the pinned owner key. " +
                "Device validation and publication are separate steps."
            }
            check(officialSigningLock["application_id"] == "app.teavpn.android" &&
                configuredSigningCertificate() == officialSigningSha256) {
                "Owner signing certificate does not match the official application identity."
            }
        }
    }
}
tasks.configureEach {
    if ((name.startsWith("package") || name.startsWith("bundle")) && name.contains("Release")) {
        dependsOn(verifyOfficialReleaseSigning)
    }
}

val verifyPhoneCore by tasks.registering {
    doLast {
        val core = file("libs/$phoneCoreArtifact")
        check(core.isFile) { "Missing verified VPN core. Run scripts/fetch-phone-core.py." }
        val sha = MessageDigest.getInstance("SHA-256").digest(core.readBytes()).joinToString("") { "%02x".format(it) }
        check(sha == phoneCoreSha256) { "VPN core checksum mismatch" }
    }
}
tasks.named("preBuild") { dependsOn(verifyPhoneCore) }

dependencies {
    implementation(files("libs/$phoneCoreArtifact"))
    implementation(project(":core"))
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.10.1")
    implementation(platform("androidx.compose:compose-bom:2025.04.01"))
    implementation("androidx.activity:activity-compose:1.10.1")
    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.ui:ui-tooling-preview")
    implementation("androidx.compose.foundation:foundation")
    implementation("androidx.compose.material3:material3")
    implementation("androidx.lifecycle:lifecycle-viewmodel-compose:2.9.0")
    implementation("androidx.lifecycle:lifecycle-runtime-compose:2.9.0")
    implementation("androidx.navigation:navigation-compose:2.9.0")
    implementation("androidx.core:core-ktx:1.16.0")
    implementation("com.caverock:androidsvg-aar:1.4")
    debugImplementation("androidx.compose.ui:ui-tooling")
    debugImplementation("androidx.compose.ui:ui-test-manifest")
    testImplementation("junit:junit:4.13.2")
    testImplementation("org.json:json:20240303")
    androidTestImplementation(platform("androidx.compose:compose-bom:2025.04.01"))
    androidTestImplementation("androidx.compose.ui:ui-test-junit4")
    androidTestImplementation("androidx.test.ext:junit:1.2.1")
    androidTestImplementation("androidx.test:runner:1.6.2")
}
