package com.yonizilber.flownics.data.healthconnect

import android.content.Context
import androidx.health.connect.client.HealthConnectClient
import androidx.health.connect.client.HealthConnectFeatures
import androidx.health.connect.client.permission.HealthPermission
import androidx.health.connect.client.records.HeartRateRecord
import androidx.health.connect.client.records.StepsRecord
import androidx.health.connect.client.request.ReadRecordsRequest
import androidx.health.connect.client.time.TimeRangeFilter
import com.yonizilber.flownics.domain.healthconnect.HeartPoint
import com.yonizilber.flownics.domain.healthconnect.StepsSpan
import dagger.hilt.android.qualifiers.ApplicationContext
import java.time.Instant
import javax.inject.Inject
import javax.inject.Singleton

/**
 * Reads steps and heart rate from Android's Health Connect, where other apps (Garmin Connect) may
 * write them. Read only, on this phone; nothing is sent anywhere. Asks only for what it reads.
 */
@Singleton
class HealthConnectReader @Inject constructor(@ApplicationContext private val context: Context) {
    val stepsPermission = HealthPermission.getReadPermission(StepsRecord::class)
    val heartPermission = HealthPermission.getReadPermission(HeartRateRecord::class)
    /** Without it Health Connect gives only the 30 days before access was granted. */
    val historyPermission = HealthPermission.PERMISSION_READ_HEALTH_DATA_HISTORY
    val permissions = setOf(stepsPermission, heartPermission, historyPermission)

    /** [HealthConnectClient.SDK_AVAILABLE], or why not. */
    fun status(): Int = HealthConnectClient.getSdkStatus(context)

    private val client by lazy { HealthConnectClient.getOrCreate(context) }

    suspend fun granted(): Set<String> = client.permissionController.getGrantedPermissions()

    suspend fun historyFeature(): Boolean =
        client.features.getFeatureStatus(HealthConnectFeatures.FEATURE_READ_HEALTH_DATA_HISTORY) == HealthConnectFeatures.FEATURE_STATUS_AVAILABLE

    suspend fun steps(from: Instant, to: Instant): List<StepsSpan> {
        val out = mutableListOf<StepsSpan>()
        var token: String? = null
        do {
            val page = client.readRecords(ReadRecordsRequest(StepsRecord::class, TimeRangeFilter.between(from, to), pageSize = PAGE, pageToken = token))
            page.records.mapTo(out) { StepsSpan(it.startTime, it.endTime, it.count, it.metadata.dataOrigin.packageName) }
            token = page.pageToken
        } while (token != null && out.size < MAX)
        return out
    }

    suspend fun heartRate(from: Instant, to: Instant): List<HeartPoint> {
        val out = mutableListOf<HeartPoint>()
        var token: String? = null
        do {
            val page = client.readRecords(ReadRecordsRequest(HeartRateRecord::class, TimeRangeFilter.between(from, to), pageSize = PAGE, pageToken = token))
            page.records.forEach { r -> r.samples.mapTo(out) { HeartPoint(it.time, it.beatsPerMinute, r.metadata.dataOrigin.packageName) } }
            token = page.pageToken
        } while (token != null && out.size < MAX)
        return out
    }

    companion object {
        const val PROVIDER = "com.google.android.apps.healthdata"
        private const val PAGE = 5000
        private const val MAX = 200_000
    }
}
