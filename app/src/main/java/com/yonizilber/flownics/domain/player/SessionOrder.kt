package com.yonizilber.flownics.domain.player

import com.yonizilber.flownics.domain.workout.RestStep
import com.yonizilber.flownics.domain.workout.WorkStep
import com.yonizilber.flownics.domain.workout.WorkoutStep

/**
 * The order of what is still to come, changed for this workout only (the saved workout stays as
 * it is). Only what hasn't started moves: a block none of whose steps were reached or logged, and
 * within a block the exercises of the sets and rounds not yet begun. Nothing done ever moves, and
 * the steps keep their number, so the logs stay where they are. Pure, so it is unit-tested.
 */
object SessionOrder {

    /** An exercise of a block: its place in the block, and which exercise (exercises added mid-workout share place 0). */
    data class ItemKey(val itemIndex: Int, val exerciseId: Long)

    /** A block still to come in the order shown, whether it can move, and its exercises (in their order now). */
    data class BlockView(val blockIndex: Int, val movable: Boolean, val items: List<ItemKey>, val itemsMovable: Boolean)

    /** The blocks from the current step on, in the order they will be done. */
    fun blocks(steps: List<WorkoutStep>, index: Int, logged: Set<Int>): List<BlockView> {
        val runs = runs(steps)
        // The rest exercises left for the end aren't a block of the workout: their order is the rest lane's.
        return runs.filter { run -> run.range.last > index && run.range.none { (steps[it] as? WorkStep)?.fromRests == true } }.map { run ->
            val items = movableItems(steps, index, logged, run.blockIndex)
            BlockView(
                run.blockIndex,
                movable = blockMovable(steps, runs, index, logged, run),
                items = items.ifEmpty { itemsIn(steps, run.range.filter { it > index }) },
                itemsMovable = items.size > 1,
            )
        }
    }

    /** Moves the block [blockIndex] one place earlier ([delta] -1) or later (+1) among the blocks that can move; null when it can't. */
    fun moveBlock(steps: List<WorkoutStep>, index: Int, logged: Set<Int>, blockIndex: Int, delta: Int): List<WorkoutStep>? {
        val runs = runs(steps)
        val at = runs.indexOfFirst { it.blockIndex == blockIndex }.takeIf { it >= 0 } ?: return null
        val other = at + delta
        if (delta !in listOf(-1, 1) || other !in runs.indices) return null
        val a = runs[minOf(at, other)]
        val b = runs[maxOf(at, other)]
        if (!blockMovable(steps, runs, index, logged, a) || !blockMovable(steps, runs, index, logged, b)) return null
        // Each block takes its own rest with it; the one that was last (its rest gone, nothing came
        // after it) gets one again, now that a block follows it.
        val first = steps.subList(b.range.first, b.range.last + 1).let { withRestAfter(it, steps.getOrNull(a.range.last)) }
        val second = steps.subList(a.range.first, a.range.last + 1).toList()
        val middle = steps.subList(a.range.last + 1, b.range.first)
        var out = steps.take(a.range.first) + first + middle + second + steps.drop(b.range.last + 1)
        // Nothing to rest for after the very last set.
        if (b.range.last == steps.lastIndex && (out.last() as? RestStep)?.active?.isEmpty() == true) out = out.dropLast(1)
        return out
    }

    /** Moves an exercise of block [blockIndex] one place earlier or later, in every set or round not yet begun. */
    fun moveItem(steps: List<WorkoutStep>, index: Int, logged: Set<Int>, blockIndex: Int, item: ItemKey, delta: Int): List<WorkoutStep>? {
        val order = movableItems(steps, index, logged, blockIndex)
        val at = order.indexOf(item).takeIf { it >= 0 } ?: return null
        val other = at + delta
        if (delta !in listOf(-1, 1) || other !in order.indices) return null
        val newOrder = order.toMutableList().also { it[at] = order[other]; it[other] = item }
        return reorder(steps, index, logged, blockIndex, newOrder)
    }

    // ---- How a block is laid out ----------------------------------------------------------------

    /** A block's steps, all next to each other. */
    private data class Run(val blockIndex: Int, val range: IntRange)

    /** The steps in runs of one block each. */
    private fun runs(steps: List<WorkoutStep>): List<Run> {
        val out = mutableListOf<Run>()
        var start = 0
        for (i in 1..steps.size) {
            if (i == steps.size || steps[i].blockIndex != steps[start].blockIndex) {
                out += Run(steps[start].blockIndex, start until i)
                start = i
            }
        }
        return out
    }

    /**
     * A block can move when it hasn't started (none of it reached or logged), all of it is in one
     * place, and it isn't the rest exercises left for the end.
     */
    private fun blockMovable(steps: List<WorkoutStep>, runs: List<Run>, index: Int, logged: Set<Int>, run: Run): Boolean =
        run.range.first > index &&
            runs.count { it.blockIndex == run.blockIndex } == 1 &&
            run.range.none { it in logged || (steps[it] as? WorkStep)?.fromRests == true }

    private fun key(s: WorkStep) = ItemKey(s.itemIndex, s.exerciseId)

    private fun itemsIn(steps: List<WorkoutStep>, indices: List<Int>): List<ItemKey> =
        indices.mapNotNull { (steps[it] as? WorkStep)?.takeUnless { w -> w.fromRests }?.let(::key) }.distinct()

    /** A block done in rounds: every exercise once a round, one after the other. */
    private fun inRounds(work: List<WorkStep>): Boolean = work.any { it.totalRounds > 1 }

    /** The parts of a block: each set (both sides of a one-sided one together) or each rest. */
    private fun units(steps: List<WorkoutStep>, range: IntRange): List<IntRange> {
        val out = mutableListOf<IntRange>()
        var i = range.first
        while (i <= range.last) {
            var end = i
            val s = steps[i]
            if (s is WorkStep) {
                while (end + 1 <= range.last && (steps[end + 1] as? WorkStep)?.let { it.side != null && s.side != null && key(it) == key(s) && it.set == s.set && it.round == s.round } == true) end++
            }
            out += i..end
            i = end + 1
        }
        return out
    }

    /**
     * The groups that can be reordered in block [blockIndex], each a list of units: for a block in
     * rounds, each round not begun (its sets; the rests stay in place); for straight sets, the
     * exercises not begun (each with its sets and rests).
     */
    private fun movableItems(steps: List<WorkoutStep>, index: Int, logged: Set<Int>, blockIndex: Int): List<ItemKey> {
        val run = runs(steps).singleOrNull { it.blockIndex == blockIndex } ?: return emptyList()
        val work = run.range.mapNotNull { steps[it] as? WorkStep }
        if (work.any { it.fromRests }) return emptyList()
        return if (inRounds(work)) {
            roundsNotBegun(steps, run, index, logged).firstOrNull()?.let { r -> itemsIn(steps, r.toList()) }.orEmpty()
        } else {
            segments(steps, run).takeLastWhile { (_, range) -> notBegun(range, index, logged) }.map { it.first }
        }
    }

    private fun notBegun(range: IntRange, index: Int, logged: Set<Int>) = range.first > index && range.none { it in logged }

    /** The rounds of a block in rounds whose steps are all still to come, in order. */
    private fun roundsNotBegun(steps: List<WorkoutStep>, run: Run, index: Int, logged: Set<Int>): List<IntRange> {
        // A round is its sets and the rests after them, up to the next round's first set.
        val starts = run.range.filter { i -> (steps[i] as? WorkStep)?.let { w -> (run.range.first until i).none { (steps[it] as? WorkStep)?.round == w.round } } == true }
        return starts.mapIndexed { k, s -> s..(starts.getOrNull(k + 1)?.minus(1) ?: run.range.last) }.filter { notBegun(it, index, logged) }
    }

    /** Straight sets: each exercise's sets with the rests after them, in order. */
    private fun segments(steps: List<WorkoutStep>, run: Run): List<Pair<ItemKey, IntRange>> {
        val starts = run.range.filter { i ->
            val w = steps[i] as? WorkStep ?: return@filter false
            val prev = (run.range.first until i).lastOrNull { steps[it] is WorkStep }?.let { steps[it] as WorkStep }
            prev == null || key(prev) != key(w)
        }
        return starts.mapIndexed { k, s -> key(steps[s] as WorkStep) to (s..(starts.getOrNull(k + 1)?.minus(1) ?: run.range.last)) }
    }

    private fun reorder(steps: List<WorkoutStep>, index: Int, logged: Set<Int>, blockIndex: Int, order: List<ItemKey>): List<WorkoutStep>? {
        val run = runs(steps).single { it.blockIndex == blockIndex }
        val work = run.range.mapNotNull { steps[it] as? WorkStep }
        val rank = order.withIndex().associate { (k, v) -> v to k }
        return if (inRounds(work)) {
            // Each round not begun: its sets in the new order, the rests where they were (the short
            // one between exercises, the round's rest at the end).
            var out = steps
            for (round in roundsNotBegun(steps, run, index, logged)) {
                val parts = units(steps, round)
                val sets = parts.filter { steps[it.first] is WorkStep }.sortedBy { rank[key(steps[it.first] as WorkStep)] ?: Int.MAX_VALUE }
                var next = 0
                val rebuilt = parts.flatMap { u -> if (steps[u.first] is WorkStep) sets[next++].map { steps[it] } else u.map { steps[it] } }
                out = out.take(round.first) + rebuilt + out.drop(round.last + 1)
            }
            out
        } else {
            val all = segments(steps, run)
            // Only those after the last begun one: what was done stays where it is.
            val free = all.takeLastWhile { (_, range) -> notBegun(range, index, logged) }
            if (free.size < 2) return null
            val from = free.first().second.first
            val to = free.last().second.last
            val isLastOfWorkout = to == steps.lastIndex
            val sorted = free.sortedBy { rank[it.first] ?: Int.MAX_VALUE }
            val lastRest = steps.subList(from, to + 1).lastOrNull { it is RestStep } as? RestStep
            val rebuilt = sorted.flatMapIndexed { k, (_, range) ->
                val part = range.map { steps[it] }
                // An exercise that ended the workout had no rest after it; now that another follows, it gets its rest again.
                if (k < sorted.lastIndex && part.last() is WorkStep) part + listOfNotNull(restLike(part) ?: lastRest?.plain()) else part
            }.let { if (isLastOfWorkout && (it.last() as? RestStep)?.active?.isEmpty() == true) it.dropLast(1) else it }
            steps.take(from) + rebuilt + steps.drop(to + 1)
        }
    }

    /** A plain copy of the rest between the sets of [part], for after its last set. */
    private fun restLike(part: List<WorkoutStep>): RestStep? = (part.firstOrNull { it is RestStep } as? RestStep)?.plain()

    /** [block] ending with a rest, when it didn't: a plain one like its own, else like [like]. */
    private fun withRestAfter(block: List<WorkoutStep>, like: WorkoutStep?): List<WorkoutStep> {
        if (block.last() is RestStep) return block.toList()
        val rest = restLike(block) ?: (like as? RestStep)?.plain()?.copy(blockIndex = block.last().blockIndex)
        return block + listOfNotNull(rest)
    }
}
