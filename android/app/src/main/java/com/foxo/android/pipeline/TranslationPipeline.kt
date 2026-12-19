package com.foxo.android.pipeline

import android.content.Context
import android.graphics.Bitmap
import android.os.Build
import android.os.Looper
import com.foxo.android.cache.TranslateCacheStore
import com.foxo.android.capture.FrameDiffDetector
import com.foxo.android.capture.FrameHash
import com.foxo.android.capture.MaskRect
import com.foxo.android.capture.MediaProjectionCapturer
import com.foxo.android.config.CaptureMode
import com.foxo.android.config.FoxoSettings
import com.foxo.android.config.PerformanceTier
import com.foxo.android.config.TranslationMode
import com.foxo.android.ocr.BoxColorStyle
import com.foxo.android.ocr.ColorSampler
import com.foxo.android.ocr.OcrBox
import com.foxo.android.ocr.OcrPostProcessor
import com.foxo.android.ocr.PpOcrV5Engine
import com.foxo.android.pack.GamePackManager
import com.foxo.android.translation.AiPromptBuilder
import com.foxo.android.translation.AiTranslator
import com.foxo.android.translation.CancelToken
import com.foxo.android.translation.GlossaryScanner
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.CoroutineStart
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.NonCancellable
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.async
import kotlinx.coroutines.awaitAll
import kotlinx.coroutines.cancel
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Semaphore
import kotlinx.coroutines.sync.withPermit
import kotlinx.coroutines.withContext
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.atomic.AtomicLong
import java.util.concurrent.atomic.AtomicReference
import kotlin.math.abs
import kotlin.math.max
import kotlin.math.roundToInt

interface PipelineCallbacks {
    fun onFloatingStateChanged(state: FloatingState)
    fun onOverlayItemsReady(items: List<OverlayRenderItem>, settings: FoxoSettings)
    fun onClearOverlay()
    fun onSetOverlayVisible(visible: Boolean)
    fun onSetCaptureSuppressed(suppressed: Boolean) {
        onSetOverlayVisible(!suppressed)
    }
    fun onMetricsUpdated(ttftMs: Int?, totalMs: Int?, itemCount: Int)
    fun onError(message: String)
}

class TranslationPipeline(
    private val context: Context,
    private val capturer: MediaProjectionCapturer,
    private val gamePackManager: GamePackManager,
    private val cacheStore: TranslateCacheStore,
    private val aiTranslator: AiTranslator,
    private val callbacks: PipelineCallbacks,
    initialSettings: FoxoSettings,
    private val projectionIsSingleApp: Boolean = false,
) : AutoCloseable {

    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Default)
    private val jobLock = Any()
    private var activeJob: Job? = null
    private val activeCancelToken = AtomicReference<CancelToken?>(null)
    private val sessionGeneration = AtomicLong(0L)
    private val emitSequence = AtomicLong(0L)
    private var appliedEmitSequence = 0L

    private val engineLock = Any()
    private var engineClosed = false
    private var ocrEngine: PpOcrV5Engine? = null
    private var ocrEngineThreads: Int = Int.MIN_VALUE

    @Volatile
    private var currentSettings: FoxoSettings = initialSettings.clamped()

    @Volatile
    private var userOverlayHidden: Boolean = false

    @Volatile
    private var currentFloatingState: FloatingState = FloatingState.IDLE

    @Volatile
    private var currentOverlayItems: List<OverlayRenderItem> = emptyList()

    @Volatile
    private var previousAnchoredBoxes: List<OcrBox> = emptyList()

    @Volatile
    private var lastMonitorHash: FrameHash? = null

    fun getFloatingState(): FloatingState = currentFloatingState

    fun updateSettings(settings: FoxoSettings) {
        val safe = settings.clamped()
        val prev = currentSettings
        currentSettings = safe
        if (prev.captureMode != safe.captureMode ||
            prev.regionRect != safe.regionRect ||
            prev.regionOverlayAbove != safe.regionOverlayAbove
        ) {
            lastMonitorHash = null
            previousAnchoredBoxes = emptyList()
        }
        if (safe.translationMode == TranslationMode.ONLINE && safe.ai.baseUrl.isNotBlank()) {
            aiTranslator.warmupConnection(safe.ai.baseUrl)
        }
    }

    fun setUserOverlayHidden(hidden: Boolean) {
        userOverlayHidden = hidden
    }

    fun reloadGamePacksAsync() {
        scope.launch(Dispatchers.IO) {
            try {
                gamePackManager.reload()
            } catch (_: Exception) {
            }
        }
    }

    fun onDisplayConfigChanged() {
        lastMonitorHash = null
        previousAnchoredBoxes = emptyList()
        currentOverlayItems = emptyList()
        scope.launch(Dispatchers.Main) {
            callbacks.onClearOverlay()
        }
    }

    fun triggerSinglePage() {
        cancelRunningJob()
        val job = scope.launch(start = CoroutineStart.LAZY) {
            try {
                setFloatingState(FloatingState.TRANSLATING)
                val settings = currentSettings
                val itemCount = processSingleFrame(
                    settings = settings,
                    isAutoMode = false,
                    cleanHashOut = { lastMonitorHash = it },
                )
                if (!isActive) return@launch
                if (itemCount > 0) {
                    setFloatingState(FloatingState.SINGLE_PAGE_SHOWN)
                } else {
                    currentOverlayItems = emptyList()
                    withContext(Dispatchers.Main) {
                        callbacks.onClearOverlay()
                    }
                    setFloatingState(FloatingState.IDLE)
                }
            } catch (_: CancellationException) {
            } catch (e: Exception) {
                val msg = e.message?.take(120).orEmpty().ifBlank { "Translation failed" }
                emitError(msg)
                setFloatingState(FloatingState.IDLE)
            }
        }
        synchronized(jobLock) {
            activeJob = job
        }
        job.start()
    }

    fun startAutoTranslate() {
        cancelRunningJob()
        lastMonitorHash = null
        val job = scope.launch(start = CoroutineStart.LAZY) {
            setFloatingState(FloatingState.AUTO_RUNNING)
            var staticStreak = 0
            try {
                while (isActive) {
                    val settings = currentSettings
                    val tier = settings.performanceTier
                    val mode = settings.captureMode
                    val activeIntervalMs = if (mode == CaptureMode.REGION) {
                        tier.regionIntervalMs
                    } else {
                        tier.fullscreenIntervalMs
                    }
                    val needsHide = needsAntiSelfCaptureHide(
                        mode = mode,
                        regionOverlayAbove = settings.regionOverlayAbove,
                        projectionIsSingleApp = projectionIsSingleApp,
                    )

                    val hasPrevHash = lastMonitorHash != null
                    val probeFull = capturer.captureLatestBitmap(
                        requireFresh = hasPrevHash,
                        timeoutMs = if (!hasPrevHash) 150L else 50L,
                    )
                    if (probeFull == null) {
                        if (hasPrevHash) {
                            staticStreak = (staticStreak + 1).coerceAtMost(100)
                            val sleepMs = if (staticStreak >= 2) tier.stableIntervalMs else activeIntervalMs
                            delay(sleepMs)
                        } else {
                            delay(activeIntervalMs)
                        }
                        continue
                    }

                    val cropBounds = computeCropBounds(probeFull.width, probeFull.height, settings)
                    val probeWork = cropIfNeeded(probeFull, cropBounds)
                    val probeHash = try {
                        computeWorkHash(probeWork)
                    } finally {
                        if (probeWork !== probeFull && !probeWork.isRecycled) probeWork.recycle()
                    }

                    val prevHash = lastMonitorHash
                    val exclusionMask = if (needsHide && !userOverlayHidden && currentOverlayItems.isNotEmpty()) {
                        buildOverlayExclusionMask(
                            items = currentOverlayItems,
                            cropBounds = cropBounds,
                            workWidth = cropBounds.width,
                            workHeight = cropBounds.height,
                        )
                    } else {
                        null
                    }

                    if (prevHash != null && !FrameDiffDetector.hasFrameChanged(
                            h1 = prevHash,
                            h2 = probeHash,
                            excludedMask = exclusionMask,
                        )
                    ) {
                        if (!probeFull.isRecycled) probeFull.recycle()
                        staticStreak = (staticStreak + 1).coerceAtMost(100)
                        val sleepMs = if (staticStreak >= 2) tier.stableIntervalMs else activeIntervalMs
                        delay(sleepMs)
                        continue
                    }

                    staticStreak = 0

                    val cleanFull: Bitmap? = if (needsHide && !userOverlayHidden && currentOverlayItems.isNotEmpty()) {
                        if (!probeFull.isRecycled) probeFull.recycle()
                        captureCleanFrameWithHide()
                    } else {
                        probeFull
                    }

                    if (cleanFull == null) {
                        delay(activeIntervalMs)
                        continue
                    }

                    try {
                        processCapturedBitmap(
                            fullBitmap = cleanFull,
                            settings = settings,
                            isAutoMode = true,
                            cleanHashOut = { lastMonitorHash = it },
                        )
                    } finally {
                        if (!cleanFull.isRecycled) cleanFull.recycle()
                    }

                    delay(activeIntervalMs)
                }
            } catch (_: CancellationException) {
            } catch (e: Exception) {
                val msg = e.message?.take(120).orEmpty().ifBlank { "Auto translation stopped" }
                emitError(msg)
                setFloatingState(FloatingState.IDLE)
            }
        }
        synchronized(jobLock) {
            activeJob = job
        }
        job.start()
    }

    fun stopAndClear() {
        cancelRunningJob()
        currentOverlayItems = emptyList()
        previousAnchoredBoxes = emptyList()
        lastMonitorHash = null
        currentFloatingState = FloatingState.IDLE
        scope.launch(Dispatchers.Main) {
            callbacks.onClearOverlay()
            callbacks.onFloatingStateChanged(FloatingState.IDLE)
        }
    }

    private fun cancelRunningJob() {
        sessionGeneration.incrementAndGet()
        activeCancelToken.getAndSet(null)?.cancel()
        val prev = synchronized(jobLock) {
            val j = activeJob
            activeJob = null
            j
        }
        prev?.cancel()
    }

    private suspend fun processSingleFrame(
        settings: FoxoSettings,
        isAutoMode: Boolean,
        cleanHashOut: (FrameHash) -> Unit,
    ): Int {
        val needsHide = needsAntiSelfCaptureHide(
            mode = settings.captureMode,
            regionOverlayAbove = settings.regionOverlayAbove,
            projectionIsSingleApp = projectionIsSingleApp,
        )
        val fullBitmap = if (needsHide && !userOverlayHidden && currentOverlayItems.isNotEmpty()) {
            captureCleanFrameWithHide()
        } else {
            capturer.captureLatestBitmap(requireFresh = false, timeoutMs = 180L)
        } ?: return 0

        return try {
            processCapturedBitmap(fullBitmap, settings, isAutoMode, cleanHashOut)
        } finally {
            if (!fullBitmap.isRecycled) fullBitmap.recycle()
        }
    }

    private suspend fun captureCleanFrameWithHide(): Bitmap? {
        withContext(Dispatchers.Main) {
            callbacks.onSetCaptureSuppressed(true)
        }
        return try {
            capturer.drainPendingFrames()
            delay(ANTI_SELF_CAPTURE_HIDE_DELAY_MS)
            capturer.captureLatestBitmap(requireFresh = true, timeoutMs = 180L)
        } finally {
            withContext(Dispatchers.Main + NonCancellable) {
                callbacks.onSetCaptureSuppressed(false)
            }
        }
    }

    private suspend fun processCapturedBitmap(
        fullBitmap: Bitmap,
        settings: FoxoSettings,
        isAutoMode: Boolean,
        cleanHashOut: (FrameHash) -> Unit,
    ): Int {
        val fullW = fullBitmap.width
        val fullH = fullBitmap.height
        if (fullW <= 0 || fullH <= 0) return 0
        val myGen = sessionGeneration.get()

        val cropBounds = computeCropBounds(fullW, fullH, settings)
        val workBitmap = cropIfNeeded(fullBitmap, cropBounds)
        try {
            val workW = workBitmap.width
            val workH = workBitmap.height
            val cleanHash = computeWorkHash(workBitmap)
            cleanHashOut(cleanHash)

            val engine = ensureOcrEngine(settings.performanceTier) ?: return 0
            val isRegion = settings.captureMode == CaptureMode.REGION
            val maxW = if (isRegion) {
                settings.performanceTier.ocrMaxWidthRegion
            } else {
                settings.performanceTier.ocrMaxWidthFull
            }
            val unclip = if (isRegion) 1.4f else 1.5f
            val boxThresh = if (isRegion) 0.60f else 0.55f
            val textScoreThresh = if (isRegion) 0.48f else 0.45f
            val rawBoxes = engine.detectAndRecognize(
                bitmap = workBitmap,
                maxWidth = maxW,
                unclipRatio = unclip,
                boxThresh = boxThresh,
                textScoreThresh = textScoreThresh,
                srcLang = settings.srcLang,
            )
            if (sessionGeneration.get() != myGen || !kotlin.coroutines.coroutineContext.isActive) return 0

            val processedWorkBoxes = postProcessBoxes(rawBoxes, settings)
            if (processedWorkBoxes.isEmpty()) {
                currentOverlayItems = emptyList()
                previousAnchoredBoxes = emptyList()
                withContext(Dispatchers.Main) {
                    callbacks.onClearOverlay()
                    callbacks.onMetricsUpdated(null, null, 0)
                }
                return 0
            }

            // Sample adaptive colors only when enabled and boxes exist to avoid full-screen IntArray allocation on empty frames.
            val styles: List<BoxColorStyle> = if (settings.adaptiveOverlayColor) {
                val workPixels = IntArray(workW * workH)
                workBitmap.getPixels(workPixels, 0, workW, 0, 0, workW, workH)
                processedWorkBoxes.map { box ->
                    ColorSampler.sampleBoxStyle(workPixels, workW, workH, box)
                }
            } else {
                List(processedWorkBoxes.size) { DEFAULT_DARK_STYLE }
            }

            // Map crop-local boxes to full-screen coordinates, then anchor against previous frame.
            val screenBoxesRaw = processedWorkBoxes.map { box ->
                if (cropBounds.left == 0 && cropBounds.top == 0) {
                    box
                } else {
                    box.copy(
                        x1 = box.x1 + cropBounds.left,
                        y1 = box.y1 + cropBounds.top,
                        x2 = box.x2 + cropBounds.left,
                        y2 = box.y2 + cropBounds.top,
                        anchorCx = box.anchorCx + cropBounds.left,
                    )
                }
            }
            val anchoredBoxes = anchorBoxesToPrevious(screenBoxesRaw, previousAnchoredBoxes)
            previousAnchoredBoxes = anchoredBoxes

            // Stage 1: GamePack direct replacement + SQLite/L1 cache lookup.
            val resolvedMap = ConcurrentHashMap<Int, String>()
            val cacheCandidateIndices = ArrayList<Int>()
            val cacheCandidateTexts = ArrayList<String>()

            for (i in anchoredBoxes.indices) {
                val srcText = anchoredBoxes[i].text
                val packHit = gamePackManager.lookupGlossaryExact(
                    text = srcText,
                    activePackId = settings.activeGamePack,
                    fuzzyThreshold = settings.packFuzzyThreshold,
                    allowFuzzy = true,
                    allowLeadingStrip = true,
                )
                if (packHit != null) {
                    resolvedMap[i] = packHit
                } else if (settings.enableCache) {
                    cacheCandidateIndices.add(i)
                    cacheCandidateTexts.add(srcText)
                }
            }

            val aiMissIndices = ArrayList<Int>()
            if (settings.enableCache && cacheCandidateTexts.isNotEmpty()) {
                val preferTier = if (settings.translationMode == TranslationMode.ONLINE) "ai" else ""
                val (cachedHits, missedPos) = cacheStore.getBatch(
                    texts = cacheCandidateTexts,
                    srcLang = settings.srcLang,
                    destLang = settings.destLang,
                    preferTier = preferTier,
                    gamePack = settings.activeGamePack,
                )
                for (k in cacheCandidateIndices.indices) {
                    val hit = cachedHits.getOrNull(k)
                    if (!hit.isNullOrBlank()) {
                        resolvedMap[cacheCandidateIndices[k]] = hit
                    }
                }
                for (pos in missedPos) {
                    aiMissIndices.add(cacheCandidateIndices[pos])
                }
            } else {
                for (i in anchoredBoxes.indices) {
                    if (!resolvedMap.containsKey(i)) {
                        aiMissIndices.add(i)
                    }
                }
            }

            suspend fun emitCurrentItems() {
                if (sessionGeneration.get() != myGen) return
                val seq = emitSequence.incrementAndGet()
                val built = buildRenderItems(
                    boxes = anchoredBoxes,
                    styles = styles,
                    resolvedMap = resolvedMap,
                    settings = settings,
                    cropBounds = cropBounds,
                    screenHeightPx = fullH.toFloat(),
                )
                if (sessionGeneration.get() != myGen) return
                withContext(Dispatchers.Main) {
                    if (sessionGeneration.get() != myGen) return@withContext
                    if (seq < appliedEmitSequence) return@withContext
                    appliedEmitSequence = seq
                    currentOverlayItems = built
                    if (built.isEmpty()) {
                        callbacks.onClearOverlay()
                    } else {
                        callbacks.onOverlayItemsReady(built, settings)
                    }
                }
            }

            // Show all local pack + cache hits immediately (0ms).
            if (resolvedMap.isNotEmpty() || settings.translationMode == TranslationMode.LOCAL || aiMissIndices.isEmpty()) {
                emitCurrentItems()
            }

            // LOCAL mode skips AI completely and never requires an API key.
            if (settings.translationMode == TranslationMode.LOCAL || aiMissIndices.isEmpty()) {
                withContext(Dispatchers.Main) {
                    callbacks.onMetricsUpdated(null, null, currentOverlayItems.size)
                }
                return currentOverlayItems.size
            }

            // ONLINE mode: stream AI chunks with CancelToken abort support.
            val urlNorm = settings.ai.baseUrl.trim().lowercase()
            val isLocalHost = "localhost" in urlNorm || "127.0.0.1" in urlNorm
            if (settings.ai.apiKey.isBlank() && !isLocalHost) {
                val msg = if (settings.language == "en") {
                    "Configure AI API Key in Settings or switch to Local mode"
                } else {
                    "请先在设置中填写 AI API Key，或切换为离线模式"
                }
                emitError(msg)
                withContext(Dispatchers.Main) {
                    callbacks.onMetricsUpdated(null, null, currentOverlayItems.size)
                }
                return currentOverlayItems.size
            }

            val cancelToken = CancelToken()
            activeCancelToken.getAndSet(cancelToken)?.cancel()

            val missTexts = aiMissIndices.map { anchoredBoxes[it].text }
            val staticPrompt = AiPromptBuilder.buildStaticSystemPrompt(
                srcLang = settings.srcLang,
                destLang = settings.destLang,
                isBatch = true,
            )
            val termPool = if (settings.ai.useGlossary) {
                gamePackManager.getActiveTerms(settings.activeGamePack)
            } else {
                emptyMap()
            }
            val strategy = AiPromptBuilder.resolveAiChunkStrategy(
                baseUrl = settings.ai.baseUrl,
                lastTtftMs = aiTranslator.getLastLatency().ttftMs,
                turboMode = settings.ai.turboConcurrency,
                turboChunkSize = settings.ai.turboChunkSize,
                maxConcurrency = settings.ai.maxConcurrency,
            )
            val chunks = AiPromptBuilder.planAiChunks(
                texts = missTexts,
                turboMode = strategy.turboMode,
                turboChunkSize = strategy.chunkSize,
                longTextLen = strategy.longTextLen,
            )

            val needsHide = needsAntiSelfCaptureHide(
                mode = settings.captureMode,
                regionOverlayAbove = settings.regionOverlayAbove,
                projectionIsSingleApp = projectionIsSingleApp,
            )
            val pageWatcher: Job? = if (isAutoMode) {
                scope.launch {
                    val watchInterval = max(180L, settings.performanceTier.fullscreenIntervalMs)
                    while (isActive && !cancelToken.isCancelled()) {
                        delay(watchInterval)
                        val probe = capturer.captureLatestBitmap(requireFresh = false, timeoutMs = 30L) ?: continue
                        val probeCrop = cropIfNeeded(probe, cropBounds)
                        val probeHash = try {
                            computeWorkHash(probeCrop)
                        } finally {
                            if (probeCrop !== probe && !probeCrop.isRecycled) probeCrop.recycle()
                            if (!probe.isRecycled) probe.recycle()
                        }
                        val mask = if (needsHide && !userOverlayHidden && currentOverlayItems.isNotEmpty()) {
                            buildOverlayExclusionMask(currentOverlayItems, cropBounds, workW, workH)
                        } else {
                            null
                        }
                        if (FrameDiffDetector.meanAbsoluteDiff(cleanHash, probeHash, mask) >= PAGE_SWITCH_ABORT_DIFF) {
                            cancelToken.cancel()
                            break
                        }
                    }
                }
            } else {
                null
            }

            val sem = Semaphore(strategy.maxConcurrency.coerceAtLeast(1))
            val cacheWriteOrig = ArrayList<String>()
            val cacheWriteTrans = ArrayList<String>()
            val writeLock = Any()
            var firstError = ""
            var bestTtft: Int? = null
            var maxTotal: Int? = null
            val emitDebounceLock = Any()
            var lastEmitMs = 0L

            try {
                coroutineScope {
                    val jobs = chunks.map { chunk ->
                        async(Dispatchers.IO) {
                            sem.withPermit {
                                if (cancelToken.isCancelled()) return@withPermit
                                val relevantGlossary = if (termPool.isNotEmpty()) {
                                    GlossaryScanner.getRelevantGlossary(chunk.map { it.text }, termPool)
                                } else {
                                    emptyList()
                                }
                                val res = aiTranslator.translateChunk(
                                    batch = chunk,
                                    staticSystemPrompt = staticPrompt,
                                    settings = settings,
                                    relevantGlossary = relevantGlossary,
                                    onItem = { missIdx, translated ->
                                        if (cancelToken.isCancelled()) return@translateChunk
                                        val boxIdx = aiMissIndices.getOrNull(missIdx) ?: return@translateChunk
                                        val origSrc = anchoredBoxes[boxIdx].text
                                        if (OcrPostProcessor.isUntranslatedEcho(
                                                origSrc,
                                                translated,
                                                settings.srcLang,
                                                settings.destLang,
                                            )
                                        ) {
                                            return@translateChunk
                                        }
                                        resolvedMap[boxIdx] = translated
                                        val now = System.currentTimeMillis()
                                        val shouldEmit = synchronized(emitDebounceLock) {
                                            if (now - lastEmitMs >= STREAM_EMIT_MIN_INTERVAL_MS) {
                                                lastEmitMs = now
                                                true
                                            } else {
                                                false
                                            }
                                        }
                                        if (shouldEmit) {
                                            scope.launch {
                                                if (!cancelToken.isCancelled()) {
                                                    emitCurrentItems()
                                                }
                                            }
                                        }
                                    },
                                    cancelToken = cancelToken,
                                )
                                if (cancelToken.isCancelled()) return@withPermit

                                if (res.translations.isNotEmpty()) {
                                    synchronized(writeLock) {
                                        for ((missIdx, translated) in res.translations) {
                                            val boxIdx = aiMissIndices.getOrNull(missIdx) ?: continue
                                            val origSrc = anchoredBoxes[boxIdx].text
                                            if (OcrPostProcessor.isUntranslatedEcho(
                                                    origSrc,
                                                    translated,
                                                    settings.srcLang,
                                                    settings.destLang,
                                                )
                                            ) {
                                                continue
                                            }
                                            resolvedMap[boxIdx] = translated
                                            cacheWriteOrig.add(origSrc)
                                            cacheWriteTrans.add(translated)
                                        }
                                    }
                                }
                                synchronized(writeLock) {
                                    if (firstError.isEmpty() && res.error.isNotEmpty()) {
                                        firstError = res.error
                                    }
                                    res.metrics?.let { m ->
                                        m.ttftMs?.let { t ->
                                            if (bestTtft == null || t < bestTtft!!) bestTtft = t
                                        }
                                        m.totalMs?.let { tot ->
                                            if (maxTotal == null || tot > maxTotal!!) maxTotal = tot
                                        }
                                    }
                                }
                            }
                        }
                    }
                    jobs.awaitAll()
                }
            } finally {
                pageWatcher?.cancel()
                activeCancelToken.compareAndSet(cancelToken, null)
            }

            if (cancelToken.isCancelled()) {
                return currentOverlayItems.size
            }

            if (settings.enableCache && cacheWriteOrig.isNotEmpty()) {
                cacheStore.putBatch(
                    texts = cacheWriteOrig,
                    translations = cacheWriteTrans,
                    srcLang = settings.srcLang,
                    destLang = settings.destLang,
                    tier = "ai",
                    gamePack = settings.activeGamePack,
                )
            }

            emitCurrentItems()
            if (firstError.isNotEmpty() && resolvedMap.isEmpty()) {
                emitError(firstError)
            }
            withContext(Dispatchers.Main) {
                callbacks.onMetricsUpdated(bestTtft, maxTotal, currentOverlayItems.size)
            }
            return currentOverlayItems.size
        } finally {
            if (workBitmap !== fullBitmap && !workBitmap.isRecycled) {
                workBitmap.recycle()
            }
        }
    }

    private fun postProcessBoxes(rawBoxes: List<OcrBox>, settings: FoxoSettings): List<OcrBox> {
        if (rawBoxes.isEmpty()) return emptyList()
        val mergedRows = OcrPostProcessor.mergeSameRowFragments(
            items = rawBoxes,
            isGlossaryHit = { cand ->
                gamePackManager.lookupGlossaryFast(
                    text = cand,
                    activePackId = settings.activeGamePack,
                    allowLeadingStrip = false,
                ) != null
            },
        )
        val cleaned = ArrayList<OcrBox>(mergedRows.size)
        for (box in mergedRows) {
            val fastHit = gamePackManager.lookupGlossaryFast(
                text = box.text,
                activePackId = settings.activeGamePack,
                allowLeadingStrip = false,
            ) != null
            val textClean = OcrPostProcessor.cleanOcrText(
                text = box.text,
                srcLang = settings.srcLang,
                stripLeadingGeom = false,
                fastGlossaryHit = fastHit,
            )
            if (textClean.isBlank()) continue
            if (!OcrPostProcessor.shouldTranslate(
                    text = textClean,
                    srcLang = settings.srcLang,
                    destLang = settings.destLang,
                    fastGlossaryHit = fastHit,
                )
            ) {
                continue
            }
            cleaned.add(box.copy(text = textClean))
        }
        if (cleaned.isEmpty()) return emptyList()

        val paragraphs = OcrPostProcessor.mergeLinesIntoParagraphs(cleaned)
        val finalBoxes = ArrayList<OcrBox>(paragraphs.size)
        for (p in paragraphs) {
            val stripped = OcrPostProcessor.stripLeadingGeomIcon(p.text)
            if (stripped.isBlank()) continue
            val fastHit = gamePackManager.lookupGlossaryFast(
                text = stripped,
                activePackId = settings.activeGamePack,
                allowLeadingStrip = true,
            ) != null
            if (!OcrPostProcessor.shouldTranslate(
                    text = stripped,
                    srcLang = settings.srcLang,
                    destLang = settings.destLang,
                    fastGlossaryHit = fastHit,
                )
            ) {
                continue
            }
            finalBoxes.add(p.copy(text = stripped))
        }
        return OcrPostProcessor.inferBoxAlignments(finalBoxes)
    }

    private fun buildRenderItems(
        boxes: List<OcrBox>,
        styles: List<BoxColorStyle>,
        resolvedMap: Map<Int, String>,
        settings: FoxoSettings,
        cropBounds: CropBounds,
        screenHeightPx: Float,
    ): List<OverlayRenderItem> {
        val rawItems = ArrayList<OverlayRenderItem>(resolvedMap.size)
        for (i in boxes.indices) {
            val translated = resolvedMap[i]?.trim()
            if (translated.isNullOrEmpty()) continue
            val b = boxes[i]
            if (OcrPostProcessor.isUntranslatedEcho(b.text, translated, settings.srcLang, settings.destLang)) {
                continue
            }
            if (OcrPostProcessor.isRedundantIdenticalTranslation(b.text, translated, settings.srcLang, settings.destLang)) {
                continue
            }
            val style = styles.getOrElse(i) { DEFAULT_DARK_STYLE }
            rawItems.add(
                OverlayRenderItem(
                    x1 = b.x1,
                    y1 = b.y1,
                    x2 = b.x2,
                    y2 = b.y2,
                    translatedText = translated,
                    lineHeight = b.lineHeight,
                    lineCount = b.lineCount,
                    align = b.align,
                    anchorCx = b.anchorCx,
                    style = style,
                )
            )
        }
        if (settings.captureMode == CaptureMode.REGION && settings.regionOverlayAbove && rawItems.isNotEmpty()) {
            return offsetItemsAboveRegion(
                items = rawItems,
                regionTopPx = cropBounds.top.toFloat(),
                regionBottomPx = (cropBounds.top + cropBounds.height).toFloat(),
                screenHeightPx = screenHeightPx,
            )
        }
        return rawItems
    }

    private fun ensureOcrEngine(tier: PerformanceTier): PpOcrV5Engine? {
        synchronized(engineLock) {
            if (engineClosed) return null
            val existing = ocrEngine
            if (existing != null && ocrEngineThreads == tier.maxOrtThreads) {
                return existing
            }
            try {
                existing?.close()
            } catch (_: Exception) {
            }
            ocrEngine = null
            return try {
                val created = PpOcrV5Engine.create(
                    context = context,
                    maxOrtThreads = tier.maxOrtThreads,
                    tryNnapi = true,
                )
                ocrEngine = created
                ocrEngineThreads = tier.maxOrtThreads
                created
            } catch (e: Exception) {
                val msg = if (currentSettings.language == "en") {
                    "OCR engine init failed: ${e.message.orEmpty().take(90)}"
                } else {
                    "OCR 模型初始化失败: ${e.message.orEmpty().take(90)}"
                }
                scope.launch(Dispatchers.Main) {
                    callbacks.onError(msg)
                }
                null
            }
        }
    }

    private suspend fun setFloatingState(state: FloatingState) {
        currentFloatingState = state
        withContext(Dispatchers.Main) {
            callbacks.onFloatingStateChanged(state)
        }
    }

    private suspend fun emitError(message: String) {
        withContext(Dispatchers.Main) {
            callbacks.onError(message)
        }
    }

    private fun computeWorkHash(bitmap: Bitmap): FrameHash {
        return FrameDiffDetector.computeHash(bitmap)
    }

    private data class CropBounds(
        val left: Int,
        val top: Int,
        val width: Int,
        val height: Int,
        val isCropped: Boolean,
    )

    private fun computeCropBounds(fullW: Int, fullH: Int, settings: FoxoSettings): CropBounds {
        if (settings.captureMode != CaptureMode.REGION) {
            return CropBounds(0, 0, fullW, fullH, isCropped = false)
        }
        val r = settings.regionRect.normalized()
        val x1 = (r.left * fullW).roundToInt().coerceIn(0, (fullW - 1).coerceAtLeast(0))
        val y1 = (r.top * fullH).roundToInt().coerceIn(0, (fullH - 1).coerceAtLeast(0))
        val x2 = (r.right * fullW).roundToInt().coerceIn(x1 + 1, fullW)
        val y2 = (r.bottom * fullH).roundToInt().coerceIn(y1 + 1, fullH)
        val cw = (x2 - x1).coerceAtLeast(1)
        val ch = (y2 - y1).coerceAtLeast(1)
        val cropped = x1 > 0 || y1 > 0 || cw < fullW || ch < fullH
        return CropBounds(x1, y1, cw, ch, isCropped = cropped)
    }

    private fun cropIfNeeded(fullBitmap: Bitmap, bounds: CropBounds): Bitmap {
        if (!bounds.isCropped) return fullBitmap
        return Bitmap.createBitmap(fullBitmap, bounds.left, bounds.top, bounds.width, bounds.height)
    }

    private fun buildOverlayExclusionMask(
        items: List<OverlayRenderItem>,
        cropBounds: CropBounds,
        workWidth: Int,
        workHeight: Int,
    ): BooleanArray? {
        if (items.isEmpty()) return null
        val rects = items.map { item ->
            MaskRect(
                left = item.x1 - cropBounds.left,
                top = item.y1 - cropBounds.top,
                right = item.x2 - cropBounds.left,
                bottom = item.y2 - cropBounds.top,
            )
        }
        return FrameDiffDetector.buildExclusionMask(
            frameWidth = workWidth,
            frameHeight = workHeight,
            maskedRects = rects,
            padPx = 4f,
        )
    }

    override fun close() {
        cancelRunningJob()
        scope.cancel()
        val engineToClose = synchronized(engineLock) {
            engineClosed = true
            val prev = ocrEngine
            ocrEngine = null
            prev
        }
        if (engineToClose == null) return
        val closeEngineTask = Runnable {
            try {
                engineToClose.close()
            } catch (_: Exception) {
            }
        }
        val onMain = try {
            Looper.myLooper() == Looper.getMainLooper()
        } catch (_: Exception) {
            false
        }
        if (onMain) {
            Thread(closeEngineTask, "foxo-ocr-close").apply {
                isDaemon = true
                start()
            }
        } else {
            closeEngineTask.run()
        }
    }

    companion object {
        const val ANTI_SELF_CAPTURE_HIDE_DELAY_MS: Long = 45L
        private const val STREAM_EMIT_MIN_INTERVAL_MS: Long = 80L
        private const val PAGE_SWITCH_ABORT_DIFF: Double = 12.0

        private val DEFAULT_DARK_STYLE = BoxColorStyle(
            bgRgb = 0xFF1C2230.toInt(),
            fgHex = "#F8FAFC",
            borderRgb = 0xFFFFFFFF.toInt(),
            luminance = 34.0,
        )

        fun needsAntiSelfCaptureHide(
            mode: CaptureMode,
            regionOverlayAbove: Boolean,
            sdkInt: Int = Build.VERSION.SDK_INT,
            projectionIsSingleApp: Boolean = true,
        ): Boolean {
            if (mode == CaptureMode.SINGLE_APP &&
                projectionIsSingleApp &&
                sdkInt >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE
            ) {
                return false
            }
            if (mode == CaptureMode.REGION && regionOverlayAbove) {
                return false
            }
            return true
        }

        fun offsetItemsAboveRegion(
            items: List<OverlayRenderItem>,
            regionTopPx: Float,
            regionBottomPx: Float,
            screenHeightPx: Float,
            gapPx: Float = 12f,
            marginPx: Float = 8f,
        ): List<OverlayRenderItem> {
            if (items.isEmpty()) return emptyList()
            val groupMinY = items.minOf { it.y1 }
            val groupMaxY = items.maxOf { it.y2 }
            val groupHeight = (groupMaxY - groupMinY).coerceAtLeast(1f)

            val aboveShift = (regionTopPx - gapPx) - groupMaxY
            val shiftY = when {
                groupMinY + aboveShift >= marginPx -> aboveShift
                regionBottomPx + gapPx + groupHeight <= screenHeightPx - marginPx -> {
                    (regionBottomPx + gapPx) - groupMinY
                }
                else -> marginPx - groupMinY
            }
            return items.map { item ->
                item.copy(
                    y1 = item.y1 + shiftY,
                    y2 = item.y2 + shiftY,
                )
            }
        }

        fun anchorBoxesToPrevious(
            current: List<OcrBox>,
            previous: List<OcrBox>,
        ): List<OcrBox> {
            if (current.isEmpty() || previous.isEmpty()) return current
            val prevNorms = previous.map { OcrPostProcessor.normalizeOcrText(it.text) }
            val prevDigits = previous.map { extractDigitsSignature(it.text) }
            val used = BooleanArray(previous.size)

            return current.map { cur ->
                val curNorm = OcrPostProcessor.normalizeOcrText(cur.text)
                val curDigits = extractDigitsSignature(cur.text)
                var matchedIdx = -1
                var bestDist = Float.MAX_VALUE

                for (j in previous.indices) {
                    if (used[j]) continue
                    if (prevDigits[j] != curDigits) continue
                    val prevNorm = prevNorms[j]
                    val textMatched = prevNorm == curNorm || (
                        curNorm.length >= 4 && prevNorm.length >= 4 &&
                            normalizedSimilarity(prevNorm, curNorm) >= 0.85
                        )
                    if (!textMatched) continue
                    val prev = previous[j]
                    // Prevent a narrow sub-box from stealing a much wider merged previous box.
                    if (prev.width > cur.width * 1.65f) continue
                    val dxCenter = abs(cur.cx - prev.cx)
                    val dyCenter = abs(cur.cy - prev.cy)
                    val dxLeft = abs(cur.x1 - prev.x1)
                    val dyTop = abs(cur.y1 - prev.y1)
                    val centerOk = dxCenter <= max(28f, prev.height * 1.2f) &&
                        dyCenter <= max(24f, prev.height * 1.0f)
                    val leftOk = dxLeft <= max(18f, prev.height * 0.8f) &&
                        dyTop <= max(20f, prev.height * 0.9f)
                    if (!centerOk && !leftOk) continue

                    val dist = dxCenter + dyCenter
                    if (dist < bestDist) {
                        bestDist = dist
                        matchedIdx = j
                    }
                }

                if (matchedIdx >= 0) {
                    used[matchedIdx] = true
                    val prev = previous[matchedIdx]
                    cur.copy(
                        x1 = prev.x1,
                        y1 = prev.y1,
                        x2 = prev.x2,
                        y2 = prev.y2,
                        lineHeight = prev.lineHeight,
                        lineCount = prev.lineCount,
                        align = prev.align,
                        anchorCx = prev.anchorCx,
                    )
                } else {
                    cur
                }
            }
        }

        private fun extractDigitsSignature(text: String): String {
            val sb = StringBuilder()
            for (ch in text) {
                if (ch.isDigit() || ch == '.' || ch == '%' || ch == '/' || ch == '+' || ch == '-') {
                    sb.append(ch)
                }
            }
            return sb.toString()
        }

        private fun normalizedSimilarity(a: String, b: String): Double {
            if (a == b) return 1.0
            val m = a.length
            val n = b.length
            if (m == 0 || n == 0) return 0.0
            if (abs(m - n) > max(m, n) * 0.25) return 0.0
            var prev = IntArray(n + 1) { it }
            var cur = IntArray(n + 1)
            for (i in 1..m) {
                cur[0] = i
                val ca = a[i - 1]
                for (j in 1..n) {
                    val cost = if (ca == b[j - 1]) 0 else 1
                    cur[j] = minOf(
                        prev[j] + 1,
                        cur[j - 1] + 1,
                        prev[j - 1] + cost,
                    )
                }
                val tmp = prev
                prev = cur
                cur = tmp
            }
            val dist = prev[n]
            return 1.0 - dist.toDouble() / max(m, n).toDouble()
        }
    }
}
