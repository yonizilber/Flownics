package com.yonizilber.flownics.data.local.db.entity

import androidx.room.Entity
import androidx.room.PrimaryKey
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable

// The block/item tree is one JSON column: a template is always loaded and saved whole. The same
// JSON shape is reused by the export file format, so field names here are a compatibility contract.
@Entity(tableName = "workout_templates")
data class WorkoutTemplateEntity(
    @PrimaryKey(autoGenerate = true) val id: Long = 0,
    val name: String,
    val description: String,
    val blocksJson: String,
    // v12: the workout whose exercises fill the rests (see RestFiller).
    val restFillerWorkoutId: Long? = null,
    @androidx.room.ColumnInfo(defaultValue = "1") val restFillerLeftovers: Boolean = true,
    // v13: the other workout's exercises as many times as their sets, rather than once each.
    @androidx.room.ColumnInfo(defaultValue = "0") val restFillerRepeatSets: Boolean = false,
    // v14: active rests wait for the user at zero.
    @androidx.room.ColumnInfo(defaultValue = "1") val confirmActiveRest: Boolean = true,
    // v15: a superset or circuit of the filler workout goes into a rest as a whole round.
    @androidx.room.ColumnInfo(defaultValue = "1") val restFillerRoundsTogether: Boolean = true,
    val createdAtMillis: Long,
    val updatedAtMillis: Long,
)

@Serializable
data class BlockJson(
    val title: String = "",
    val structure: String,
    val rounds: Int = 1,
    val roundRestSeconds: Int = 0,
    val roundActiveRest: ActiveRestJson = ActiveRestJson.None,
    val items: List<ItemJson> = emptyList(),
)

@Serializable
data class ItemJson(
    val exerciseId: Long,
    val sets: Int = 1,
    val reps: Int? = null,
    val seconds: Int? = null,
    val weightKg: Double? = null,
    val distanceMeters: Int? = null,
    val restSeconds: Int = 0,
    val activeRest: ActiveRestJson = ActiveRestJson.None,
    val confirmEnd: Boolean = false,
    val stopwatch: Boolean = false,
)

@Serializable
sealed interface ActiveRestJson {
    @Serializable
    @SerialName("none")
    data object None : ActiveRestJson

    @Serializable
    @SerialName("specific")
    data class Specific(val exerciseId: Long) : ActiveRestJson

    @Serializable
    @SerialName("pool")
    data class Pool(val categories: List<String>, val focus: String) : ActiveRestJson
}
