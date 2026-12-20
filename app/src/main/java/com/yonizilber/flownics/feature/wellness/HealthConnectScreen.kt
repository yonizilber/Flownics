package com.yonizilber.flownics.feature.wellness

import android.content.Context
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.ArrowBack
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedCard
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import androidx.health.connect.client.HealthConnectClient
import androidx.health.connect.client.PermissionController
import androidx.hilt.navigation.compose.hiltViewModel
import androidx.lifecycle.ViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewModelScope
import com.yonizilber.flownics.R
import com.yonizilber.flownics.data.healthconnect.HealthConnectReader
import com.yonizilber.flownics.domain.healthconnect.OriginResolution
import com.yonizilber.flownics.domain.healthconnect.Resolution
import dagger.hilt.android.lifecycle.HiltViewModel
import dagger.hilt.android.qualifiers.ApplicationContext
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.buildJsonArray
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import java.io.File
import java.time.Duration
import java.time.Instant
import java.time.ZoneId
import javax.inject.Inject

/** What the check found: per app, how finely steps and heart rate are kept; and how far back steps go. */
data class HealthConnectCheck(
    val steps: List<OriginResolution>,
    val heart: List<OriginResolution>,
    /** Days ago -> steps records found on that one day (0 = none, or older than access allows). */
    val history: List<Pair<Int, Int>>,
    val historyFeature: Boolean,
)

data class HealthConnectState(
    val status: Int = HealthConnectClient.SDK_UNAVAILABLE,
    val granted: Set<String> = emptySet(),
    val busy: Boolean = false,
    val check: HealthConnectCheck? = null,
    val error: String? = null,
)

/**
 * Checks what Health Connect holds: which apps write steps and heart rate there, and how finely.
 * The answer decides whether all-day walking can come from there. The summary is also kept in the
 * app's own files (health_connect_check.json) for the model work on the computer; no readings are kept.
 */
@HiltViewModel
class HealthConnectViewModel @Inject constructor(
    @ApplicationContext private val context: Context,
    val reader: HealthConnectReader,
) : ViewModel() {
    private val _state = MutableStateFlow(HealthConnectState())
    val state: StateFlow<HealthConnectState> = _state.asStateFlow()

    fun refresh() {
        val status = reader.status()
        _state.update { it.copy(status = status) }
        if (status != HealthConnectClient.SDK_AVAILABLE) return
        viewModelScope.launch {
            runCatching { reader.granted() }
                .onSuccess { g -> _state.update { it.copy(granted = g) } }
                .onFailure { e -> _state.update { it.copy(error = e.javaClass.simpleName + ": " + e.message) } }
        }
    }

    fun check() {
        if (_state.value.busy) return
        _state.update { it.copy(busy = true, error = null) }
        viewModelScope.launch {
            try {
                val now = Instant.now()
                val week = now.minus(Duration.ofDays(7))
                val steps = reader.steps(week, now)
                val heart = if (reader.heartPermission in _state.value.granted) reader.heartRate(now.minus(Duration.ofDays(2)), now) else emptyList()
                val history = listOf(30, 90, 365, 700).map { d ->
                    val day = now.minus(Duration.ofDays(d.toLong()))
                    d to reader.steps(day, day.plus(Duration.ofDays(1))).size
                }
                val feature = runCatching { reader.historyFeature() }.getOrDefault(false)
                val check = withContext(Dispatchers.Default) {
                    HealthConnectCheck(Resolution.steps(steps), Resolution.heartRate(heart), history, feature)
                }
                val daily = check.steps.firstOrNull()?.let { Resolution.dailySteps(steps, it.origin, ZoneId.systemDefault()) }.orEmpty()
                withContext(Dispatchers.IO) { File(context.filesDir, FILE).writeText(toJson(check, daily).toString()) }
                _state.update { it.copy(check = check) }
            } catch (e: Exception) {
                _state.update { it.copy(error = e.javaClass.simpleName + ": " + e.message) }
            }
            _state.update { it.copy(busy = false) }
        }
    }

    private fun toJson(c: HealthConnectCheck, daily: Map<java.time.LocalDate, Long>): JsonObject = buildJsonObject {
        put("checkedAt", Instant.now().toString())
        fun list(name: String, l: List<OriginResolution>) = put(name, buildJsonArray {
            l.forEach { r ->
                add(buildJsonObject {
                    put("origin", r.origin); put("items", r.items); put("first", r.first.toString()); put("last", r.last.toString())
                    put("medianSeconds", r.medianSeconds); put("shareUpTo1Min", r.shareUpTo1Min); put("shareUpTo15Min", r.shareUpTo15Min); put("total", r.total)
                })
            }
        })
        list("steps7d", c.steps)
        list("heart2d", c.heart)
        put("history", buildJsonObject { c.history.forEach { (d, n) -> put("${d}d", n) } })
        put("historyFeature", c.historyFeature)
        put("dailySteps", buildJsonObject { daily.forEach { (d, n) -> put(d.toString(), n) } })
    }

    companion object {
        const val FILE = "health_connect_check.json"
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun HealthConnectScreen(onBack: () -> Unit, viewModel: HealthConnectViewModel = hiltViewModel()) {
    val state by viewModel.state.collectAsStateWithLifecycle()
    val ask = rememberLauncherForActivityResult(PermissionController.createRequestPermissionResultContract()) { viewModel.refresh() }
    LaunchedEffect(Unit) { viewModel.refresh() }

    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text(stringResource(R.string.hc_title)) },
                navigationIcon = { IconButton(onClick = onBack) { Icon(Icons.AutoMirrored.Outlined.ArrowBack, contentDescription = stringResource(R.string.action_back)) } },
            )
        },
    ) { innerPadding ->
        Column(
            Modifier.padding(innerPadding).fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            Text(stringResource(R.string.hc_intro), style = MaterialTheme.typography.bodyMedium)
            when (state.status) {
                HealthConnectClient.SDK_AVAILABLE -> {
                    val r = viewModel.reader
                    Text(
                        stringResource(
                            R.string.hc_access,
                            yesNo(r.stepsPermission in state.granted), yesNo(r.heartPermission in state.granted), yesNo(r.historyPermission in state.granted),
                        ),
                        style = MaterialTheme.typography.bodyMedium,
                    )
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                        OutlinedButton(onClick = { ask.launch(r.permissions) }) { Text(stringResource(R.string.hc_grant)) }
                        Button(onClick = viewModel::check, enabled = !state.busy && r.stepsPermission in state.granted) { Text(stringResource(R.string.hc_check)) }
                        if (state.busy) CircularProgressIndicator(Modifier.size(20.dp), strokeWidth = 2.dp)
                    }
                }
                HealthConnectClient.SDK_UNAVAILABLE_PROVIDER_UPDATE_REQUIRED -> Text(stringResource(R.string.hc_update), color = MaterialTheme.colorScheme.error)
                else -> Text(stringResource(R.string.hc_unavailable), color = MaterialTheme.colorScheme.error)
            }
            state.error?.let { Text(it, color = MaterialTheme.colorScheme.error) }
            state.check?.let { c ->
                Text(stringResource(R.string.hc_steps_title), style = MaterialTheme.typography.titleMedium)
                if (c.steps.isEmpty()) Text(stringResource(R.string.hc_none), color = MaterialTheme.colorScheme.error)
                c.steps.forEach { OriginCard(it, steps = true) }
                Text(stringResource(R.string.hc_heart_title), style = MaterialTheme.typography.titleMedium)
                if (c.heart.isEmpty()) Text(stringResource(R.string.hc_none), color = MaterialTheme.colorScheme.error)
                c.heart.forEach { OriginCard(it, steps = false) }
                Text(stringResource(R.string.hc_history_title), style = MaterialTheme.typography.titleMedium)
                c.history.forEach { (d, n) -> Text(stringResource(R.string.hc_history_row, d, n), style = MaterialTheme.typography.bodyMedium) }
                if (!c.historyFeature) Text(stringResource(R.string.hc_no_history_feature), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                Text(stringResource(R.string.hc_saved), style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        }
    }
}

@Composable
private fun yesNo(b: Boolean) = stringResource(if (b) R.string.hc_yes else R.string.hc_no)

@Composable
private fun OriginCard(r: OriginResolution, steps: Boolean) {
    OutlinedCard {
        Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
            Text(r.origin, style = MaterialTheme.typography.titleSmall)
            Text(
                stringResource(
                    if (steps) R.string.hc_steps_row else R.string.hc_heart_row,
                    r.items, r.medianSeconds, Math.round(100 * r.shareUpTo1Min).toInt(), Math.round(100 * r.shareUpTo15Min).toInt(), r.total,
                ),
                style = MaterialTheme.typography.bodyMedium,
            )
        }
    }
}
