package com.yonizilber.flownics.data.repository

import android.content.Context
import androidx.room.withTransaction
import com.yonizilber.flownics.data.local.db.FlownicsDatabase
import com.yonizilber.flownics.data.local.db.entity.SessionPlanJson
import com.yonizilber.flownics.data.local.db.entity.StepJson
import com.yonizilber.flownics.data.mapper.toDomain
import com.yonizilber.flownics.data.mapper.toEntity
import com.yonizilber.flownics.domain.library.DuplicateGroup
import com.yonizilber.flownics.domain.library.ExerciseMerge
import com.yonizilber.flownics.domain.library.ExerciseUsage
import dagger.hilt.android.qualifiers.ApplicationContext
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.serialization.json.Json
import javax.inject.Inject
import javax.inject.Singleton

/** A merge can't run while a workout is under way: its plan is frozen with the old exercise in it. */
class MergeBlockedException : Exception("a workout is under way")

/** What a merge moved over, to tell the user. */
data class MergeResult(val sets: Int, val workouts: Int, val sessions: Int, val styles: Int)

/**
 * Merges one exercise into another in a single transaction: workouts, history (logged sets and the
 * plans of past workouts), styles, saved variations and AI notes all move to the one kept, which
 * also takes whatever only the other had; then the other is deleted. Either all of it happens or
 * none. Also remembers pairs the user said are not duplicates.
 */
@Singleton
class ExerciseMerger @Inject constructor(
    @ApplicationContext context: Context,
    private val db: FlownicsDatabase,
    private val json: Json,
) {
    private val prefs = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
    private val _dismissed = MutableStateFlow(prefs.getStringSet(KEY_DISMISSED, emptySet()).orEmpty().toSet())

    /** Pairs ("a-b", smaller id first) the user said are different exercises. */
    val dismissed: StateFlow<Set<String>> = _dismissed.asStateFlow()

    /** Not duplicates: none of [group]'s pairs is suggested again. */
    fun dismiss(group: DuplicateGroup) {
        val ids = group.members.map { it.id }.sorted()
        val pairs = ids.flatMapIndexed { i, a -> ids.drop(i + 1).map { b -> "$a-$b" } }
        _dismissed.value = _dismissed.value + pairs
        prefs.edit().putStringSet(KEY_DISMISSED, _dismissed.value).apply()
    }

    /** How much each exercise is used: logged sets and the workouts that have it. */
    suspend fun usage(): Map<Long, ExerciseUsage> {
        val sets = db.exerciseDao().setCounts().associate { it.exerciseId to it.sets }
        val workouts = db.transferDao().workouts().map { it.toDomain(json) }
            .flatMap { w -> w.blocks.flatMap { b -> b.items.map { it.exerciseId } }.distinct() }
            .groupingBy { it }.eachCount()
        return (sets.keys + workouts.keys).associateWith { ExerciseUsage(sets[it] ?: 0, workouts[it] ?: 0) }
    }

    /** Merges [dropId] into [keepId]. Throws [MergeBlockedException] during a workout. */
    suspend fun merge(dropId: Long, keepId: Long): MergeResult {
        require(dropId != keepId)
        return db.withTransaction {
            if (db.transferDao().inProgressCount() > 0) throw MergeBlockedException()
            val exercises = db.exerciseDao()
            val keep = checkNotNull(exercises.get(keepId)).toDomain(json)
            val drop = checkNotNull(exercises.get(dropId)).toDomain(json)

            // Styles: the dropped one's go under the kept one's family.
            val (styleParent, keepParent) = ExerciseMerge.families(keep, drop)
            val styles = exercises.stylesOf(dropId).filter { it != keepId }
            exercises.setVariationOf(styles, styleParent)
            val merged = ExerciseMerge.mergedFields(keep, drop).copy(variationOf = keepParent, updatedAtMillis = System.currentTimeMillis())
            exercises.update(merged.toEntity(json))

            // Workouts.
            val templates = db.workoutTemplateDao()
            var workouts = 0
            db.transferDao().workouts().forEach { entity ->
                val w = entity.toDomain(json)
                val blocks = ExerciseMerge.remapBlocks(w.blocks, dropId, keepId)
                if (blocks != w.blocks) {
                    templates.update(w.copy(blocks = blocks).toEntity(json))
                    workouts++
                }
            }

            // History: the sets, and the plan each past workout was done from.
            val sets = exercises.moveLogs(dropId, keepId, keep.name)
            var sessions = 0
            db.transferDao().completedSessions().forEach { s ->
                val plan = json.decodeFromString(SessionPlanJson.serializer(), s.planJson)
                val steps = plan.steps.map { step ->
                    when (step) {
                        is StepJson.Work -> if (step.exerciseId == dropId) step.copy(exerciseId = keepId) else step
                        is StepJson.Rest -> step.copy(
                            activeExerciseId = if (step.activeExerciseId == dropId) keepId else step.activeExerciseId,
                            moreActive = step.moreActive.map { if (it.exerciseId == dropId) it.copy(exerciseId = keepId) else it },
                        )
                    }
                }
                if (steps != plan.steps) {
                    db.sessionDao().updatePlan(s.id, json.encodeToString(SessionPlanJson.serializer(), plan.copy(steps = steps)))
                    sessions++
                }
            }

            exercises.moveVariations(dropId, keepId)
            exercises.moveAddedVariations(dropId, keepId)
            exercises.moveAiNotes(dropId, keepId)
            // Its media now belong to the kept one (taken over above), so no file is deleted.
            exercises.delete(dropId)
            MergeResult(sets, workouts, sessions, styles.size)
        }
    }

    private companion object {
        const val PREFS = "library_prefs"
        const val KEY_DISMISSED = "not_duplicates"
    }
}
