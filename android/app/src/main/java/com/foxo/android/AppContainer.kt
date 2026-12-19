package com.foxo.android

import android.content.Context
import com.foxo.android.cache.SqliteTranslateCacheBackend
import com.foxo.android.cache.TranslateCacheStore
import com.foxo.android.config.FoxoConfigStore
import com.foxo.android.pack.GamePackManager
import com.foxo.android.pack.PackBuilder
import com.foxo.android.pack.PackStore
import com.foxo.android.translation.AiTranslator
import com.foxo.android.updater.FoxoUpdater

/**
 * Process-scoped dependency container shared across MainActivity, FoxoViewModel,
 * and ScreenCaptureService so SQLite cache, config store, game packs, and HTTP-backed
 * services are instantiated once per application lifecycle.
 */
class AppContainer(context: Context) {
    private val appContext: Context = context.applicationContext ?: context

    val configStore: FoxoConfigStore by lazy(LazyThreadSafetyMode.SYNCHRONIZED) {
        FoxoConfigStore(appContext)
    }

    val cacheStore: TranslateCacheStore by lazy(LazyThreadSafetyMode.SYNCHRONIZED) {
        TranslateCacheStore(SqliteTranslateCacheBackend(appContext))
    }

    val aiTranslator: AiTranslator by lazy(LazyThreadSafetyMode.SYNCHRONIZED) {
        AiTranslator()
    }

    val updater: FoxoUpdater by lazy(LazyThreadSafetyMode.SYNCHRONIZED) {
        FoxoUpdater()
    }

    val packBuilder: PackBuilder by lazy(LazyThreadSafetyMode.SYNCHRONIZED) {
        PackBuilder()
    }

    val packStore: PackStore by lazy(LazyThreadSafetyMode.SYNCHRONIZED) {
        PackStore.fromContext(appContext)
    }

    val gamePackManager: GamePackManager by lazy(LazyThreadSafetyMode.SYNCHRONIZED) {
        GamePackManager.fromContext(appContext)
    }
}
