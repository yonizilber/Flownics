package com.yonizilber.flownics.tools

import com.yonizilber.flownics.domain.fit.FitActivity
import com.yonizilber.flownics.domain.fit.FitDecoder
import com.yonizilber.flownics.domain.fit.HeartZones
import com.yonizilber.flownics.domain.model.ActivityType
import com.yonizilber.flownics.domain.run.RunAnalysis
import com.yonizilber.flownics.domain.wellness.GarminEndpoint
import com.yonizilber.flownics.domain.wellness.RawAnswer
import com.yonizilber.flownics.domain.wellness.WellnessDay
import com.yonizilber.flownics.domain.wellness.WellnessParser
import kotlinx.serialization.json.Json
import org.junit.Assume.assumeTrue
import org.junit.Test
import java.io.ByteArrayInputStream
import java.io.File
import java.time.LocalDate
import java.util.zip.ZipInputStream

/**
 * Not a test: the training data for the run model, made by the app's own code (so the PC and the
 * phone compute every input the same way). Runs only when FLOWNICS_DATA points at the data folder
 * (outside the repo); otherwise skipped. Reads every FIT (phone copies and the Garmin export, .zip
 * included; the same recording once, by its id) and every raw Garmin all-day answer. Writes to
 * <data>/dataset/:
 *   activities.csv   one row per recording, all kinds: time, type, totals, Edwards TRIMP (the app's zones)
 *   run_bins.csv     every run in 5-s steps, as the app's run detail gives them (moving steps only)
 *   wellness.jsonl   each day as the app builds it from all saved answers
 *   unreadable.txt   files that couldn't be read, and why (never skipped silently)
 *
 * Run: FLOWNICS_DATA=... gradlew cleanTestDebugUnitTest testDebugUnitTest --tests com.yonizilber.flownics.tools.DatasetExport
 */
class DatasetExport {

    private val json = Json { ignoreUnknownKeys = true; encodeDefaults = false }

    @Test
    fun export() {
        val root = System.getenv("FLOWNICS_DATA")?.let(::File)
        assumeTrue("FLOWNICS_DATA not set: nothing to export", root != null && root.isDirectory)
        val data = root!!
        val out = File(data, "dataset").apply { mkdirs() }
        val unreadable = mutableListOf<String>()

        // --- Recordings ---
        data class Rec(val name: String, val bytes: ByteArray)
        val recs = mutableListOf<Rec>()
        listOf(File(data, "phone/fit"), File(data, "garmin-export")).filter { it.isDirectory }.forEach { dir ->
            dir.walkTopDown().filter { it.isFile }.forEach { f ->
                val rel = f.relativeTo(data).path.replace('\\', '/')
                when {
                    f.name.lowercase().endsWith(".fit") -> recs += Rec(rel, f.readBytes())
                    f.name.lowercase().endsWith(".zip") -> runCatching { fitsInZip(f.readBytes()).forEach { (n, b) -> recs += Rec("$rel!$n", b) } }
                        .onFailure { unreadable += "$rel: ${it.message}" }
                }
            }
        }
        val parsed = recs.mapNotNull { r ->
            runCatching { Triple(r, FitActivity.read(r.bytes), r.bytes) }.onFailure { unreadable += "${r.name}: ${it.message}" }.getOrNull()
        }.distinctBy { it.second.externalId }
        // The zones as the app makes them without a profile maximum: the highest heart rate any recording measured.
        val max = parsed.mapNotNull { it.second.activity.maxHeartRate }.maxOrNull() ?: 190
        val zones = HeartZones(max)

        File(out, "activities.csv").printWriter().use { w ->
            w.println("externalId,file,type,startMillis,durationS,distanceM,avgHr,maxHr,elevationGainM,trimp,hrSeconds,samples")
            parsed.sortedBy { it.second.activity.startedAtMillis }.forEach { (r, res, _) ->
                val a = res.activity
                val h = a.metrics?.hrHistogram.orEmpty()
                w.println(listOf(res.externalId, r.name, a.type, a.startedAtMillis, a.durationSeconds, a.distanceMeters, a.avgHeartRate, a.maxHeartRate,
                    a.elevationGainMeters, if (h.sum() > 0) zones.trimp(h) else null, h.sum(), res.samples).joinToString(",") { it?.toString().orEmpty() })
            }
        }

        File(out, "run_bins.csv").printWriter().use { w ->
            w.println("externalId,t,speed,gap,hr,cadence,altitude,gradePercent")
            parsed.filter { it.second.activity.type == ActivityType.RUN }.forEach { (r, res, bytes) ->
                try {
                    val (samples, _) = RunAnalysis.fromFit(FitDecoder.decode(bytes))
                    if (samples.isEmpty()) return@forEach
                    val end = samples.maxOf { it.t }.toInt() + RunAnalysis.BIN
                    RunAnalysis.detail(samples, 0, end, RunAnalysis.BIN).forEach { d ->
                        if (d.speed == null && d.hr == null) return@forEach
                        w.println(listOf(res.externalId, d.t, d.speed, d.gap, d.hr, d.cadence, d.altitude, d.gradePercent).joinToString(",") { it?.toString().orEmpty() })
                    }
                } catch (e: Exception) {
                    unreadable += "${r.name}: run detail: ${e.message}"
                }
            }
        }

        // --- All-day data ---
        val rawDir = File(data, "phone/garmin_raw")
        val fetched = File(rawDir, "index.csv").takeIf { it.isFile }?.readLines()?.drop(1)?.associate { line ->
            val (ep, start, _, at) = line.split(",")
            "$ep/$start" to at.toLong()
        }.orEmpty()
        val answers = mutableListOf<RawAnswer>()
        rawDir.listFiles()?.filter { it.isDirectory }?.forEach { dir ->
            val endpoint = runCatching { GarminEndpoint.valueOf(dir.name) }.getOrNull() ?: return@forEach
            dir.listFiles()?.filter { it.name.endsWith(".json") }?.forEach { f ->
                val (start, end) = f.name.removeSuffix(".json").split("_").map(LocalDate::parse)
                val text = f.readText()
                if (text.isBlank()) return@forEach
                runCatching { json.parseToJsonElement(text) }
                    .onSuccess { answers += RawAnswer(endpoint, start, end, fetched["${dir.name}/$start"] ?: 0L, it) }
                    .onFailure { unreadable += "${f.relativeTo(data).path}: ${it.message}" }
            }
        }
        File(out, "wellness.jsonl").printWriter().use { w ->
            WellnessParser.build(answers).forEach { w.println(json.encodeToString(WellnessDay.serializer(), it.copy(stages = emptyList()))) }
        }

        File(out, "unreadable.txt").writeText(unreadable.joinToString("\n"))
        println("recordings ${parsed.size} (of ${recs.size} files), runs ${parsed.count { it.second.activity.type == ActivityType.RUN }}, answers ${answers.size}, unreadable ${unreadable.size}, max HR $max")
    }

    private fun fitsInZip(bytes: ByteArray): List<Pair<String, ByteArray>> {
        val out = mutableListOf<Pair<String, ByteArray>>()
        ZipInputStream(ByteArrayInputStream(bytes)).use { zip ->
            while (true) {
                val e = zip.nextEntry ?: break
                val n = e.name.lowercase()
                when {
                    e.isDirectory -> Unit
                    n.endsWith(".fit") -> out += e.name to zip.readBytes()
                    // Garmin's export nests zips of FIT files inside its zip.
                    n.endsWith(".zip") -> fitsInZip(zip.readBytes()).forEach { (inner, b) -> out += "${e.name}!$inner" to b }
                }
            }
        }
        return out
    }
}
