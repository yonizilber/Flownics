package com.yonizilber.flownics.domain.healthconnect

import org.junit.Assert.assertEquals
import org.junit.Test
import java.time.Instant
import java.time.LocalDate
import java.time.ZoneId

class ResolutionTest {
    private val t0 = Instant.parse("2026-12-10T08:00:00Z")

    @Test
    fun stepsRecordLengthsAreSummedUpPerApp() {
        val garmin = (0 until 4).map { StepsSpan(t0.plusSeconds(60L * it), t0.plusSeconds(60L * it + 60), 100, "garmin") }
        val other = listOf(StepsSpan(t0, t0.plusSeconds(900), 1500, "other"), StepsSpan(t0.plusSeconds(900), t0.plusSeconds(3600), 10, "other"))
        val r = Resolution.steps(garmin + other).associateBy { it.origin }
        assertEquals(4, r.getValue("garmin").items)
        assertEquals(60L, r.getValue("garmin").medianSeconds)
        assertEquals(1.0, r.getValue("garmin").shareUpTo1Min, 1e-9)
        assertEquals(400L, r.getValue("garmin").total)
        assertEquals(0.0, r.getValue("other").shareUpTo1Min, 1e-9)
        assertEquals(0.5, r.getValue("other").shareUpTo15Min, 1e-9)
    }

    @Test
    fun heartRateGapsIgnoreTheWatchBeingOff() {
        val pts = listOf(0L, 60, 120, 180, 180 + 7200, 180 + 7260).map { HeartPoint(t0.plusSeconds(it), 70, "garmin") }
        val r = Resolution.heartRate(pts).single()
        assertEquals(6, r.items)
        assertEquals(60L, r.medianSeconds)
        assertEquals(1.0, r.shareUpTo1Min, 1e-9)
    }

    @Test
    fun dailyStepsGoByLocalDay() {
        val zone = ZoneId.of("Asia/Jerusalem")
        // 23:30 local on the 10th and 00:30 local on the 11th.
        val spans = listOf(StepsSpan(Instant.parse("2026-12-10T21:30:00Z"), Instant.parse("2026-12-10T21:31:00Z"), 50, "g"),
            StepsSpan(Instant.parse("2026-12-10T22:30:00Z"), Instant.parse("2026-12-10T22:31:00Z"), 70, "g"))
        assertEquals(mapOf(LocalDate.of(2026, 12, 10) to 50L, LocalDate.of(2026, 12, 11) to 70L), Resolution.dailySteps(spans, "g", zone))
    }
}
