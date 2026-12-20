package com.yonizilber.flownics.domain.healthconnect

import java.time.Instant
import java.time.LocalDate
import java.time.ZoneId

/** One steps record as Health Connect holds it: a span of time and the steps in it, and which app wrote it. */
data class StepsSpan(val start: Instant, val end: Instant, val count: Long, val origin: String)

/** One heart-rate reading, and which app wrote it. */
data class HeartPoint(val time: Instant, val bpm: Long, val origin: String)

/**
 * How finely one app's data is kept. For steps: how long each record is. For heart rate: how far
 * apart the readings are. [medianSeconds] is the typical one; the shares say how many are at most a
 * minute / at most 15 minutes.
 */
data class OriginResolution(
    val origin: String,
    val items: Int,
    val first: Instant,
    val last: Instant,
    val medianSeconds: Long,
    val shareUpTo1Min: Double,
    val shareUpTo15Min: Double,
    /** Steps: their sum. Heart rate: the number of readings. */
    val total: Long,
)

object Resolution {
    fun steps(spans: List<StepsSpan>): List<OriginResolution> = spans.groupBy { it.origin }.map { (origin, list) ->
        val lengths = list.map { (it.end.epochSecond - it.start.epochSecond).coerceAtLeast(0) }
        summary(origin, list.size, list.minOf { it.start }, list.maxOf { it.end }, lengths, list.sumOf { it.count })
    }.sortedByDescending { it.items }

    fun heartRate(points: List<HeartPoint>): List<OriginResolution> = points.groupBy { it.origin }.map { (origin, list) ->
        val times = list.map { it.time.epochSecond }.sorted()
        // Gaps over an hour are the watch off or not worn, not how often it measures.
        val gaps = times.zipWithNext { a, b -> b - a }.filter { it in 1..3600 }
        summary(origin, list.size, Instant.ofEpochSecond(times.first()), Instant.ofEpochSecond(times.last()), gaps, list.size.toLong())
    }.sortedByDescending { it.items }

    /** Steps per local day for one app, by where each record starts. */
    fun dailySteps(spans: List<StepsSpan>, origin: String, zone: ZoneId): Map<LocalDate, Long> =
        spans.filter { it.origin == origin }.groupBy { it.start.atZone(zone).toLocalDate() }.mapValues { (_, l) -> l.sumOf { it.count } }.toSortedMap()

    private fun summary(origin: String, items: Int, first: Instant, last: Instant, seconds: List<Long>, total: Long): OriginResolution {
        val sorted = seconds.sorted()
        val n = sorted.size.coerceAtLeast(1)
        return OriginResolution(
            origin = origin,
            items = items,
            first = first,
            last = last,
            medianSeconds = if (sorted.isEmpty()) 0 else sorted[sorted.size / 2],
            shareUpTo1Min = sorted.count { it <= 60 }.toDouble() / n,
            shareUpTo15Min = sorted.count { it <= 900 }.toDouble() / n,
            total = total,
        )
    }
}
