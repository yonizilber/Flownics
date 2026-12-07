package com.yonizilber.flownics.domain.player

import com.yonizilber.flownics.domain.model.BlockStructure
import com.yonizilber.flownics.domain.model.Exercise
import com.yonizilber.flownics.domain.model.ExerciseCategory
import com.yonizilber.flownics.domain.model.MeasureMode
import com.yonizilber.flownics.domain.model.RestFiller
import com.yonizilber.flownics.domain.model.SetTarget
import com.yonizilber.flownics.domain.model.WorkoutBlock
import com.yonizilber.flownics.domain.model.WorkoutItem
import com.yonizilber.flownics.domain.model.WorkoutTemplate
import com.yonizilber.flownics.domain.workout.RestStep
import com.yonizilber.flownics.domain.workout.WorkStep
import com.yonizilber.flownics.domain.workout.WorkoutCompiler
import com.yonizilber.flownics.domain.workout.WorkoutStep
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class SessionOrderTest {

    private fun strength(id: Long) = Exercise(id = id, name = "E$id", category = ExerciseCategory.STRENGTH)
    private fun stretch(id: Long) = Exercise(id = id, name = "S$id", category = ExerciseCategory.FLEXIBILITY, measureMode = MeasureMode.TIME)
    private val library = ((1L..5L).map(::strength) + (10L..19L).map(::stretch)).associateBy { it.id }

    /**
     * Like the outdoor upper-body workout: a circuit of pull-ups (1) and dips (2) in 3 rounds (45 s
     * between them, 150 s after a round), then push-ups (3) and rows (4) as straight sets, then pike
     * push-ups (5).
     */
    private val template = WorkoutTemplate(
        id = 1, name = "Upper",
        blocks = listOf(
            WorkoutBlock(
                title = "A", structure = BlockStructure.CIRCUIT, rounds = 3, roundRestSeconds = 150,
                items = listOf(WorkoutItem(1, target = SetTarget(reps = 10), restSeconds = 45), WorkoutItem(2, target = SetTarget(reps = 12), restSeconds = 15)),
            ),
            WorkoutBlock(title = "B", items = listOf(WorkoutItem(3, sets = 2, restSeconds = 60), WorkoutItem(4, sets = 2, restSeconds = 90))),
            WorkoutBlock(title = "C", items = listOf(WorkoutItem(5, sets = 2, restSeconds = 60))),
        ),
    )
    private val steps = WorkoutCompiler.compile(template, library).steps

    private fun order(s: List<WorkoutStep>) = s.filterIsInstance<WorkStep>().map { it.exerciseId }
    private fun restsAfter(s: List<WorkoutStep>, exerciseId: Long) =
        s.indices.filter { (s[it] as? WorkStep)?.exerciseId == exerciseId }.map { (s.getOrNull(it + 1) as? RestStep)?.durationSeconds }

    @Test
    fun aBlockNotStartedMovesWholeWithItsRestsAndTheLastOneGetsItsRestBack() {
        // During the first set: C moves before B.
        val out = checkNotNull(SessionOrder.moveBlock(steps, 0, emptySet(), blockIndex = 2, delta = -1))
        assertEquals(listOf(1L, 2L, 1L, 2L, 1L, 2L, 5L, 5L, 3L, 3L, 4L, 4L), order(out))
        // Pike push-ups ended the workout (no rest after the last set); now B follows: a rest again.
        assertEquals(listOf<Int?>(60, 60), restsAfter(out, 5))
        // Rows end the workout now: no rest after the very last set.
        assertEquals(listOf<Int?>(90, null), restsAfter(out, 4))
        assertTrue(out.last() is WorkStep)
    }

    @Test
    fun aBlockUnderWayOrDoneDoesNotMove() {
        val dipsRound2 = steps.indices.filter { (steps[it] as? WorkStep)?.exerciseId == 2L }[1]
        assertNull(SessionOrder.moveBlock(steps, dipsRound2, emptySet(), blockIndex = 0, delta = 1))
        assertNull(SessionOrder.moveBlock(steps, dipsRound2, emptySet(), blockIndex = 1, delta = -1))
        val views = SessionOrder.blocks(steps, dipsRound2, emptySet())
        assertEquals(listOf(false, true, true), views.map { it.movable })
        // A set of B logged ahead of time (the user jumped there): B stays.
        val pushUp = steps.indexOfFirst { (it as? WorkStep)?.exerciseId == 3L }
        assertNull(SessionOrder.moveBlock(steps, 0, setOf(pushUp), blockIndex = 2, delta = -1))
    }

    @Test
    fun inACircuitOnlyTheRoundsNotBegunChangeAndTheRestsStayInPlace() {
        // In round 1 (at the pull-ups): rounds 2 and 3 become dips first.
        val out = checkNotNull(SessionOrder.moveItem(steps, 0, emptySet(), 0, SessionOrder.ItemKey(0, 1), delta = 1))
        assertEquals(listOf(1L, 2L, 2L, 1L, 2L, 1L), order(out).take(6))
        // Still 45 s after the first exercise of a round and 150 s after the round.
        val block = out.indices.filter { out[it].blockIndex == 0 && out[it] is RestStep }.map { (out[it] as RestStep).durationSeconds }
        assertEquals(listOf(45, 150, 45, 150, 45, 150), block)
        assertEquals(steps.size, out.size)
    }

    @Test
    fun straightSetsSwapWithTheirOwnRestsAndOnlyExercisesNotBegun() {
        val firstPushUp = steps.indexOfFirst { (it as? WorkStep)?.exerciseId == 3L }
        val out = checkNotNull(SessionOrder.moveItem(steps, 0, emptySet(), 1, SessionOrder.ItemKey(1, 4), delta = -1))
        assertEquals(listOf(4L, 4L, 3L, 3L), order(out).filter { it in 3L..4L })
        assertEquals(listOf<Int?>(90, 90), restsAfter(out, 4))
        assertEquals(listOf<Int?>(60, 60), restsAfter(out, 3))
        // During the first push-up set, push-ups have begun: nothing in B can swap.
        assertNull(SessionOrder.moveItem(steps, firstPushUp, emptySet(), 1, SessionOrder.ItemKey(1, 4), delta = -1))
        assertFalse(SessionOrder.blocks(steps, firstPushUp, emptySet()).first { it.blockIndex == 1 }.itemsMovable)
    }

    @Test
    fun theStretchesInTheRestsGoOnInTheirOrderAfterABlockMoves() {
        val combined = template.copy(restFiller = RestFiller(workoutId = 2))
        val stretching = WorkoutTemplate(id = 2, name = "Legs", blocks = listOf(WorkoutBlock(items = (10L..19L).map { WorkoutItem(it, sets = 1, target = SetTarget(seconds = 30), restSeconds = 10) })))
        val before = WorkoutCompiler.compile(combined, library, mapOf(1L to combined, 2L to stretching)).steps
        val moved = checkNotNull(SessionOrder.moveBlock(before, 0, emptySet(), blockIndex = 2, delta = -1))
        val layout = checkNotNull(RestLane.keepQueue(before, moved, 1, library, emptySet(), newBlock = 4))
        val inRests = layout.steps.filterIsInstance<RestStep>().mapNotNull { it.activeExerciseId }
        val wasInRests = before.filterIsInstance<RestStep>().mapNotNull { it.activeExerciseId }
        // The same stretches, in the same order, one rest after the other, whichever block the rests are in now.
        assertEquals(wasInRests, inRests.take(wasInRests.size))
        assertEquals((10L..19L).toList(), inRests + layout.steps.filterIsInstance<WorkStep>().filter { it.fromRests }.map { it.exerciseId })
    }

    @Test
    fun anyRestBetweenSetsCanTakeAnExerciseEvenWithNonePlanned() {
        assertFalse(RestLane.exists(steps))
        assertTrue(RestLane.canAdd(steps, 0))
        val out = RestLane.addNext(steps, 0, listOf(com.yonizilber.flownics.domain.workout.RestPart(12L)), library, emptySet(), newBlock = 3)
        // The next rest between rounds (not the 45 s one inside the round) gets it.
        val first = out.steps.indexOfFirst { it is RestStep && it.activeExerciseId == 12L }
        assertEquals(150, (out.steps[first] as RestStep).durationSeconds)
        assertTrue(RestLane.exists(out.steps))
        assertFalse(RestLane.canAdd(steps, steps.size))
    }
}
