package com.yonizilber.flownics.data.transfer

import com.yonizilber.flownics.data.local.db.entity.ActiveRestJson
import com.yonizilber.flownics.data.local.db.entity.BlockJson
import com.yonizilber.flownics.data.local.db.entity.ItemJson
import kotlinx.serialization.json.Json
import org.junit.Assert.assertEquals
import com.yonizilber.flownics.data.local.db.entity.TagJson
import org.junit.Test

class BundleMergeTest {

    private val json = Json { ignoreUnknownKeys = true }

    private fun exercise(id: Long, name: String, muscles: List<String> = emptyList()) =
        ExerciseDto(id = id, name = name, category = "STRENGTH", measureMode = "REPS", primaryMuscles = muscles)

    private val blocks = listOf(
        BlockJson(
            structure = "STRAIGHT_SETS",
            roundActiveRest = ActiveRestJson.Specific(3),
            items = listOf(ItemJson(exerciseId = 1, activeRest = ActiveRestJson.Specific(2)), ItemJson(exerciseId = 2)),
        ),
    )
    private val data = BundleData(
        exercises = listOf(exercise(1, "Squat"), exercise(2, "Hip stretch"), exercise(3, "Breathing")),
        workouts = listOf(WorkoutDto(id = 10, name = "Legs", blocks = blocks)),
    )

    @Test
    fun onlyMyExercisesTheFileDescribesDifferentlyAreOfferedForUpdate() {
        val mineSame = exercise(100, "Squat").copy(instructions = listOf("down", "up"), primaryMuscles = listOf("QUADS", "GLUTES"))
        val mineOld = exercise(101, "Hip stretch").copy(cues = listOf("breathe"))
        val file = data.copy(exercises = listOf(
            // Same content, muscles in another order: nothing to update.
            exercise(1, "squat").copy(instructions = listOf("down", "up"), primaryMuscles = listOf("GLUTES", "QUADS")),
            exercise(2, "Hip stretch").copy(cues = listOf("breathe", "hips square"), weightStepKg = 1.0),
            exercise(3, "Breathing"),
        ))
        val updates = BundleMerge.exerciseUpdates(file, listOf(mineSame, mineOld))
        assertEquals(setOf(101L), updates.keys)
        assertEquals(1.0, updates.getValue(101L).weightStepKg)
        assertEquals(mapOf(10L to 7L), BundleMerge.workoutReplacements(file, listOf(7L to " legs", 8L to "Arms")))
    }

    @Test
    fun tagsAreAddedOnlyToMyExercisesThatLackThem() {
        val file = data.copy(exercises = listOf(
            exercise(1, "Squat").copy(tags = listOf(TagJson("Side split", "adductors"), TagJson("legs"))),
            exercise(2, "Hip stretch").copy(tags = listOf(TagJson("Front split"))),
        ))
        val mine = listOf(Triple(100L, "squat", listOf(TagJson("Legs"))), Triple(101L, "Other", emptyList()))
        // "legs" is there already (any case); "Hip stretch" isn't mine, so it is added whole, not tagged.
        assertEquals(mapOf(100L to listOf(TagJson("Side split", "adductors"))), BundleMerge.tagsToAdd(file, mine))
    }

    @Test
    fun sameNamedExercisesAreReusedOrAddedAsNumberedCopies() {
        val mine = listOf(100L to " squat ", 101L to "Legs day")
        val reuse = BundleMerge.planShare(data, mine, listOf("Legs"), reuseExisting = true)
        assertEquals(mapOf(1L to 100L), reuse.reuse)
        assertEquals(listOf("Hip stretch", "Breathing"), reuse.insert.map { it.name })
        assertEquals("Legs (2)", reuse.workouts.single().name)

        val copies = BundleMerge.planShare(data, mine, emptyList(), reuseExisting = false)
        assertEquals(emptyMap<Long, Long>(), copies.reuse)
        assertEquals(listOf("Squat (2)", "Hip stretch", "Breathing"), copies.insert.map { it.name })
    }

    @Test
    fun remappingReachesItemsAndBothKindsOfActiveRest() {
        val out = BundleMerge.remap(blocks, mapOf(1L to 11L, 2L to 12L, 3L to 13L))
        assertEquals(ActiveRestJson.Specific(13), out[0].roundActiveRest)
        assertEquals(listOf(11L, 12L), out[0].items.map { it.exerciseId })
        assertEquals(ActiveRestJson.Specific(12), out[0].items[0].activeRest)
        assertEquals(setOf(1L, 2L, 3L), BundleMerge.referencedExercises(blocks))
    }

    @Test(expected = BundleException.Invalid::class)
    fun aSharedWorkoutMustBringItsExercises() {
        BundleMerge.validate(data.copy(exercises = data.exercises.take(2)), BundleKind.SHARE, json)
    }

    @Test
    fun aBackupMayKeepAWorkoutThatUsesADeletedExercise() {
        BundleMerge.validate(data.copy(exercises = data.exercises.take(2)), BundleKind.BACKUP, json)
    }

    @Test(expected = BundleException.Invalid::class)
    fun anUnknownMuscleFailsTheWholeFile() {
        BundleMerge.validate(data.copy(exercises = listOf(exercise(1, "Squat", listOf("QUADRATUS_LUMBORUM")))), BundleKind.BACKUP, json)
    }

    @Test(expected = BundleException.Invalid::class)
    fun historyNeverComesInAShare() {
        val session = SessionDto(id = 1, workoutName = "Legs", plan = com.yonizilber.flownics.data.local.db.entity.SessionPlanJson(emptyList(), emptyList()), startedAtMillis = 1)
        BundleMerge.validate(data.copy(sessions = listOf(session)), BundleKind.SHARE, json)
    }

    @Test
    fun uniqueNamesCountUp() {
        val taken = mutableSetOf("plank", "plank (2)")
        assertEquals("Plank (3)", BundleMerge.uniqueName("Plank", taken))
        assertEquals("Plank (4)", BundleMerge.uniqueName("Plank", taken))
    }
}
