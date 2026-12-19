package com.foxo.android

import android.app.Application
import android.content.Context
import android.os.Build
import android.util.Log
import com.foxo.android.cache.TranslateCacheStore
import okhttp3.ConnectionPool
import okhttp3.OkHttpClient
import java.io.File
import java.io.PrintWriter
import java.io.StringWriter
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.TimeZone
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean

object FoxoHttpClient {
    val baseClient: OkHttpClient by lazy {
        OkHttpClient.Builder()
            .connectTimeout(10, TimeUnit.SECONDS)
            .readTimeout(25, TimeUnit.SECONDS)
            .writeTimeout(15, TimeUnit.SECONDS)
            .connectionPool(ConnectionPool(16, 60, TimeUnit.SECONDS))
            .build()
    }
}

object FoxoCrashHandler {
    private const val TAG = "FoxoCrash"
    private const val CRASH_FILE_NAME = "last_crash.txt"
    private const val MAX_REPORT_CHARS = 12_000

    private val installed = AtomicBoolean(false)

    fun install(context: Context) {
        if (!installed.compareAndSet(false, true)) return
        val appCtx = context.applicationContext ?: context
        val previous = Thread.getDefaultUncaughtExceptionHandler()
        Thread.setDefaultUncaughtExceptionHandler { thread, throwable ->
            try {
                val report = formatCrashReport(
                    threadName = thread.name,
                    throwable = throwable,
                    sdkInt = Build.VERSION.SDK_INT,
                    abis = Build.SUPPORTED_ABIS?.toList().orEmpty(),
                    deviceInfo = "${Build.MANUFACTURER} ${Build.MODEL} (${Build.BRAND})",
                )
                Log.e(TAG, report)
                crashFile(appCtx).writeText(report, Charsets.UTF_8)
            } catch (_: Throwable) {
            } finally {
                previous?.uncaughtException(thread, throwable)
            }
        }
    }

    fun formatCrashReport(
        threadName: String,
        throwable: Throwable,
        sdkInt: Int,
        abis: List<String>,
        deviceInfo: String,
        timestampMs: Long = System.currentTimeMillis(),
    ): String {
        val fmt = SimpleDateFormat("yyyy-MM-dd HH:mm:ss 'UTC'", Locale.US).apply {
            timeZone = TimeZone.getTimeZone("UTC")
        }
        val sw = StringWriter()
        PrintWriter(sw).use { pw ->
            throwable.printStackTrace(pw)
        }
        val body = buildString {
            appendLine("Time: ${fmt.format(Date(timestampMs))} ($timestampMs)")
            appendLine("SDK: $sdkInt")
            appendLine("ABIs: ${if (abis.isEmpty()) "unknown" else abis.joinToString(", ")}")
            appendLine("Device: ${deviceInfo.ifBlank { "unknown" }}")
            appendLine("Thread: ${threadName.ifBlank { "unknown" }}")
            appendLine()
            append(sw.toString())
        }
        return if (body.length > MAX_REPORT_CHARS) {
            body.take(MAX_REPORT_CHARS) + "\n...(truncated)"
        } else {
            body
        }
    }

    fun readLastCrash(context: Context): String? {
        return try {
            val file = crashFile(context.applicationContext ?: context)
            if (!file.isFile) return null
            file.readText(Charsets.UTF_8).trim().takeIf { it.isNotEmpty() }
        } catch (_: Throwable) {
            null
        }
    }

    fun clearLastCrash(context: Context) {
        try {
            crashFile(context.applicationContext ?: context).delete()
        } catch (_: Throwable) {
        }
    }

    private fun crashFile(context: Context): File = File(context.filesDir, CRASH_FILE_NAME)
}

class FoxoApplication : Application() {
    val container: AppContainer by lazy(LazyThreadSafetyMode.SYNCHRONIZED) {
        AppContainer(this)
    }

    override fun onCreate() {
        super.onCreate()
        FoxoCrashHandler.install(this)
    }

    companion object {
        private val containerLock = Any()

        @Volatile
        private var fallbackContainer: Pair<Context, AppContainer>? = null

        fun appContainer(context: Context): AppContainer {
            val appCtx = context.applicationContext ?: context
            if (appCtx is FoxoApplication) return appCtx.container
            val cached = fallbackContainer
            if (cached != null && cached.first === appCtx) return cached.second
            return synchronized(containerLock) {
                val cur = fallbackContainer
                if (cur != null && cur.first === appCtx) {
                    cur.second
                } else {
                    AppContainer(appCtx).also { fallbackContainer = appCtx to it }
                }
            }
        }

        fun sharedCacheStore(context: Context): TranslateCacheStore =
            appContainer(context).cacheStore
    }
}
