package com.yonizilber.flownics.domain.library

import com.yonizilber.flownics.domain.model.ActiveRest
import com.yonizilber.flownics.domain.model.Exercise
import com.yonizilber.flownics.domain.model.ExerciseCategory
import com.yonizilber.flownics.domain.model.ExerciseTag
import com.yonizilber.flownics.domain.model.MeasureMode
import com.yonizilber.flownics.domain.model.Muscle
import com.yonizilber.flownics.domain.model.WorkoutBlock
import com.yonizilber.flownics.domain.model.WorkoutItem
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class ExerciseMergeTest {

    private fun ex(id: Long, name: String, mode: MeasureMode = MeasureMode.REPS, styleOf: Long? = null) =
        Exercise(id = id, name = name, category = ExerciseCategory.STRENGTH, measureMode = mode, variationOf = styleOf)

    @Test
    fun copiesFromAnImportAreTheSameNameAndTheOriginalIsKept() {
        val library = listOf(
            ex(18, "90-90"), ex(69, "90-90 (2)"),
            ex(1, "מתח עם משקל"), ex(60, "מתח עם משקל (2)"), ex(74, "מתח", styleOf = 60), ex(75, "מתח L-sit", styleOf = 60),
            ex(21, "הרמת משקולות לצדדים"), ex(52, "הרמת משקולות לצדדים"),
        )
        val usage = mapOf(52L to ExerciseUsage(sets = 6, workouts = 1))
        val groups = ExerciseMerge.suggestions(library, usage)
        assertEquals(3, groups.size)
        assertTrue(groups.all { it.kind == DuplicateKind.SAME_NAME })
        // The one without "(2)" stays; between two equal names, the one with history.
        assertEquals(listOf(listOf(18L, 69L), listOf(1L, 60L), listOf(52L, 21L)).toSet(), groups.map { g -> g.members.map { it.id } }.toSet())
        // Styles of a family are never offered as duplicates of each other ("מתח" and "מתח L-sit").
        assertTrue(groups.none { g -> g.members.any { it.id == 74L } })
    }

    @Test
    fun similarNamesAreSuggestedForALookAndOtherExercisesAreLeftAlone() {
        val library = listOf(
            ex(34, "המסטרימג עם גומיות"), ex(57, "המסטרימג גומיות"),
            ex(56, "שפאגט"), ex(58, "שפאגט", MeasureMode.TIME),
            ex(19, "חימום"), ex(43, "חימום כללי"),
            ex(46, "בטן"), ex(51, "בטן לפי זמן"),
            ex(26, "פאפי פוז"), ex(27, "פריינג פאפי פוז"),
            ex(84, "הרמות רגליים בתלייה"), ex(85, "הרמות ברכיים בתלייה"),
        )
        val groups = ExerciseMerge.suggestions(library, emptyMap())
        val byIds = groups.associateBy { g -> g.members.map { it.id }.toSet() }
        assertEquals(DuplicateKind.SIMILAR, byIds.getValue(setOf(34L, 57L)).kind)
        // The same name but measured differently: same name, flagged, and not merged automatically.
        assertTrue(byIds.getValue(setOf(56L, 58L)).modesDiffer)
        // "Knee raises" and "leg raises", "warm-up" and "general warm-up": different exercises, left alone.
        assertEquals(2, groups.size)
        // Once called different, never suggested again.
        assertEquals(1, ExerciseMerge.suggestions(library, emptyMap(), dismissed = setOf("34-57")).size)
    }

    @Test
    fun theKeptExerciseTakesWhatOnlyTheOtherHad() {
        val keep = ex(1, "90-90").copy(instructions = listOf("mine"), tags = listOf(ExerciseTag("hips")))
        val drop = ex(2, "90-90 (2)").copy(
            instructions = listOf("theirs"), cues = listOf("back long"), primaryMuscles = setOf(Muscle.GLUTES),
            notes = "from the coach", tags = listOf(ExerciseTag("Hips", "rotation"), ExerciseTag("coach")), level = 2,
        )
        val merged = ExerciseMerge.mergedFields(keep, drop)
        assertEquals(listOf("mine"), merged.instructions)
        assertEquals(listOf("back long"), merged.cues)
        assertEquals(setOf(Muscle.GLUTES), merged.primaryMuscles)
        // Its own different instructions are kept in the notes, under its name.
        assertEquals("from the coach\n\n— 90-90 (2) —\n1. theirs", merged.notes)
        assertEquals(2, merged.level)
        assertEquals(listOf(ExerciseTag("hips", "rotation"), ExerciseTag("coach")), merged.tags)
        assertEquals("90-90", merged.name)
    }

    @Test
    fun instructionsTheKeptOneDoesNotShareGoToItsNotes() {
        val keep = ex(52, "Lateral raise").copy(instructions = listOf("stand"), cues = listOf("slow"), notes = "isolation")
        val drop = ex(21, "Lateral raise (2)").copy(instructions = listOf("stand tall", "raise"), cues = listOf("slow", "thumb up"))
        val merged = ExerciseMerge.mergedFields(keep, drop)
        assertEquals(listOf("stand"), merged.instructions)
        assertEquals(listOf("slow"), merged.cues)
        assertEquals("isolation\n\n— Lateral raise (2) —\n1. stand tall\n2. raise\n• thumb up", merged.notes)
        // Nothing of its own said differently: nothing added.
        assertEquals("isolation", ExerciseMerge.mergedFields(keep, drop.copy(instructions = listOf("stand"), cues = emptyList())).notes)
    }

    @Test
    fun workoutsPointAtTheKeptOneEvenInActiveRests() {
        val blocks = listOf(
            WorkoutBlock(roundActiveRest = ActiveRest.Specific(2), items = listOf(WorkoutItem(2), WorkoutItem(3, activeRest = ActiveRest.Specific(2)))),
        )
        val out = ExerciseMerge.remapBlocks(blocks, from = 2, to = 1)
        assertEquals(ActiveRest.Specific(1), out[0].roundActiveRest)
        assertEquals(listOf(1L, 3L), out[0].items.map { it.exerciseId })
        assertEquals(ActiveRest.Specific(1), out[0].items[1].activeRest)
    }

    @Test
    fun stylesMoveUnderTheKeptFamily() {
        // The copy "מתח עם משקל (2)" had the styles: they go under the original.
        assertEquals(1L to null, ExerciseMerge.families(keep = ex(1, "a"), drop = ex(60, "b")))
        // Kept one is a style of another family: the styles go to that family's default.
        assertEquals(9L to 9L, ExerciseMerge.families(keep = ex(1, "a", styleOf = 9), drop = ex(60, "b")))
        // Kept one was a style of the dropped one: it takes its place.
        assertEquals(1L to 5L, ExerciseMerge.families(keep = ex(1, "a", styleOf = 60), drop = ex(60, "b", styleOf = 5)))
        assertFalse(ExerciseMerge.similar("מתח", "מקבילים"))
    }
}
