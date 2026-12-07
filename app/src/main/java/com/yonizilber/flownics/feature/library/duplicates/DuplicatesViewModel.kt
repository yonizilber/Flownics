package com.yonizilber.flownics.feature.library.duplicates

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.yonizilber.flownics.data.repository.ExerciseMerger
import com.yonizilber.flownics.data.repository.MergeBlockedException
import com.yonizilber.flownics.domain.library.DuplicateGroup
import com.yonizilber.flownics.domain.library.DuplicateKind
import com.yonizilber.flownics.domain.library.ExerciseMerge
import com.yonizilber.flownics.domain.library.ExerciseUsage
import com.yonizilber.flownics.domain.model.Exercise
import com.yonizilber.flownics.domain.repository.ExerciseRepository
import dagger.hilt.android.lifecycle.HiltViewModel
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import javax.inject.Inject

/** What the last merge did, or why it couldn't. */
sealed interface MergeOutcome {
    data class Done(val exercises: Int, val sets: Int, val workouts: Int) : MergeOutcome
    /** A workout is under way; [done] merges happened before that was found. */
    data class Blocked(val done: Int) : MergeOutcome
    data class Failed(val message: String, val done: Int) : MergeOutcome
}

data class DuplicatesUiState(
    val loading: Boolean = true,
    val groups: List<DuplicateGroup> = emptyList(),
    val usage: Map<Long, ExerciseUsage> = emptyMap(),
    /** The one to keep in each group (by [DuplicateGroup.key]); the suggestion until the user picks another. */
    val keep: Map<String, Long> = emptyMap(),
    val styleOf: Map<Long, String> = emptyMap(),
    val busy: Boolean = false,
    val outcome: MergeOutcome? = null,
) {
    fun keepOf(group: DuplicateGroup): Long = keep[group.key]?.takeIf { id -> group.members.any { it.id == id } } ?: group.members.first().id

    /** The groups "merge all" takes: the same name, measured the same way. Others want a look first. */
    val automatic: List<DuplicateGroup> get() = groups.filter { it.kind == DuplicateKind.SAME_NAME && !it.modesDiffer }
}

@HiltViewModel
class DuplicatesViewModel @Inject constructor(
    repository: ExerciseRepository,
    private val merger: ExerciseMerger,
) : ViewModel() {

    private val usage = MutableStateFlow<Map<Long, ExerciseUsage>?>(null)
    private val local = MutableStateFlow(DuplicatesUiState())

    val state: StateFlow<DuplicatesUiState> = combine(repository.observeAll(), merger.dismissed, usage, local) { all, dismissed, use, ui ->
        val byId = all.associateBy { it.id }
        ui.copy(
            loading = use == null,
            groups = if (use == null) emptyList() else ExerciseMerge.suggestions(all, use, dismissed),
            usage = use.orEmpty(),
            styleOf = all.mapNotNull { e -> e.variationOf?.let(byId::get)?.let { e.id to it.name } }.toMap(),
        )
    }.stateIn(viewModelScope, SharingStarted.WhileSubscribed(5_000), DuplicatesUiState())

    init {
        refreshUsage()
    }

    private fun refreshUsage() {
        viewModelScope.launch { usage.value = merger.usage() }
    }

    fun choose(group: DuplicateGroup, id: Long) = local.update { it.copy(keep = it.keep + (group.key to id)) }

    fun notDuplicates(group: DuplicateGroup) = merger.dismiss(group)

    fun dismissOutcome() = local.update { it.copy(outcome = null) }

    fun merge(group: DuplicateGroup) = mergeGroups(listOf(group))

    fun mergeAutomatic() = mergeGroups(state.value.automatic)

    private fun mergeGroups(groups: List<DuplicateGroup>) {
        if (local.value.busy || groups.isEmpty()) return
        val current = state.value
        local.update { it.copy(busy = true, outcome = null) }
        viewModelScope.launch {
            var exercises = 0
            var sets = 0
            var workouts = 0
            val outcome = try {
                groups.forEach { group ->
                    val keepId = current.keepOf(group)
                    group.members.filter { it.id != keepId }.forEach { drop: Exercise ->
                        val r = merger.merge(drop.id, keepId)
                        exercises++
                        sets += r.sets
                        workouts += r.workouts
                    }
                }
                MergeOutcome.Done(exercises, sets, workouts)
            } catch (e: MergeBlockedException) {
                MergeOutcome.Blocked(exercises)
            } catch (e: Exception) {
                // Each merge is one transaction: those done stay done, the failed one left nothing half-way.
                MergeOutcome.Failed(e.message ?: e.javaClass.simpleName, exercises)
            }
            usage.value = merger.usage()
            local.update { it.copy(busy = false, outcome = outcome) }
        }
    }
}
