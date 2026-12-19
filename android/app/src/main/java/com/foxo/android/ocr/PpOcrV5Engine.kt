package com.foxo.android.ocr

import ai.onnxruntime.OnnxTensor
import ai.onnxruntime.OrtEnvironment
import ai.onnxruntime.OrtSession
import android.content.Context
import android.graphics.Bitmap
import com.foxo.android.BuildConfig
import java.io.File
import java.nio.FloatBuffer
import kotlin.math.ceil
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt

class PpOcrV5Engine private constructor(
    private val env: OrtEnvironment,
    private val detSession: OrtSession,
    private val recSession: OrtSession,
    private val ctcFilter: JaCtcFilter,
) : AutoCloseable {

    private val lock = Any()
    private var closed = false
    private val detInputName: String = detSession.inputNames.first()
    private val recInputName: String = recSession.inputNames.first()

    fun detectAndRecognize(
        bitmap: Bitmap,
        maxWidth: Int = 1280,
        unclipRatio: Float = 1.5f,
        boxThresh: Float = 0.60f,
        textScoreThresh: Float = 0.48f,
        srcLang: String = "ja",
    ): List<OcrBox> {
        if (bitmap.width <= 0 || bitmap.height <= 0) return emptyList()
        val origW = bitmap.width
        val origH = bitmap.height
        val rawBoxes = synchronized(lock) {
            if (closed) return@synchronized emptyList<OcrBox>()
            val detRects = runDetection(
                bitmap = bitmap,
                maxSideLen = maxWidth.coerceAtLeast(320),
                thresh = 0.30f,
                boxThresh = boxThresh,
                unclipRatio = unclipRatio,
            )
            if (detRects.isEmpty()) return@synchronized emptyList<OcrBox>()
            runRecognition(
                bitmap = bitmap,
                rects = detRects,
                origW = origW,
                origH = origH,
                textScoreThresh = textScoreThresh,
                srcLang = srcLang,
            )
        }
        return rawBoxes.map { OcrPostProcessor.tightenBox(it) }
    }

    private data class DetRect(
        val x1: Float,
        val y1: Float,
        val x2: Float,
        val y2: Float,
    )

    private fun runDetection(
        bitmap: Bitmap,
        maxSideLen: Int,
        thresh: Float,
        boxThresh: Float,
        unclipRatio: Float,
    ): List<DetRect> {
        val origW = bitmap.width
        val origH = bitmap.height
        val ratio = if (max(origW, origH) > maxSideLen) {
            maxSideLen.toFloat() / max(origW, origH).toFloat()
        } else {
            1.0f
        }
        val resizeH = max(32, ((origH * ratio / 32f).roundToInt() * 32))
        val resizeW = max(32, ((origW * ratio / 32f).roundToInt() * 32))
        val scaleX = origW.toFloat() / resizeW.toFloat()
        val scaleY = origH.toFloat() / resizeH.toFloat()

        val scaled = if (resizeW != origW || resizeH != origH) {
            Bitmap.createScaledBitmap(bitmap, resizeW, resizeH, true)
        } else {
            bitmap
        }
        val pixels = IntArray(resizeW * resizeH)
        try {
            scaled.getPixels(pixels, 0, resizeW, 0, 0, resizeW, resizeH)
        } finally {
            if (scaled !== bitmap && !scaled.isRecycled) scaled.recycle()
        }

        // RapidOCR DBNet uses BGR normalized with mean=[0.485, 0.456, 0.406], std=[0.229, 0.224, 0.225]
        val hw = resizeH * resizeW
        val inputBuf = FloatArray(3 * hw)
        val inv255 = 1f / 255f
        for (i in 0 until hw) {
            val argb = pixels[i]
            val r = ((argb ushr 16) and 0xFF) * inv255
            val g = ((argb ushr 8) and 0xFF) * inv255
            val b = (argb and 0xFF) * inv255
            inputBuf[i] = (b - 0.485f) / 0.229f
            inputBuf[hw + i] = (g - 0.456f) / 0.224f
            inputBuf[2 * hw + i] = (r - 0.406f) / 0.225f
        }

        val shape = longArrayOf(1L, 3L, resizeH.toLong(), resizeW.toLong())
        val probMap: FloatArray = OnnxTensor.createTensor(env, FloatBuffer.wrap(inputBuf), shape).use { tensor ->
            detSession.run(mapOf(detInputName to tensor)).use { result ->
                val outTensor = result[0] as OnnxTensor
                val fb = outTensor.floatBuffer
                val arr = FloatArray(fb.remaining())
                fb.get(arr)
                arr
            }
        }

        if (probMap.size < hw) return emptyList()
        return extractDetBoxes(
            probMap = probMap,
            w = resizeW,
            h = resizeH,
            thresh = thresh,
            boxThresh = boxThresh,
            unclipRatio = unclipRatio,
            scaleX = scaleX,
            scaleY = scaleY,
            origW = origW,
            origH = origH,
        )
    }

    private fun extractDetBoxes(
        probMap: FloatArray,
        w: Int,
        h: Int,
        thresh: Float,
        boxThresh: Float,
        unclipRatio: Float,
        scaleX: Float,
        scaleY: Float,
        origW: Int,
        origH: Int,
    ): List<DetRect> {
        val total = w * h
        val visited = BooleanArray(total)
        val queue = IntArray(total)
        val boxes = ArrayList<DetRect>()

        for (start in 0 until total) {
            if (visited[start] || probMap[start] < thresh) continue
            var head = 0
            var tail = 0
            queue[tail++] = start
            visited[start] = true

            var minX = w
            var maxX = 0
            var minY = h
            var maxY = 0
            var probSum = 0f
            var count = 0

            while (head < tail) {
                val idx = queue[head++]
                val y = idx / w
                val x = idx - y * w
                if (x < minX) minX = x
                if (x > maxX) maxX = x
                if (y < minY) minY = y
                if (y > maxY) maxY = y
                probSum += probMap[idx]
                count++

                if (x + 1 < w) {
                    val n = idx + 1
                    if (!visited[n] && probMap[n] >= thresh) {
                        visited[n] = true
                        queue[tail++] = n
                    }
                }
                if (x - 1 >= 0) {
                    val n = idx - 1
                    if (!visited[n] && probMap[n] >= thresh) {
                        visited[n] = true
                        queue[tail++] = n
                    }
                }
                if (y + 1 < h) {
                    val n = idx + w
                    if (!visited[n] && probMap[n] >= thresh) {
                        visited[n] = true
                        queue[tail++] = n
                    }
                }
                if (y - 1 >= 0) {
                    val n = idx - w
                    if (!visited[n] && probMap[n] >= thresh) {
                        visited[n] = true
                        queue[tail++] = n
                    }
                }
            }

            if (count < 6) continue
            val bw = (maxX - minX + 1).toFloat()
            val bh = (maxY - minY + 1).toFloat()
            if (min(bw, bh) < 3f) continue
            val meanScore = probSum / count.toFloat()
            if (meanScore < boxThresh) continue

            val area = bw * bh
            val perim = 2f * (bw + bh)
            val dist = if (perim > 0f) (area * unclipRatio / perim) else 0f

            val x1 = ((minX - dist) * scaleX).coerceIn(0f, (origW - 1).toFloat())
            val y1 = ((minY - dist) * scaleY).coerceIn(0f, (origH - 1).toFloat())
            val x2 = ((maxX + 1 + dist) * scaleX).coerceIn(x1 + 1f, origW.toFloat())
            val y2 = ((maxY + 1 + dist) * scaleY).coerceIn(y1 + 1f, origH.toFloat())
            if (x2 - x1 >= 4f && y2 - y1 >= 4f) {
                boxes.add(DetRect(x1, y1, x2, y2))
            }
        }
        return boxes.sortedWith(compareBy<DetRect> { it.y1 }.thenBy { it.x1 })
    }

    private fun runRecognition(
        bitmap: Bitmap,
        rects: List<DetRect>,
        origW: Int,
        origH: Int,
        textScoreThresh: Float,
        srcLang: String,
    ): List<OcrBox> {
        val imgH = 48
        val baseWh = 320f / 48f

        data class CropJob(
            val rect: DetRect,
            val crop: Bitmap,
            val whRatio: Float,
            val bucketWidth: Int,
            val batchSize: Int,
        )

        val jobs = ArrayList<CropJob>(rects.size)
        val results = ArrayList<OcrBox>()
        try {
            for (r in rects) {
                val ix1 = r.x1.toInt().coerceIn(0, origW - 1)
                val iy1 = r.y1.toInt().coerceIn(0, origH - 1)
                val cw = (r.x2.toInt() - ix1).coerceIn(1, origW - ix1)
                val ch = (r.y2.toInt() - iy1).coerceIn(1, origH - iy1)
                val crop = Bitmap.createBitmap(bitmap, ix1, iy1, cw, ch)
                val wh = cw.toFloat() / ch.toFloat()
                val reqW = ceil(imgH * max(baseWh, wh)).toInt().coerceAtMost(1536)
                val (bw, bs) = targetBucket(reqW)
                jobs.add(CropJob(r, crop, wh, bw, bs))
            }

            val grouped = jobs.groupBy { it.bucketWidth to it.batchSize }
            for ((bucketKey, bucketJobs) in grouped) {
                val (bucketW, batchSize) = bucketKey
                val sortedJobs = bucketJobs.sortedBy { it.whRatio }
                for (start in sortedJobs.indices step batchSize) {
                    val end = min(sortedJobs.size, start + batchSize)
                    val chunk = sortedJobs.subList(start, end)
                    val n = chunk.size
                    val hw = imgH * bucketW
                    val batchBuf = FloatArray(n * 3 * hw)

                    for (bIdx in chunk.indices) {
                        val job = chunk[bIdx]
                        val resizedW = ceil(imgH * job.whRatio).toInt().coerceIn(1, bucketW)
                        val resized = if (job.crop.width != resizedW || job.crop.height != imgH) {
                            Bitmap.createScaledBitmap(job.crop, resizedW, imgH, true)
                        } else {
                            job.crop
                        }
                        val cropPixels = IntArray(resizedW * imgH)
                        try {
                            resized.getPixels(cropPixels, 0, resizedW, 0, 0, resizedW, imgH)
                        } finally {
                            if (resized !== job.crop && !resized.isRecycled) resized.recycle()
                        }

                        val sampleOffset = bIdx * 3 * hw
                        val ch1Off = sampleOffset
                        val ch2Off = sampleOffset + hw
                        val ch3Off = sampleOffset + 2 * hw
                        for (y in 0 until imgH) {
                            val srcRow = y * resizedW
                            val dstRow = y * bucketW
                            for (x in 0 until resizedW) {
                                val argb = cropPixels[srcRow + x]
                                val r = (((argb ushr 16) and 0xFF) / 255f - 0.5f) / 0.5f
                                val g = (((argb ushr 8) and 0xFF) / 255f - 0.5f) / 0.5f
                                val b = ((argb and 0xFF) / 255f - 0.5f) / 0.5f
                                val dstIdx = dstRow + x
                                batchBuf[ch1Off + dstIdx] = b
                                batchBuf[ch2Off + dstIdx] = g
                                batchBuf[ch3Off + dstIdx] = r
                            }
                        }
                    }

                    val shape = longArrayOf(n.toLong(), 3L, imgH.toLong(), bucketW.toLong())
                    OnnxTensor.createTensor(env, FloatBuffer.wrap(batchBuf), shape).use { tensor ->
                        recSession.run(mapOf(recInputName to tensor)).use { out ->
                            val outTensor = out[0] as OnnxTensor
                            val outShape = outTensor.info.shape
                            if (outShape.size == 3) {
                                val timeSteps = outShape[1].toInt()
                                val numClasses = outShape[2].toInt()
                                val fb = outTensor.floatBuffer
                                val stride = timeSteps * numClasses
                                val sampleLogits = FloatArray(stride)
                                for (bIdx in chunk.indices) {
                                    fb.position(bIdx * stride)
                                    fb.get(sampleLogits, 0, stride)
                                    val decoded = ctcFilter.decodeGreedy(
                                        logits = sampleLogits,
                                        timeSteps = timeSteps,
                                        numClasses = numClasses,
                                        srcLang = srcLang,
                                    )
                                    if (decoded.text.isNotBlank() && decoded.score >= textScoreThresh) {
                                        val rect = chunk[bIdx].rect
                                        results.add(
                                            OcrBox(
                                                x1 = rect.x1,
                                                y1 = rect.y1,
                                                x2 = rect.x2,
                                                y2 = rect.y2,
                                                text = decoded.text,
                                                score = decoded.score,
                                            )
                                        )
                                    }
                                }
                            }
                        }
                    }
                }
            }
        } finally {
            for (job in jobs) {
                if (!job.crop.isRecycled) job.crop.recycle()
            }
        }
        return results.sortedWith(compareBy<OcrBox> { it.y1 }.thenBy { it.x1 })
    }

    override fun close() {
        synchronized(lock) {
            if (closed) return
            closed = true
            try {
                detSession.close()
            } catch (_: Exception) {
            }
            try {
                recSession.close()
            } catch (_: Exception) {
            }
        }
    }

    companion object {
        private val NARROW_BUCKETS = intArrayOf(320, 512, 640)
        private val WIDE_BUCKETS = intArrayOf(896, 1152, 1536)

        fun targetBucket(reqW: Int): Pair<Int, Int> {
            if (reqW <= 640) {
                val bw = NARROW_BUCKETS.firstOrNull { reqW <= it } ?: 640
                return bw to 8
            }
            val bw = WIDE_BUCKETS.firstOrNull { reqW <= it } ?: (((reqW + 255) / 256) * 256)
            return bw to 4
        }

        fun create(context: Context, maxOrtThreads: Int = 0, tryNnapi: Boolean = true): PpOcrV5Engine {
            val appCtx = context.applicationContext
            val modelsDir = File(appCtx.filesDir, "models/ocr").apply { mkdirs() }
            val detFile = ensureAssetFile(appCtx, "models/ocr/ch_PP-OCRv5_det_mobile.onnx", File(modelsDir, "ch_PP-OCRv5_det_mobile.onnx"))
            val recFile = ensureAssetFile(appCtx, "models/ocr/ch_PP-OCRv5_rec_mobile_fp16.onnx", File(modelsDir, "ch_PP-OCRv5_rec_mobile_fp16.onnx"))
            val dictText = appCtx.assets.open("models/ocr/ppocrv5_dict.txt").bufferedReader(Charsets.UTF_8).use { it.readText() }

            val env = OrtEnvironment.getEnvironment()
            val detSession = createSession(env, detFile.absolutePath, maxOrtThreads, tryNnapi)
            val recSession = createSession(env, recFile.absolutePath, maxOrtThreads, tryNnapi)
            return PpOcrV5Engine(
                env = env,
                detSession = detSession,
                recSession = recSession,
                ctcFilter = JaCtcFilter.fromRawDictText(dictText),
            )
        }

        private fun createSession(
            env: OrtEnvironment,
            modelPath: String,
            maxOrtThreads: Int,
            tryNnapi: Boolean,
        ): OrtSession {
            if (tryNnapi) {
                try {
                    configureOptions(maxOrtThreads).use { opts ->
                        opts.addNnapi()
                        return env.createSession(modelPath, opts)
                    }
                } catch (_: Exception) {
                }
            }
            return configureOptions(maxOrtThreads).use { cpuOpts ->
                env.createSession(modelPath, cpuOpts)
            }
        }

        private fun configureOptions(maxOrtThreads: Int): OrtSession.SessionOptions {
            return OrtSession.SessionOptions().apply {
                setOptimizationLevel(OrtSession.SessionOptions.OptLevel.ALL_OPT)
                if (maxOrtThreads > 0) {
                    setIntraOpNumThreads(maxOrtThreads)
                }
                setInterOpNumThreads(1)
            }
        }

        private fun ensureAssetFile(context: Context, assetPath: String, outFile: File): File {
            val expectedStamp = "${BuildConfig.VERSION_CODE}:${BuildConfig.VERSION_NAME}"
            val stampFile = File(outFile.parentFile, "${outFile.name}.stamp")
            val stampMatches = runCatching {
                stampFile.isFile && stampFile.readText(Charsets.UTF_8).trim() == expectedStamp
            }.getOrDefault(false)
            if (outFile.isFile && outFile.length() > 0L && stampMatches) return outFile
            context.assets.open(assetPath).use { input ->
                val tmp = File(outFile.parentFile, "${outFile.name}.tmp")
                tmp.outputStream().use { output -> input.copyTo(output) }
                if (!tmp.renameTo(outFile)) {
                    tmp.copyTo(outFile, overwrite = true)
                    tmp.delete()
                }
            }
            runCatching { stampFile.writeText(expectedStamp, Charsets.UTF_8) }
            return outFile
        }
    }
}
