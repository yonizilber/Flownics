package com.yonizilber.flownics.feature.library.duplicates

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.selection.selectable
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.ArrowBack
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ElevatedCard
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedCard
import androidx.compose.material3.RadioButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.unit.dp
import androidx.hilt.navigation.compose.hiltViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.yonizilber.flownics.R
import com.yonizilber.flownics.domain.library.DuplicateGroup
import com.yonizilber.flownics.domain.library.DuplicateKind
import com.yonizilber.flownics.ui.component.labelRes

/**
 * Exercises that look entered twice, with the one to keep suggested in each group. Groups with the
 * same name and the same way of measuring merge all at once; the rest one by one, after a look.
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun DuplicatesScreen(
    onBack: () -> Unit,
    onOpenExercise: (Long) -> Unit,
    viewModel: DuplicatesViewModel = hiltViewModel(),
) {
    val state by viewModel.state.collectAsStateWithLifecycle()
    var confirm by remember { mutableStateOf<List<DuplicateGroup>?>(null) }

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text(stringResource(R.string.dup_title)) },
                navigationIcon = {
                    IconButton(onClick = onBack) {
                        Icon(Icons.AutoMirrored.Outlined.ArrowBack, contentDescription = stringResource(R.string.action_back))
                    }
                },
            )
        },
    ) { padding ->
        if (state.loading) {
            Box(Modifier.padding(padding).fillMaxSize(), contentAlignment = Alignment.Center) { CircularProgressIndicator() }
            return@Scaffold
        }
        LazyColumn(
            modifier = Modifier.padding(padding).fillMaxSize(),
            contentPadding = PaddingValues(16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            item {
                Text(stringResource(R.string.dup_explain), style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
            state.outcome?.let { outcome ->
                item { OutcomeCard(outcome, viewModel::dismissOutcome) }
            }
            if (state.groups.isEmpty()) {
                item { Text(stringResource(R.string.dup_none), style = MaterialTheme.typography.bodyLarge, modifier = Modifier.padding(vertical = 24.dp)) }
            }
            val automatic = state.automatic
            if (automatic.isNotEmpty()) {
                item {
                    ElevatedCard(Modifier.fillMaxWidth()) {
                        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                            Text(pluralStringResource(R.plurals.dup_auto_title, automatic.size, automatic.size), style = MaterialTheme.typography.titleMedium)
                            Text(stringResource(R.string.dup_auto_body), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                            Button(onClick = { confirm = automatic }, enabled = !state.busy) { Text(stringResource(R.string.dup_merge_all)) }
                        }
                    }
                }
            }
            listOf(DuplicateKind.SAME_NAME, DuplicateKind.SIMILAR).forEach { kind ->
                val groups = state.groups.filter { it.kind == kind }
                if (groups.isNotEmpty()) {
                    item {
                        Text(
                            stringResource(if (kind == DuplicateKind.SAME_NAME) R.string.dup_same_name else R.string.dup_similar),
                            style = MaterialTheme.typography.titleSmall,
                            color = MaterialTheme.colorScheme.primary,
                            modifier = Modifier.padding(top = 8.dp),
                        )
                    }
                    items(groups, key = { it.key }) { group ->
                        GroupCard(
                            group = group,
                            state = state,
                            onChoose = { id -> viewModel.choose(group, id) },
                            onMerge = { confirm = listOf(group) },
                            onNotDuplicates = { viewModel.notDuplicates(group) },
                            onOpenExercise = onOpenExercise,
                        )
                    }
                }
            }
        }
    }

    confirm?.let { groups ->
        val drops = groups.sumOf { it.members.size - 1 }
        AlertDialog(
            onDismissRequest = { confirm = null },
            title = { Text(pluralStringResource(R.plurals.dup_confirm_title, drops, drops)) },
            text = {
                val lines = groups.joinToString("\n") { g ->
                    val keep = g.members.first { it.id == state.keepOf(g) }
                    "• " + g.members.filter { it.id != keep.id }.joinToString(", ") { it.name } + " → " + keep.name
                }
                Text(lines + "\n\n" + stringResource(R.string.dup_confirm_body))
            },
            confirmButton = {
                TextButton(onClick = {
                    confirm = null
                    if (groups.size == 1) viewModel.merge(groups.single()) else viewModel.mergeAutomatic()
                }) { Text(stringResource(R.string.dup_merge)) }
            },
            dismissButton = { TextButton(onClick = { confirm = null }) { Text(stringResource(R.string.cancel)) } },
        )
    }
}

@Composable
private fun OutcomeCard(outcome: MergeOutcome, onDismiss: () -> Unit) {
    val (text, error) = when (outcome) {
        is MergeOutcome.Done -> pluralStringResource(R.plurals.dup_done, outcome.exercises, outcome.exercises, outcome.sets, outcome.workouts) to false
        is MergeOutcome.Blocked -> stringResource(R.string.dup_blocked, outcome.done) to true
        is MergeOutcome.Failed -> stringResource(R.string.dup_failed, outcome.done, outcome.message) to true
    }
    OutlinedCard(Modifier.fillMaxWidth()) {
        Row(Modifier.padding(start = 16.dp, top = 8.dp, bottom = 8.dp), verticalAlignment = Alignment.CenterVertically) {
            Text(
                text,
                style = MaterialTheme.typography.bodyMedium,
                color = if (error) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.onSurface,
                modifier = Modifier.weight(1f),
            )
            TextButton(onClick = onDismiss) { Text(stringResource(R.string.dup_ok)) }
        }
    }
}

@Composable
private fun GroupCard(
    group: DuplicateGroup,
    state: DuplicatesUiState,
    onChoose: (Long) -> Unit,
    onMerge: () -> Unit,
    onNotDuplicates: () -> Unit,
    onOpenExercise: (Long) -> Unit,
) {
    val keepId = state.keepOf(group)
    OutlinedCard(Modifier.fillMaxWidth()) {
        Column(Modifier.padding(vertical = 8.dp)) {
            Text(
                stringResource(R.string.dup_keep_which),
                style = MaterialTheme.typography.labelMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                modifier = Modifier.padding(horizontal = 16.dp),
            )
            group.members.forEach { e ->
                val use = state.usage[e.id]
                Row(
                    Modifier
                        .fillMaxWidth()
                        .selectable(selected = e.id == keepId, role = Role.RadioButton, onClick = { onChoose(e.id) })
                        .padding(horizontal = 8.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    RadioButton(selected = e.id == keepId, onClick = null)
                    Column(Modifier.weight(1f).padding(vertical = 6.dp)) {
                        Text(e.name, style = MaterialTheme.typography.bodyLarge)
                        val parts = listOfNotNull(
                            stringResource(e.measureMode.labelRes),
                            pluralStringResource(R.plurals.dup_sets, use?.sets ?: 0, use?.sets ?: 0),
                            pluralStringResource(R.plurals.dup_workouts, use?.workouts ?: 0, use?.workouts ?: 0),
                            state.styleOf[e.id]?.let { stringResource(R.string.dup_style_of, it) },
                        )
                        Text(parts.joinToString(" · "), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                    TextButton(onClick = { onOpenExercise(e.id) }) { Text(stringResource(R.string.dup_open)) }
                }
            }
            if (group.modesDiffer) {
                Text(
                    stringResource(R.string.dup_modes_differ),
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.error,
                    modifier = Modifier.padding(horizontal = 16.dp, vertical = 4.dp),
                )
            }
            Row(Modifier.fillMaxWidth().padding(horizontal = 8.dp), horizontalArrangement = Arrangement.End) {
                TextButton(onClick = onNotDuplicates, enabled = !state.busy) { Text(stringResource(R.string.dup_not_duplicates)) }
                FilledTonalButton(onClick = onMerge, enabled = !state.busy) { Text(stringResource(R.string.dup_merge)) }
            }
        }
    }
}
