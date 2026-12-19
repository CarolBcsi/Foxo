package com.foxo.android

import androidx.compose.ui.test.SemanticsNodeInteraction
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onFirst
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [29, 34], qualifiers = "w411dp-h891dp-xxhdpi")
class MainActivityLaunchSmokeTest {

    @get:Rule
    val composeRule = createAndroidComposeRule<MainActivity>()

    @Test
    fun launchOnboardingAndNavigateAllMainTabsWithoutCrash() {
        composeRule.waitForIdle()

        // Step 1: Welcome
        findFirstMatchingNode("欢迎使用 Foxo Android", "Welcome to Foxo Android").assertIsDisplayed()

        // Advance Step 1 -> Step 2 (Permissions)
        findFirstMatchingNode("下一步", "Next").performClick()
        composeRule.waitForIdle()
        findFirstMatchingNode("权限就绪检查", "Permissions Checklist").assertIsDisplayed()

        // Advance Step 2 -> Step 3 (Mode & Performance Tier)
        findFirstMatchingNode("下一步", "Next").performClick()
        composeRule.waitForIdle()
        findFirstMatchingNode("选择翻译模式与性能档", "Choose Translation Mode & Tier").assertIsDisplayed()

        // Finish onboarding -> HomeScreen
        findFirstMatchingNode("开始使用 Foxo", "Start Using Foxo").performClick()
        composeRule.waitForIdle()

        // Verify all 3 top tabs have real non-zero bounds and are displayed
        val homeTab = findFirstMatchingNode("主页", "Home")
        val settingsTab = findFirstMatchingNode("设置", "Settings")
        val packsTab = findFirstMatchingNode("词库", "Packs")
        homeTab.assertIsDisplayed()
        settingsTab.assertIsDisplayed()
        packsTab.assertIsDisplayed()

        val homeBounds = homeTab.fetchSemanticsNode().boundsInRoot
        val settingsBounds = settingsTab.fetchSemanticsNode().boundsInRoot
        val packsBounds = packsTab.fetchSemanticsNode().boundsInRoot
        assertTrue("Home tab width must be > 0, got $homeBounds", homeBounds.width > 1f && homeBounds.height > 1f)
        assertTrue("Settings tab width must be > 0, got $settingsBounds", settingsBounds.width > 1f && settingsBounds.height > 1f)
        assertTrue("Packs tab width must be > 0, got $packsBounds", packsBounds.width > 1f && packsBounds.height > 1f)

        // Exercise HomeScreen capture mode switching (triggers animations and AnimatedVisibility)
        findFirstMatchingNode("选区模式", "Region").performScrollTo().performClick()
        composeRule.waitForIdle()
        findFirstMatchingNode("单应用模式", "Single App").performScrollTo().performClick()
        composeRule.waitForIdle()
        findFirstMatchingNode("全屏模式", "Fullscreen").performScrollTo().performClick()
        composeRule.waitForIdle()

        // Navigate to Settings tab and exercise all 4 sub-tabs
        findFirstMatchingNode("设置", "Settings").performClick()
        composeRule.waitForIdle()
        findFirstMatchingNode("翻译源", "Translation").assertIsDisplayed()

        // Expand AI Quick Presets collapsible bar on Translation sub-tab
        findFirstMatchingNode("AI 快捷预设", "AI Quick Presets").performScrollTo().performClick()
        composeRule.waitForIdle()

        findFirstMatchingNode("性能识别", "Performance").performClick()
        composeRule.waitForIdle()
        findFirstMatchingNode("SQLite 翻译缓存", "SQLite Translation Cache").performScrollTo().assertIsDisplayed()

        findFirstMatchingNode("外观覆盖", "Appearance").performClick()
        composeRule.waitForIdle()
        findFirstMatchingNode("覆盖层样式", "Overlay Appearance").performScrollTo().assertIsDisplayed()

        // Exercise motion level switching on Appearance sub-tab
        findFirstMatchingNode("均衡", "Balanced").performScrollTo().performClick()
        composeRule.waitForIdle()
        findFirstMatchingNode("轻快", "Performance").performScrollTo().performClick()
        composeRule.waitForIdle()
        findFirstMatchingNode("舒适", "Comfort").performScrollTo().performClick()
        composeRule.waitForIdle()

        findFirstMatchingNode("悬浮通用", "Floating").performClick()
        composeRule.waitForIdle()
        findFirstMatchingNode("方形悬浮图标", "Floating Foxo Icon").performScrollTo().assertIsDisplayed()

        // Switch back to Translation sub-tab
        findFirstMatchingNode("翻译源", "Translation").performClick()
        composeRule.waitForIdle()

        // Navigate to Packs tab and exercise all 3 sub-tabs (Installed / Online / Create)
        findFirstMatchingNode("词库", "Packs").performClick()
        composeRule.waitForIdle()
        findFirstMatchingNode("已加载词库包", "Loaded Game Packs").performScrollTo().assertIsDisplayed()

        findFirstMatchingNode("在线词库", "Online Packs").performClick()
        composeRule.waitForIdle()
        findFirstMatchingNode("自定义词库源", "Custom Pack Source").performScrollTo().assertIsDisplayed()

        findFirstMatchingNode("制作词库", "Create Pack").performClick()
        composeRule.waitForIdle()
        findFirstMatchingNode("AI 制作专属词库包", "AI Game Pack Builder").performScrollTo().assertIsDisplayed()
        assertTrue(
            "Android Packs screen must not contain external AI coding tool prompts",
            composeRule.onAllNodesWithText("AI 编程工具", substring = true).fetchSemanticsNodes().isEmpty(),
        )

        // Navigate back to Home tab
        findFirstMatchingNode("主页", "Home").performClick()
        composeRule.waitForIdle()
        findFirstMatchingNode("捕获模式", "Capture Mode").performScrollTo().assertIsDisplayed()
    }

    @Test
    fun skipOnboardingReachesHomeWithoutCrash() {
        composeRule.waitForIdle()
        findFirstMatchingNode("跳过", "Skip").performClick()
        composeRule.waitForIdle()
        findFirstMatchingNode("捕获模式", "Capture Mode").performScrollTo().assertIsDisplayed()
    }

    private fun findFirstMatchingNode(vararg texts: String): SemanticsNodeInteraction {
        for (text in texts) {
            val nodes = composeRule.onAllNodesWithText(text, substring = false)
            if (nodes.fetchSemanticsNodes().isNotEmpty()) {
                return nodes.onFirst()
            }
        }
        fail("None of expected UI texts found: ${texts.joinToString(", ")}")
        throw AssertionError("Unreachable")
    }
}
