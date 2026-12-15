package com.foxo.android.overlay

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class FloatingLogoStateMachineTest {

    @Test
    fun singleTapFiresAfterDoubleTapWindow() {
        val sm = FloatingGestureMachine(
            touchSlopPx = 24f,
            doubleTapWindowMs = 240L,
            longPressMs = 1500L,
        )

        assertTrue(sm.onDown(100f, 100f, 0L).isEmpty())
        val upEvents = sm.onUp(102f, 101f, 80L)
        assertFalse(upEvents.any { it is FloatingGestureEvent.SingleTap })
        assertTrue(sm.hasPendingSingleTap)

        // Still inside 240ms double-tap window (80 + 240 = 320)
        assertTrue(sm.onTick(250L).isEmpty())

        // Window elapsed -> emits SingleTap once
        val tickEvents = sm.onTick(320L)
        assertTrue(tickEvents.contains(FloatingGestureEvent.SingleTap))
        assertFalse(sm.hasPendingSingleTap)
        assertTrue(sm.onTick(600L).isEmpty())
    }

    @Test
    fun doubleTapFiresImmediatelyAndSuppressesSingleTap() {
        val sm = FloatingGestureMachine(
            touchSlopPx = 24f,
            doubleTapWindowMs = 240L,
            longPressMs = 1500L,
        )

        sm.onDown(100f, 100f, 0L)
        sm.onUp(100f, 100f, 60L)
        assertTrue(sm.hasPendingSingleTap)

        // Second tap within 240ms
        assertTrue(sm.onDown(104f, 98f, 180L).isEmpty())
        val secondUp = sm.onUp(104f, 98f, 230L)
        assertTrue(secondUp.contains(FloatingGestureEvent.DoubleTap))
        assertFalse(secondUp.contains(FloatingGestureEvent.SingleTap))
        assertFalse(sm.hasPendingSingleTap)

        // Subsequent ticks must not fire a stray SingleTap
        assertTrue(sm.onTick(1000L).isEmpty())
    }

    @Test
    fun dragCancelsLongPressAndNeverTriggersTapOrAuto() {
        val sm = FloatingGestureMachine(
            touchSlopPx = 24f,
            doubleTapWindowMs = 240L,
            longPressMs = 1500L,
        )

        sm.onDown(100f, 100f, 0L)
        val midTick = sm.onTick(600L)
        assertTrue(midTick.any { it is FloatingGestureEvent.LongPressProgress && it.progress > 0.3f })

        // Move past touchSlop -> drag starts and long-press progress resets to 0
        val moveEvents = sm.onMove(140f, 105f, 650L)
        assertTrue(sm.isDragging)
        assertEquals(0f, sm.longPressProgress, 0.0001f)
        assertTrue(moveEvents.any { it is FloatingGestureEvent.LongPressProgress && it.progress == 0f })
        assertTrue(moveEvents.any { it is FloatingGestureEvent.DragStarted })

        // Holding well past 1500ms while dragging must never trigger long-press
        val lateTick = sm.onTick(2500L)
        assertFalse(lateTick.any { it is FloatingGestureEvent.LongPressTriggered })

        val upEvents = sm.onUp(200f, 120f, 2600L)
        assertTrue(upEvents.contains(FloatingGestureEvent.DragEnded))
        assertFalse(upEvents.contains(FloatingGestureEvent.SingleTap))
        assertFalse(upEvents.contains(FloatingGestureEvent.LongPressTriggered))
        assertTrue(sm.onTick(3200L).isEmpty())
    }

    @Test
    fun stationaryHoldFor1500MsTriggersAutoMode() {
        val sm = FloatingGestureMachine(
            touchSlopPx = 24f,
            doubleTapWindowMs = 240L,
            longPressMs = 1500L,
        )

        sm.onDown(100f, 100f, 1000L)
        // Small finger jitter within touchSlop does not cancel long press
        assertTrue(sm.onMove(106f, 104f, 1400L).isEmpty())
        assertFalse(sm.isDragging)

        val halfway = sm.onTick(1750L)
        val halfProgress = halfway.filterIsInstance<FloatingGestureEvent.LongPressProgress>().last()
        assertEquals(0.5f, halfProgress.progress, 0.01f)
        assertFalse(halfway.any { it is FloatingGestureEvent.LongPressTriggered })

        val triggerTick = sm.onTick(2500L)
        assertTrue(triggerTick.contains(FloatingGestureEvent.LongPressTriggered))
        assertTrue(sm.longPressFired)

        // Release after long press must not fire single tap or double tap
        val upEvents = sm.onUp(106f, 104f, 2620L)
        assertFalse(upEvents.contains(FloatingGestureEvent.SingleTap))
        assertFalse(upEvents.contains(FloatingGestureEvent.DoubleTap))
        assertTrue(sm.onTick(3100L).isEmpty())
    }

    @Test
    fun android12AlphaCapAlwaysStaysAtOrBelow80Percent() {
        val at80 = OverlayTouchPolicy.computeSafeWindowAlpha(opacityPercent = 80, maxObscuringOpacity = 0.80f)
        assertTrue("Expected <= 0.80f, got $at80", at80 <= 0.80f)
        assertEquals(0.79f, at80, 0.001f)

        val overMax = OverlayTouchPolicy.computeSafeWindowAlpha(opacityPercent = 100, maxObscuringOpacity = 0.80f)
        assertTrue("Expected <= 0.80f, got $overMax", overMax <= 0.80f)
        assertEquals(0.79f, overMax, 0.001f)

        val lowerUserOpacity = OverlayTouchPolicy.computeSafeWindowAlpha(opacityPercent = 60, maxObscuringOpacity = 0.80f)
        assertEquals(0.60f, lowerUserOpacity, 0.001f)

        val stricterOemCap = OverlayTouchPolicy.computeSafeWindowAlpha(opacityPercent = 80, maxObscuringOpacity = 0.65f)
        assertTrue("Expected < 0.65f, got $stricterOemCap", stricterOemCap < 0.65f)
        assertEquals(0.64f, stricterOemCap, 0.001f)

        val minClamped = OverlayTouchPolicy.computeSafeWindowAlpha(opacityPercent = 10, maxObscuringOpacity = 0.80f)
        assertEquals(0.30f, minClamped, 0.001f)
    }

    @Test
    fun edgeSnapChoosesNearestScreenSide() {
        assertEquals(
            24,
            FloatingGestureMachine.computeSnapTargetX(
                currentX = 200,
                viewWidth = 180,
                screenWidth = 1080,
                edgeMarginPx = 24,
            ),
        )
        assertEquals(
            876,
            FloatingGestureMachine.computeSnapTargetX(
                currentX = 620,
                viewWidth = 180,
                screenWidth = 1080,
                edgeMarginPx = 24,
            ),
        )
    }
}
