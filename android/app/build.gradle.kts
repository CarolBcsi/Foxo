import java.io.File
import java.util.Properties

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.compose")
}

val repoRoot: File = rootProject.projectDir.parentFile

fun readFoxoVersion(): String {
    val initFile = repoRoot.resolve("foxo/__init__.py")
    if (!initFile.isFile) return "0.6.0"
    val content = initFile.readText(Charsets.UTF_8)
    val match = Regex("""__version__\s*=\s*['"]([^'"]+)['"]""").find(content)
    return match?.groupValues?.getOrNull(1)?.trim()?.takeIf { it.isNotEmpty() } ?: "0.6.0"
}

fun computeVersionCode(version: String): Int {
    val parts = version.substringBefore('-').split('.')
    val major = parts.getOrNull(0)?.toIntOrNull() ?: 0
    val minor = parts.getOrNull(1)?.toIntOrNull() ?: 5
    val patch = parts.getOrNull(2)?.toIntOrNull() ?: 0
    return major * 10000 + minor * 100 + patch
}

val foxoVersionName = readFoxoVersion()
val foxoVersionCode = computeVersionCode(foxoVersionName)

val keystoreProps = Properties().apply {
    val propFile = rootProject.file("keystore.properties")
    if (propFile.isFile) {
        propFile.inputStream().use { load(it) }
    }
}

fun signingProp(propKey: String, envKey: String): String? {
    return keystoreProps.getProperty(propKey)?.takeIf { it.isNotBlank() }
        ?: System.getenv(envKey)?.takeIf { it.isNotBlank() }
}

val releaseKeystorePath = signingProp("storeFile", "FOXO_KEYSTORE_PATH")
val releaseKeystoreFile = releaseKeystorePath?.let { path ->
    val f = File(path)
    if (f.isAbsolute) f else rootProject.file(path)
}?.takeIf { it.isFile }

val releaseAbiFilters: List<String> = (project.findProperty("foxoReleaseAbis")?.toString() ?: "arm64-v8a")
    .split(',')
    .map { it.trim() }
    .filter { it.isNotEmpty() }
    .ifEmpty { listOf("arm64-v8a") }

android {
    namespace = "com.foxo.android"
    compileSdk = 35

    defaultConfig {
        applicationId = "com.foxo.android"
        minSdk = 29
        targetSdk = 35
        versionCode = foxoVersionCode
        versionName = foxoVersionName

        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
    }

    signingConfigs {
        if (releaseKeystoreFile != null) {
            create("release") {
                storeFile = releaseKeystoreFile
                storePassword = signingProp("storePassword", "FOXO_KEYSTORE_PASSWORD") ?: ""
                keyAlias = signingProp("keyAlias", "FOXO_KEY_ALIAS") ?: ""
                keyPassword = signingProp("keyPassword", "FOXO_KEY_PASSWORD") ?: ""
            }
        }
    }

    buildTypes {
        release {
            ndk {
                abiFilters += releaseAbiFilters
            }
            isMinifyEnabled = true
            isShrinkResources = true
            proguardFiles(
                getDefaultProguardFile("proguard-android-optimize.txt"),
                "proguard-rules.pro"
            )
            if (releaseKeystoreFile != null) {
                signingConfig = signingConfigs.getByName("release")
            }
        }
        debug {
            applicationIdSuffix = ".debug"
            ndk {
                abiFilters += listOf("arm64-v8a", "armeabi-v7a", "x86_64", "x86")
            }
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    kotlinOptions {
        jvmTarget = "17"
    }

    buildFeatures {
        compose = true
        buildConfig = true
    }

    androidResources {
        noCompress += listOf("onnx", "txt")
    }

    packaging {
        jniLibs {
            useLegacyPackaging = true
        }
        resources {
            excludes += setOf(
                "META-INF/LICENSE*",
                "META-INF/NOTICE*",
                "META-INF/*.kotlin_module"
            )
        }
    }

    testOptions {
        unitTests.isReturnDefaultValues = true
        unitTests.isIncludeAndroidResources = true
    }
}

abstract class SyncSharedFoxoAssetsTask : DefaultTask() {
    @get:InputFile
    @get:Optional
    @get:PathSensitive(PathSensitivity.NONE)
    abstract val gameDictFile: RegularFileProperty

    @get:InputDirectory
    @get:Optional
    @get:PathSensitive(PathSensitivity.RELATIVE)
    abstract val packsDir: DirectoryProperty

    @get:InputDirectory
    @get:Optional
    @get:PathSensitive(PathSensitivity.RELATIVE)
    abstract val modelsOcrDir: DirectoryProperty

    @get:InputFile
    @get:Optional
    @get:PathSensitive(PathSensitivity.NONE)
    abstract val licenseFile: RegularFileProperty

    @get:InputFile
    @get:Optional
    @get:PathSensitive(PathSensitivity.NONE)
    abstract val noticeFile: RegularFileProperty

    @get:Input
    abstract val modelsDirPath: Property<String>

    @get:Input
    abstract val allowMissingModels: Property<Boolean>

    @get:OutputDirectory
    abstract val outputDir: DirectoryProperty

    @TaskAction
    fun sync() {
        val outDir = outputDir.get().asFile
        if (outDir.exists()) {
            outDir.deleteRecursively()
        }
        outDir.mkdirs()

        val outDataDir = outDir.resolve("data").apply { mkdirs() }
        val gameDict = gameDictFile.orNull?.asFile
        if (gameDict != null && gameDict.isFile) {
            gameDict.copyTo(outDataDir.resolve("game_dict.json"), overwrite = true)
        }

        val packsSrc = packsDir.orNull?.asFile
        if (packsSrc != null && packsSrc.isDirectory) {
            val packsDst = outDataDir.resolve("packs").apply { mkdirs() }
            packsSrc.listFiles { f -> f.isFile && f.extension.equals("json", ignoreCase = true) }
                ?.forEach { jsonFile ->
                    jsonFile.copyTo(packsDst.resolve(jsonFile.name), overwrite = true)
                }
        }

        val legalDst = outDir.resolve("legal").apply { mkdirs() }
        val lic = licenseFile.orNull?.asFile
        if (lic != null && lic.isFile) {
            lic.copyTo(legalDst.resolve("LICENSE"), overwrite = true)
        }
        val not = noticeFile.orNull?.asFile
        if (not != null && not.isFile) {
            not.copyTo(legalDst.resolve("NOTICE"), overwrite = true)
        }

        val requiredModels = listOf(
            "ch_PP-OCRv5_det_mobile.onnx",
            "ch_PP-OCRv5_rec_mobile_fp16.onnx",
            "ppocrv5_dict.txt"
        )
        val outModelsDir = outDir.resolve("models/ocr").apply { mkdirs() }
        val srcModelsDir = modelsOcrDir.orNull?.asFile
        val missing = mutableListOf<String>()
        for (name in requiredModels) {
            val src = srcModelsDir?.resolve(name)
            if (src != null && src.isFile && src.length() > 0L) {
                src.copyTo(outModelsDir.resolve(name), overwrite = true)
            } else {
                missing.add(name)
            }
        }

        if (missing.isNotEmpty() && !allowMissingModels.get()) {
            throw GradleException(
                "Missing shared OCR model file(s) in ${modelsDirPath.get()}: ${missing.joinToString(", ")}. " +
                    "Place PP-OCRv5 models in models/ocr/ or pass -PfoxoAllowMissingModels=true / FOXO_ALLOW_MISSING_OCR_MODEL=1."
            )
        }
    }
}

val allowMissingSharedModels = (project.findProperty("foxoAllowMissingModels")?.toString() == "true") ||
    (System.getenv("FOXO_ALLOW_MISSING_OCR_MODEL") == "1")

androidComponents {
    onVariants { variant ->
        val capName = variant.name.replaceFirstChar { it.uppercaseChar() }
        val syncTask = tasks.register<SyncSharedFoxoAssetsTask>("syncSharedFoxoAssets$capName") {
            group = "foxo"
            description = "Sync shared data JSONs, legal files, and PP-OCRv5 models for ${variant.name}."

            val gameDict = repoRoot.resolve("data/game_dict.json")
            if (gameDict.isFile) {
                gameDictFile.set(gameDict)
            }
            val packs = repoRoot.resolve("data/packs")
            if (packs.isDirectory) {
                packsDir.set(packs)
            }
            val modelsDir = repoRoot.resolve("models/ocr")
            if (modelsDir.isDirectory) {
                modelsOcrDir.set(modelsDir)
            }
            val lic = repoRoot.resolve("LICENSE")
            if (lic.isFile) {
                licenseFile.set(lic)
            }
            val not = repoRoot.resolve("NOTICE")
            if (not.isFile) {
                noticeFile.set(not)
            }
            modelsDirPath.set(modelsDir.absolutePath)
            allowMissingModels.set(allowMissingSharedModels)
        }
        variant.sources.assets?.addGeneratedSourceDirectory(
            syncTask,
            SyncSharedFoxoAssetsTask::outputDir
        )
    }
}

dependencies {
    val composeBom = platform("androidx.compose:compose-bom:2024.12.01")
    implementation(composeBom)
    androidTestImplementation(composeBom)
    testImplementation(composeBom)

    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.ui:ui-graphics")
    implementation("androidx.compose.ui:ui-tooling-preview")
    implementation("androidx.compose.foundation:foundation")
    implementation("androidx.compose.animation:animation")
    implementation("androidx.compose.material3:material3")

    implementation("androidx.core:core-ktx:1.15.0")
    implementation("androidx.activity:activity-compose:1.9.3")
    implementation("androidx.lifecycle:lifecycle-runtime-ktx:2.8.7")
    implementation("androidx.lifecycle:lifecycle-viewmodel-compose:2.8.7")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.9.0")
    implementation("com.squareup.okhttp3:okhttp:4.12.0")
    implementation("com.microsoft.onnxruntime:onnxruntime-android:1.20.0")

    testImplementation("junit:junit:4.13.2")
    testImplementation("org.json:json:20240303")
    testImplementation("org.jetbrains.kotlinx:kotlinx-coroutines-test:1.9.0")
    testImplementation("org.robolectric:robolectric:4.14.1")
    testImplementation("androidx.compose.ui:ui-test-junit4")

    debugImplementation("androidx.compose.ui:ui-tooling")
    debugImplementation("androidx.compose.ui:ui-test-manifest")
}
