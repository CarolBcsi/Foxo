package com.foxo.android.config

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import androidx.compose.runtime.Immutable
import org.json.JSONObject
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

enum class CaptureMode(val wireKey: String) {
    FULLSCREEN("fullscreen"),
    REGION("region"),
    SINGLE_APP("single_app");

    companion object {
        fun fromWireKey(key: String?): CaptureMode =
            entries.firstOrNull { it.wireKey == key } ?: FULLSCREEN
    }
}

enum class TranslationMode(val wireKey: String) {
    ONLINE("online"),
    LOCAL("local");

    companion object {
        fun fromWireKey(key: String?): TranslationMode =
            entries.firstOrNull { it.wireKey == key } ?: ONLINE
    }
}

enum class PerformanceTier(
    val wireKey: String,
    val fullscreenIntervalMs: Long,
    val regionIntervalMs: Long,
    val stableIntervalMs: Long,
    val ocrMaxWidthFull: Int,
    val ocrMaxWidthRegion: Int,
    val maxOrtThreads: Int,
) {
    LOW(
        wireKey = "low",
        fullscreenIntervalMs = 700L,
        regionIntervalMs = 400L,
        stableIntervalMs = 1200L,
        ocrMaxWidthFull = 768,
        ocrMaxWidthRegion = 640,
        maxOrtThreads = 2,
    ),
    STANDARD(
        wireKey = "standard",
        fullscreenIntervalMs = 350L,
        regionIntervalMs = 200L,
        stableIntervalMs = 800L,
        ocrMaxWidthFull = 960,
        ocrMaxWidthRegion = 768,
        maxOrtThreads = 4,
    ),
    HIGH(
        wireKey = "high",
        fullscreenIntervalMs = 150L,
        regionIntervalMs = 100L,
        stableIntervalMs = 500L,
        ocrMaxWidthFull = 1280,
        ocrMaxWidthRegion = 896,
        maxOrtThreads = 0,
    );

    companion object {
        fun fromWireKey(key: String?): PerformanceTier =
            entries.firstOrNull { it.wireKey == key } ?: HIGH
    }
}

enum class MotionLevel(val wireKey: String) {
    PERFORMANCE("performance"),
    BALANCED("balanced"),
    COMFORT("comfort");

    companion object {
        fun fromWireKey(key: String?): MotionLevel =
            entries.firstOrNull { it.wireKey == key } ?: COMFORT
    }
}

data class AiPreset(
    val name: String,
    val baseUrl: String,
    val model: String,
)

val FOXO_AI_PRESETS: List<AiPreset> = listOf(
    AiPreset("百炼 Qwen-Flash", "https://dashscope.aliyuncs.com/compatible-mode/v1", "qwen-flash"),
    AiPreset("百炼 Qwen-MT", "https://dashscope.aliyuncs.com/compatible-mode/v1", "qwen-mt-flash"),
    AiPreset("DeepSeek Flash", "https://api.deepseek.com/v1", "deepseek-flash"),
    AiPreset("豆包", "https://ark.cn-beijing.volces.com/api/v3", "doubao-1-5-lite-32k"),
    AiPreset("本地 Ollama", "http://localhost:11434/v1", "qwen2.5:7b"),
    AiPreset("OpenAI", "https://api.openai.com/v1", "gpt-4o-mini"),
    AiPreset("OpenRouter", "https://openrouter.ai/api/v1", "openai/gpt-4o-mini"),
    AiPreset("OpenCode Zen", "https://opencode.ai/zen/v1", "big-pickle"),
    AiPreset("Google Gemini", "https://generativelanguage.googleapis.com/v1beta/openai", "gemini-2.5-flash"),
    AiPreset("xAI Grok", "https://api.x.ai/v1", "grok-4-fast"),
    AiPreset("OpenDesign Go", "https://amr-link.open-design.ai/v1", "deepseek-v4.1-flash-eco"),
)

@Immutable
data class RegionRect(
    val left: Float = 0.10f,
    val top: Float = 0.72f,
    val right: Float = 0.90f,
    val bottom: Float = 0.94f,
) {
    fun normalized(): RegionRect {
        val l = left.coerceIn(0f, 1f)
        val t = top.coerceIn(0f, 1f)
        val r = right.coerceIn(0f, 1f)
        val b = bottom.coerceIn(0f, 1f)
        return RegionRect(
            left = minOf(l, r),
            top = minOf(t, b),
            right = maxOf(l, r),
            bottom = maxOf(t, b),
        )
    }

    fun toJson(): JSONObject = JSONObject().apply {
        put("left", left.toDouble())
        put("top", top.toDouble())
        put("right", right.toDouble())
        put("bottom", bottom.toDouble())
    }

    companion object {
        fun fromJson(obj: JSONObject?): RegionRect {
            if (obj == null) return RegionRect()
            return RegionRect(
                left = obj.optDouble("left", 0.10).toFloat(),
                top = obj.optDouble("top", 0.72).toFloat(),
                right = obj.optDouble("right", 0.90).toFloat(),
                bottom = obj.optDouble("bottom", 0.94).toFloat(),
            ).normalized()
        }
    }
}

@Immutable
data class AiConfig(
    val baseUrl: String = "https://dashscope.aliyuncs.com/compatible-mode/v1",
    val apiKey: String = "",
    val model: String = "qwen-flash",
    val disableThinking: Boolean = true,
    val useGlossary: Boolean = true,
    val turboConcurrency: Boolean = true,
    val maxConcurrency: Int = 8,
    val turboChunkSize: Int = 6,
)

@Immutable
data class FoxoSettings(
    val language: String = "zh",
    val onboardingCompleted: Boolean = false,
    val captureMode: CaptureMode = CaptureMode.FULLSCREEN,
    val translationMode: TranslationMode = TranslationMode.ONLINE,
    val performanceTier: PerformanceTier = PerformanceTier.HIGH,
    val motionLevel: MotionLevel = MotionLevel.COMFORT,
    val ai: AiConfig = AiConfig(),
    val activeGamePack: String = "azur_promilia",
    val packFuzzyThreshold: Int = 86,
    val srcLang: String = "ja",
    val destLang: String = "zh-CN",
    val regionRect: RegionRect = RegionRect(),
    val regionOverlayAbove: Boolean = false,
    val adaptiveOverlayColor: Boolean = true,
    val showBorder: Boolean = false,
    val opacityPercent: Int = 80,
    val borderRadiusDp: Int = 4,
    val longPressMs: Long = 1500L,
    val autoDockDim: Boolean = true,
    val enableCache: Boolean = true,
    val autoCheckUpdate: Boolean = true,
    val packRepoSource: String = "",
) {
    fun clamped(): FoxoSettings = copy(
        ai = ai.copy(
            maxConcurrency = ai.maxConcurrency.coerceIn(2, 32),
            turboChunkSize = ai.turboChunkSize.coerceIn(1, 12),
        ),
        packFuzzyThreshold = packFuzzyThreshold.coerceIn(50, 100),
        opacityPercent = opacityPercent.coerceIn(30, 80),
        borderRadiusDp = borderRadiusDp.coerceIn(0, 16),
        longPressMs = longPressMs.coerceIn(600L, 3500L),
        regionRect = regionRect.normalized(),
    )

    fun toJsonString(): String {
        val safe = clamped()
        val aiJson = JSONObject().apply {
            put("base_url", safe.ai.baseUrl)
            put("api_key", safe.ai.apiKey)
            put("model", safe.ai.model)
            put("disable_thinking", safe.ai.disableThinking)
            put("use_glossary", safe.ai.useGlossary)
            put("turbo_concurrency", safe.ai.turboConcurrency)
            put("max_concurrency", safe.ai.maxConcurrency)
            put("turbo_chunk_size", safe.ai.turboChunkSize)
        }
        return JSONObject().apply {
            put("language", safe.language)
            put("onboarding_completed", safe.onboardingCompleted)
            put("capture_mode", safe.captureMode.wireKey)
            put("translation_mode", safe.translationMode.wireKey)
            put("performance_tier", safe.performanceTier.wireKey)
            put("animation_level", safe.motionLevel.wireKey)
            put("ai", aiJson)
            put("active_game_pack", safe.activeGamePack)
            put("pack_fuzzy_threshold", safe.packFuzzyThreshold)
            put("src_lang", safe.srcLang)
            put("dest_lang", safe.destLang)
            put("region_rect", safe.regionRect.toJson())
            put("region_overlay_above", safe.regionOverlayAbove)
            put("adaptive_overlay_color", safe.adaptiveOverlayColor)
            put("overlay_show_border", safe.showBorder)
            put("overlay_opacity", safe.opacityPercent)
            put("overlay_border_radius", safe.borderRadiusDp)
            put("floating_long_press_ms", safe.longPressMs)
            put("floating_auto_dock_dim", safe.autoDockDim)
            put("enable_cache", safe.enableCache)
            put("auto_check_update", safe.autoCheckUpdate)
            put("pack_repo_source", safe.packRepoSource.trim())
        }.toString()
    }

    companion object {
        fun fromJsonString(raw: String?): FoxoSettings {
            if (raw.isNullOrBlank()) return FoxoSettings()
            return try {
                val root = JSONObject(raw)
                val aiObj = root.optJSONObject("ai")
                val defaults = FoxoSettings()
                FoxoSettings(
                    language = root.optString("language", defaults.language),
                    onboardingCompleted = root.optBoolean("onboarding_completed", defaults.onboardingCompleted),
                    captureMode = CaptureMode.fromWireKey(root.optString("capture_mode", defaults.captureMode.wireKey)),
                    translationMode = TranslationMode.fromWireKey(root.optString("translation_mode", defaults.translationMode.wireKey)),
                    performanceTier = PerformanceTier.fromWireKey(root.optString("performance_tier", defaults.performanceTier.wireKey)),
                    motionLevel = MotionLevel.fromWireKey(root.optString("animation_level", defaults.motionLevel.wireKey)),
                    ai = AiConfig(
                        baseUrl = aiObj?.optString("base_url", defaults.ai.baseUrl) ?: defaults.ai.baseUrl,
                        apiKey = aiObj?.optString("api_key", defaults.ai.apiKey) ?: defaults.ai.apiKey,
                        model = aiObj?.optString("model", defaults.ai.model) ?: defaults.ai.model,
                        disableThinking = aiObj?.optBoolean("disable_thinking", defaults.ai.disableThinking) ?: defaults.ai.disableThinking,
                        useGlossary = aiObj?.optBoolean("use_glossary", defaults.ai.useGlossary) ?: defaults.ai.useGlossary,
                        turboConcurrency = aiObj?.optBoolean("turbo_concurrency", defaults.ai.turboConcurrency) ?: defaults.ai.turboConcurrency,
                        maxConcurrency = aiObj?.optInt("max_concurrency", defaults.ai.maxConcurrency) ?: defaults.ai.maxConcurrency,
                        turboChunkSize = aiObj?.optInt("turbo_chunk_size", defaults.ai.turboChunkSize) ?: defaults.ai.turboChunkSize,
                    ),
                    activeGamePack = root.optString("active_game_pack", defaults.activeGamePack),
                    packFuzzyThreshold = root.optInt("pack_fuzzy_threshold", defaults.packFuzzyThreshold),
                    srcLang = root.optString("src_lang", defaults.srcLang),
                    destLang = root.optString("dest_lang", defaults.destLang),
                    regionRect = RegionRect.fromJson(root.optJSONObject("region_rect")),
                    regionOverlayAbove = root.optBoolean("region_overlay_above", defaults.regionOverlayAbove),
                    adaptiveOverlayColor = root.optBoolean("adaptive_overlay_color", defaults.adaptiveOverlayColor),
                    showBorder = root.optBoolean("overlay_show_border", defaults.showBorder),
                    opacityPercent = root.optInt("overlay_opacity", defaults.opacityPercent),
                    borderRadiusDp = root.optInt("overlay_border_radius", defaults.borderRadiusDp),
                    longPressMs = root.optLong("floating_long_press_ms", defaults.longPressMs),
                    autoDockDim = root.optBoolean("floating_auto_dock_dim", defaults.autoDockDim),
                    enableCache = root.optBoolean("enable_cache", defaults.enableCache),
                    autoCheckUpdate = root.optBoolean("auto_check_update", defaults.autoCheckUpdate),
                    packRepoSource = root.optString("pack_repo_source", defaults.packRepoSource).trim(),
                ).clamped()
            } catch (_: Exception) {
                FoxoSettings()
            }
        }
    }
}

private object FoxoSecretCipher {
    private const val KEYSTORE_PROVIDER = "AndroidKeyStore"
    private const val KEY_ALIAS = "foxo_api_key_v1"
    private const val TRANSFORMATION = "AES/GCM/NoPadding"
    private const val GCM_TAG_BITS = 128
    private const val PREFIX = "enc_v1:"

    private fun getOrCreateKey(): SecretKey {
        val ks = KeyStore.getInstance(KEYSTORE_PROVIDER).apply { load(null) }
        val existing = ks.getKey(KEY_ALIAS, null) as? SecretKey
        if (existing != null) return existing
        val gen = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, KEYSTORE_PROVIDER)
        val spec = KeyGenParameterSpec.Builder(
            KEY_ALIAS,
            KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT,
        )
            .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
            .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
            .setKeySize(256)
            .build()
        gen.init(spec)
        return gen.generateKey()
    }

    fun encrypt(plain: String): String? {
        if (plain.isEmpty()) return ""
        return try {
            val cipher = Cipher.getInstance(TRANSFORMATION)
            cipher.init(Cipher.ENCRYPT_MODE, getOrCreateKey())
            val iv = cipher.iv
            val ct = cipher.doFinal(plain.toByteArray(Charsets.UTF_8))
            val ivB64 = Base64.encodeToString(iv, Base64.NO_WRAP)
            val ctB64 = Base64.encodeToString(ct, Base64.NO_WRAP)
            "$PREFIX$ivB64:$ctB64"
        } catch (_: Throwable) {
            null
        }
    }

    fun decrypt(stored: String?): String? {
        val raw = stored?.trim().orEmpty()
        if (!raw.startsWith(PREFIX)) return null
        val payload = raw.removePrefix(PREFIX)
        val sep = payload.indexOf(':')
        if (sep <= 0 || sep >= payload.length - 1) return null
        return try {
            val iv = Base64.decode(payload.substring(0, sep), Base64.NO_WRAP)
            val ct = Base64.decode(payload.substring(sep + 1), Base64.NO_WRAP)
            val cipher = Cipher.getInstance(TRANSFORMATION)
            cipher.init(Cipher.DECRYPT_MODE, getOrCreateKey(), GCMParameterSpec(GCM_TAG_BITS, iv))
            String(cipher.doFinal(ct), Charsets.UTF_8)
        } catch (_: Throwable) {
            null
        }
    }
}

class FoxoConfigStore(context: Context) {
    private val prefs = context.applicationContext.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)

    fun load(): FoxoSettings {
        val raw = prefs.getString(KEY_SETTINGS_JSON, null)
        val base = FoxoSettings.fromJsonString(raw)
        val encKey = prefs.getString(KEY_ENCRYPTED_API_KEY, null)
        if (!encKey.isNullOrBlank()) {
            val decrypted = FoxoSecretCipher.decrypt(encKey)
            if (decrypted != null) {
                return base.copy(ai = base.ai.copy(apiKey = decrypted)).clamped()
            }
        }
        // Migrate legacy plaintext api_key in settings_json into Android Keystore ciphertext when available.
        if (base.ai.apiKey.isNotEmpty()) {
            val migrated = FoxoSecretCipher.encrypt(base.ai.apiKey)
            if (!migrated.isNullOrEmpty()) {
                val redacted = base.copy(ai = base.ai.copy(apiKey = ""))
                prefs.edit()
                    .putString(KEY_SETTINGS_JSON, redacted.toJsonString())
                    .putString(KEY_ENCRYPTED_API_KEY, migrated)
                    .apply()
            }
        }
        return base
    }

    fun save(settings: FoxoSettings): FoxoSettings {
        val normalized = settings.clamped()
        val rawApiKey = normalized.ai.apiKey
        val editor = prefs.edit()
        if (rawApiKey.isEmpty()) {
            editor.remove(KEY_ENCRYPTED_API_KEY)
            editor.putString(KEY_SETTINGS_JSON, normalized.toJsonString())
        } else {
            val encrypted = FoxoSecretCipher.encrypt(rawApiKey)
            if (!encrypted.isNullOrEmpty()) {
                val redacted = normalized.copy(ai = normalized.ai.copy(apiKey = ""))
                editor.putString(KEY_SETTINGS_JSON, redacted.toJsonString())
                editor.putString(KEY_ENCRYPTED_API_KEY, encrypted)
            } else {
                editor.remove(KEY_ENCRYPTED_API_KEY)
                editor.putString(KEY_SETTINGS_JSON, normalized.toJsonString())
            }
        }
        editor.apply()
        return normalized
    }

    companion object {
        private const val PREFS_NAME = "foxo_settings_store"
        private const val KEY_SETTINGS_JSON = "settings_json"
        private const val KEY_ENCRYPTED_API_KEY = "ai_api_key_enc"
    }
}
