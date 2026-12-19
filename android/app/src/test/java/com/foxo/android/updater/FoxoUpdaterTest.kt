package com.foxo.android.updater

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.FileOutputStream
import java.util.zip.ZipEntry
import java.util.zip.ZipOutputStream

class FoxoUpdaterTest {

    @get:Rule
    val tempFolder = TemporaryFolder()

    @Test
    fun versionComparisonMatchesSemanticOrdering() {
        assertTrue(FoxoUpdater.isNewerVersion("0.5.1", "0.5.0"))
        assertTrue(FoxoUpdater.isNewerVersion("v1.0.0", "0.9.9"))
        assertTrue(FoxoUpdater.isNewerVersion("0.5.0", "0.5.0-beta.1"))
        assertTrue(FoxoUpdater.isNewerVersion("0.5.0-rc.2", "0.5.0-rc.1"))
        assertFalse(FoxoUpdater.isNewerVersion("v0.5.0", "0.5.0"))
        assertFalse(FoxoUpdater.isNewerVersion("0.4.9", "0.5.0"))
        assertFalse(FoxoUpdater.isNewerVersion("0.5.0-alpha.1", "0.5.0"))
    }

    @Test
    fun buildMirrorUrlAvoidsDuplicatePrefix() {
        val target = "https://github.com/miaoyu2233/Foxo/releases.atom"
        val once = FoxoUpdater.buildMirrorUrl("https://gh-proxy.com", target)
        assertEquals("https://gh-proxy.com/$target", once)
        val twice = FoxoUpdater.buildMirrorUrl("https://gh-proxy.com/", once)
        assertEquals(once, twice)
    }

    @Test
    fun selectAndroidReleaseAssetPrefersApkAndIgnoresWindowsExe() {
        val assets = listOf(
            ReleaseAsset("Foxo-Setup.exe", "https://example.com/Foxo-Setup.exe", 120_000_000L),
            ReleaseAsset("Foxo-portable.zip", "https://example.com/Foxo-portable.zip", 150_000_000L),
            ReleaseAsset("other.apk", "https://example.com/other.apk", 10_000_000L),
            ReleaseAsset("Foxo-android-arm64.apk", "https://example.com/Foxo-android-arm64.apk", 58_000_000L),
        )
        val picked = FoxoUpdater.selectAndroidReleaseAsset(assets)
        assertNotNull(picked)
        assertEquals("Foxo-android-arm64.apk", picked!!.name)

        val windowsOnly = listOf(
            ReleaseAsset("Foxo-Setup.exe", "https://example.com/Foxo-Setup.exe", 120_000_000L),
        )
        assertNull(FoxoUpdater.selectAndroidReleaseAsset(windowsOnly))
    }

    @Test
    fun parseGitHubReleaseJsonExtractsVersionNotesAndApkAsset() {
        val json = """
            {
              "tag_name": "v0.6.0",
              "name": "Foxo v0.6.0",
              "body": "Android and Windows dual release notes",
              "published_at": "2026-12-14T10:00:00Z",
              "html_url": "https://github.com/miaoyu2233/Foxo/releases/tag/v0.6.0",
              "assets": [
                {
                  "name": "Foxo-Setup.exe",
                  "browser_download_url": "https://github.com/miaoyu2233/Foxo/releases/download/v0.6.0/Foxo-Setup.exe",
                  "size": 123456789
                },
                {
                  "name": "Foxo-android-arm64.apk",
                  "browser_download_url": "https://github.com/miaoyu2233/Foxo/releases/download/v0.6.0/Foxo-android-arm64.apk",
                  "size": 60123456
                }
              ]
            }
        """.trimIndent()

        val info = FoxoUpdater.parseGitHubReleaseJson(json, currentVersion = "0.5.0")
        assertEquals(UpdateStatus.UPDATE_AVAILABLE, info.status)
        assertTrue(info.hasUpdate)
        assertEquals("0.6.0", info.latestVersion)
        assertEquals("Foxo-android-arm64.apk", info.assetName)
        assertEquals(60123456L, info.assetSize)
        assertEquals("Android and Windows dual release notes", info.releaseNotes)
    }

    @Test
    fun parseReleasesAtomXmlExtractsLatestTagNotesAndFallbackApkUrl() {
        val atom = """
            <?xml version="1.0" encoding="UTF-8"?>
            <feed xmlns="http://www.w3.org/2005/Atom">
              <entry>
                <id>tag:github.com,2008:Repository/12345/v0.6.0</id>
                <updated>2026-12-14T10:00:00Z</updated>
                <link rel="alternate" type="text/html" href="https://github.com/miaoyu2233/Foxo/releases/tag/v0.6.0"/>
                <title>Foxo v0.6.0</title>
                <content type="html">&lt;p&gt;Mirror feed release notes&lt;/p&gt;</content>
              </entry>
            </feed>
        """.trimIndent()

        val info = FoxoUpdater.parseReleasesAtomXml(
            atomXml = atom,
            currentVersion = "0.5.0",
            sourceLabel = "gh-proxy.com",
            mirrorPrefix = "https://gh-proxy.com/",
        )
        assertEquals(UpdateStatus.UPDATE_AVAILABLE, info.status)
        assertTrue(info.hasUpdate)
        assertEquals("0.6.0", info.latestVersion)
        assertEquals("Mirror feed release notes", info.releaseNotes)
        assertEquals("Foxo-android-arm64.apk", info.assetName)
        assertEquals(
            "https://github.com/miaoyu2233/Foxo/releases/download/v0.6.0/Foxo-android-arm64.apk",
            info.assetUrl,
        )
        assertEquals("https://gh-proxy.com/", info.mirrorPrefix)
    }

    @Test
    fun verifyApkZipIntegrityValidatesManifestAndRejectsCorruptFiles() {
        val validApk = tempFolder.newFile("valid.apk")
        ZipOutputStream(FileOutputStream(validApk)).use { zos ->
            zos.setLevel(0)
            zos.putNextEntry(ZipEntry("AndroidManifest.xml"))
            zos.write(ByteArray(2048) { (it * 31).toByte() })
            zos.closeEntry()
        }
        assertTrue(FoxoUpdater.verifyApkZipIntegrity(validApk))

        val corrupt = tempFolder.newFile("corrupt.apk")
        corrupt.writeText("not a zip archive")
        assertFalse(FoxoUpdater.verifyApkZipIntegrity(corrupt))
    }

    @Test
    fun sanitizeHttpUrlAndSignatureMatchingRejectUntrustedInputs() {
        assertEquals("", FoxoUpdater.sanitizeHttpUrl("intent://evil/#Intent;end"))
        assertEquals("", FoxoUpdater.sanitizeHttpUrl("file:///sdcard/evil.apk"))
        assertEquals("https://fallback.example", FoxoUpdater.sanitizeHttpUrl("javascript:alert(1)", "https://fallback.example"))
        assertEquals("https://github.com/miaoyu2233/Foxo", FoxoUpdater.sanitizeHttpUrl("https://github.com/miaoyu2233/Foxo"))

        assertTrue(FoxoUpdater.signaturesMatch(setOf("aabbcc"), setOf("aabbcc")))
        assertFalse(FoxoUpdater.signaturesMatch(setOf("aabbcc"), setOf("ddeeff")))
        assertFalse(FoxoUpdater.signaturesMatch(emptySet(), setOf("aabbcc")))
        assertFalse(FoxoUpdater.signaturesMatch(setOf("aabbcc"), emptySet()))
    }

    @Test
    fun defaultLocalReleaseNotesUsesVersionParameter() {
        val zhNotes = FoxoUpdater.defaultLocalReleaseNotes(zh = true, versionName = "v0.7.1")
        val enNotes = FoxoUpdater.defaultLocalReleaseNotes(zh = false, versionName = "0.7.1")
        assertTrue(zhNotes.startsWith("Foxo v0.7.1："))
        assertTrue(enNotes.startsWith("Foxo v0.7.1:"))
    }
}
