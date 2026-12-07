package com.yonizilber.flownics.domain.library

import com.yonizilber.flownics.domain.model.ActiveRest
import com.yonizilber.flownics.domain.model.Exercise
import com.yonizilber.flownics.domain.model.ExerciseTag
import com.yonizilber.flownics.domain.model.Tags
import com.yonizilber.flownics.domain.model.WorkoutBlock

/** How much an exercise is used: logged sets, and workouts that have it. */
data class ExerciseUsage(val sets: Int = 0, val workouts: Int = 0)

/**
 * Exercises that look like one exercise entered twice. [SAME_NAME]: the same name once case,
 * spaces, punctuation and a copy number like "(2)" are set aside. [SIMILAR]: names a letter or two
 * apart, or the same words with "עם"/"with" and the like left out; the user decides.
 */
enum class DuplicateKind { SAME_NAME, SIMILAR }

/** A group of likely duplicates; [members] start with the suggested one to keep. */
data class DuplicateGroup(val kind: DuplicateKind, val members: List<Exercise>) {
    val key: String get() = members.map { it.id }.sorted().joinToString("-")

    /** Measured differently (reps against seconds): merging mixes the history's units. */
    val modesDiffer: Boolean get() = members.map { it.measureMode }.distinct().size > 1
}

/**
 * Merging one exercise into another: the one dropped hands everything over to the one kept, so
 * nothing is lost. Pure; the database side applies it in one transaction.
 */
object ExerciseMerge {

    /**
     * [keep] with what only [drop] had: empty fields filled in, tags, media and kinds added,
     * different notes appended. What [keep] already says stays as it is; where [drop] said
     * something else (its own instructions or cues), that goes into the notes under its name, so
     * nothing written is lost.
     */
    fun mergedFields(keep: Exercise, drop: Exercise): Exercise = keep.copy(
        extraCategories = (keep.extraCategories + drop.categories) - keep.category,
        primaryMuscles = keep.primaryMuscles.ifEmpty { drop.primaryMuscles },
        secondaryMuscles = if (keep.primaryMuscles.isEmpty()) drop.secondaryMuscles else keep.secondaryMuscles,
        equipment = keep.equipment.ifBlank { drop.equipment },
        instructions = keep.instructions.ifEmpty { drop.instructions },
        cues = keep.cues.ifEmpty { drop.cues },
        stages = keep.stages.ifEmpty { drop.stages },
        media = (keep.media + drop.media).distinctBy { it.kind to it.location },
        level = keep.level ?: drop.level,
        notes = listOf(keep.notes.trim(), drop.notes.trim(), otherWords(keep, drop)).filter { it.isNotEmpty() }.distinct().joinToString("\n\n"),
        tags = mergedTags(keep.tags, drop.tags),
        // Filled in now, or still to fill in only if both were made in a hurry.
        quickAdded = keep.quickAdded && drop.quickAdded,
    )

    /** [drop]'s instructions and cues where [keep] has different ones of its own, under [drop]'s name. */
    private fun otherWords(keep: Exercise, drop: Exercise): String {
        val steps = drop.instructions.takeIf { keep.instructions.isNotEmpty() && it.isNotEmpty() && it != keep.instructions }.orEmpty()
        val cues = drop.cues.filter { keep.cues.isNotEmpty() && it !in keep.cues }
        if (steps.isEmpty() && cues.isEmpty()) return ""
        return (listOf("— ${drop.name} —") + steps.mapIndexed { i, s -> "${i + 1}. $s" } + cues.map { "• $it" }).joinToString("\n")
    }

    private fun mergedTags(keep: List<ExerciseTag>, drop: List<ExerciseTag>): List<ExerciseTag> {
        val out = keep.toMutableList()
        drop.forEach { t ->
            val i = out.indexOfFirst { Tags.key(it.name) == Tags.key(t.name) }
            if (i < 0) {
                out += t
            } else if (t.note.isNotBlank() && t.note.trim() != out[i].note.trim()) {
                out[i] = out[i].copy(note = listOf(out[i].note, t.note).filter { it.isNotBlank() }.joinToString("; "))
            }
        }
        return out
    }

    /** The same blocks with every use of exercise [from] (items, active rests) pointing at [to]. */
    fun remapBlocks(blocks: List<WorkoutBlock>, from: Long, to: Long): List<WorkoutBlock> {
        fun rest(r: ActiveRest) = if (r is ActiveRest.Specific && r.exerciseId == from) ActiveRest.Specific(to) else r
        return blocks.map { b ->
            b.copy(
                roundActiveRest = rest(b.roundActiveRest),
                items = b.items.map { it.copy(exerciseId = if (it.exerciseId == from) to else it.exerciseId, activeRest = rest(it.activeRest)) },
            )
        }
    }

    /**
     * Where the styles of [drop] go: under [keep]'s family default; when [keep] was itself a style
     * of [drop], [keep] takes [drop]'s place. Returns (new parent of drop's other styles, keep's new
     * variationOf).
     */
    fun families(keep: Exercise, drop: Exercise): Pair<Long, Long?> =
        if (keep.variationOf == drop.id) keep.id to drop.variationOf else (keep.variationOf ?: keep.id) to keep.variationOf

    // ---- Finding duplicates ---------------------------------------------------------------------

    private val copyNumber = Regex("""\s*\(\d+\)\s*$""")
    private val punctuation = Regex("""[\p{P}\p{S}]+""")
    private val space = Regex("""\s+""")

    /** Small words that don't make two names different. */
    private val fillers = setOf("עם", "על", "של", "את", "בלי", "ללא", "with", "on", "the", "a", "of", "and")

    /** A name with case, punctuation, spacing and a trailing copy number set aside. */
    fun normalized(name: String): String =
        name.trim().replace(copyNumber, "").lowercase().replace(punctuation, " ").replace(space, " ").trim()

    private fun words(name: String) = normalized(name).split(' ').filter { it.isNotEmpty() && it !in fillers }.toSet()

    /** Names that are probably the same exercise typed differently. */
    fun similar(a: String, b: String): Boolean {
        val x = normalized(a)
        val y = normalized(b)
        if (x == y) return true
        if (words(a).isNotEmpty() && words(a) == words(b)) return true
        val p = x.replace(" ", "")
        val q = y.replace(" ", "")
        if (minOf(p.length, q.length) < MIN_SIMILAR_LENGTH) return false
        return 1.0 - distance(p, q).toDouble() / maxOf(p.length, q.length) >= SIMILARITY
    }

    /**
     * Groups of likely duplicates, the one to keep first: a name without a copy number, then the
     * one with more history, more workouts, more filled in, then the older. Styles of one family
     * are never duplicates of each other; pairs in [dismissed] ("a-b", smaller id first) were
     * already judged different by the user.
     */
    fun suggestions(library: List<Exercise>, usage: Map<Long, ExerciseUsage>, dismissed: Set<String> = emptySet()): List<DuplicateGroup> {
        val byId = library.associateBy { it.id }
        fun family(e: Exercise) = Families.baseOf(e, byId).id
        fun pair(a: Exercise, b: Exercise) = "${minOf(a.id, b.id)}-${maxOf(a.id, b.id)}"
        val parent = library.associate { it.id to it.id }.toMutableMap()
        fun root(id: Long): Long = parent.getValue(id).let { if (it == id) id else root(it).also { r -> parent[id] = r } }
        val same = mutableSetOf<String>()
        for (i in library.indices) for (j in i + 1 until library.size) {
            val a = library[i]
            val b = library[j]
            if (family(a) == family(b) || pair(a, b) in dismissed) continue
            val sameName = normalized(a.name) == normalized(b.name)
            if (sameName || similar(a.name, b.name)) {
                parent[root(a.id)] = root(b.id)
                if (sameName) same += pair(a, b)
            }
        }
        return library.groupBy { root(it.id) }.values.filter { it.size > 1 }.map { members ->
            val sorted = members.sortedWith(
                compareBy<Exercise> { copyNumber.containsMatchIn(it.name) }
                    .thenByDescending { usage[it.id]?.sets ?: 0 }
                    .thenByDescending { usage[it.id]?.workouts ?: 0 }
                    .thenByDescending { filledIn(it) }
                    .thenBy { it.id },
            )
            // Same name only when every one of them has it; otherwise the user looks first.
            val allSame = sorted.drop(1).all { pair(sorted.first(), it) in same }
            DuplicateGroup(if (allSame) DuplicateKind.SAME_NAME else DuplicateKind.SIMILAR, sorted)
        }.sortedWith(compareBy<DuplicateGroup> { it.kind }.thenBy { it.members.first().name.lowercase() })
    }

    private fun filledIn(e: Exercise): Int = listOf(
        e.primaryMuscles.isNotEmpty(), e.instructions.isNotEmpty(), e.cues.isNotEmpty(), e.media.isNotEmpty(),
        e.notes.isNotBlank(), e.equipment.isNotBlank(), e.level != null, e.stages.isNotEmpty(),
    ).count { it }

    private fun distance(a: String, b: String): Int {
        var prev = IntArray(b.length + 1) { it }
        for (i in 1..a.length) {
            val cur = IntArray(b.length + 1)
            cur[0] = i
            for (j in 1..b.length) cur[j] = minOf(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + if (a[i - 1] == b[j - 1]) 0 else 1)
            prev = cur
        }
        return prev[b.length]
    }

    private const val MIN_SIMILAR_LENGTH = 6
    private const val SIMILARITY = 0.85
}
