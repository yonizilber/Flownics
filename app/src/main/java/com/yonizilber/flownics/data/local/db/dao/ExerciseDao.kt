package com.yonizilber.flownics.data.local.db.dao

import androidx.room.Dao
import androidx.room.Insert
import androidx.room.Query
import androidx.room.Update
import com.yonizilber.flownics.data.local.db.entity.ExerciseEntity
import com.yonizilber.flownics.data.local.db.entity.TagInfoEntity
import androidx.room.Upsert
import kotlinx.coroutines.flow.Flow

@Dao
interface ExerciseDao {
    @Query("SELECT * FROM exercises")
    fun observeAll(): Flow<List<ExerciseEntity>>

    @Query("SELECT * FROM exercises WHERE id = :id")
    fun observe(id: Long): Flow<ExerciseEntity?>

    @Query("SELECT * FROM exercises WHERE id = :id")
    suspend fun get(id: Long): ExerciseEntity?

    @Query("SELECT * FROM exercises")
    suspend fun getAllEntities(): List<ExerciseEntity>

    @Query("SELECT mediaJson FROM exercises")
    suspend fun getAllMediaJson(): List<String>

    @Insert
    suspend fun insert(entity: ExerciseEntity): Long

    @Update
    suspend fun update(entity: ExerciseEntity)

    @Query("DELETE FROM exercises WHERE id = :id")
    suspend fun delete(id: Long)

    @Query("UPDATE exercises SET variationOf = :base WHERE id IN (:ids)")
    suspend fun setVariationOf(ids: List<Long>, base: Long?)

    @Query("SELECT id FROM exercises WHERE variationOf = :id")
    suspend fun stylesOf(id: Long): List<Long>

    // ---- Merging one exercise into another: everything pointing at it moves over ----

    @Query("UPDATE set_logs SET exerciseId = :to, exerciseName = :name WHERE exerciseId = :from")
    suspend fun moveLogs(from: Long, to: Long, name: String): Int

    @Query("UPDATE exercise_variations SET exerciseId = :to WHERE exerciseId = :from")
    suspend fun moveVariations(from: Long, to: Long)

    @Query("UPDATE exercise_variations SET addedExerciseId = :to WHERE addedExerciseId = :from")
    suspend fun moveAddedVariations(from: Long, to: Long)

    @Query("UPDATE exercise_ai_notes SET exerciseId = :to WHERE exerciseId = :from")
    suspend fun moveAiNotes(from: Long, to: Long)

    /** Logged (not skipped) sets per exercise. */
    @Query("SELECT exerciseId, COUNT(*) AS sets FROM set_logs WHERE skipped = 0 GROUP BY exerciseId")
    suspend fun setCounts(): List<ExerciseSetCount>

    @Query("SELECT * FROM tag_infos")
    fun observeTagInfos(): Flow<List<TagInfoEntity>>

    @Query("SELECT * FROM tag_infos")
    suspend fun getTagInfos(): List<TagInfoEntity>

    @Upsert
    suspend fun upsertTagInfo(entity: TagInfoEntity)

    @Query("DELETE FROM tag_infos WHERE `key` = :key")
    suspend fun deleteTagInfo(key: String)

    @Query("DELETE FROM tag_infos")
    suspend fun deleteAllTagInfos()
}

data class ExerciseSetCount(val exerciseId: Long, val sets: Int)
