package com.yonizilber.flownics.data.garmin

import android.content.Context
import androidx.work.BackoffPolicy
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.ExistingWorkPolicy
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import dagger.hilt.EntryPoint
import dagger.hilt.InstallIn
import dagger.hilt.android.EntryPointAccessors
import dagger.hilt.components.SingletonComponent
import java.util.concurrent.TimeUnit

/**
 * Syncs Garmin in the background every few hours, when there's a network, so a run shows up in
 * the journal (and joins its workout or plan) without opening the app. Android decides the exact
 * time; it may wait longer to save battery. A failure is kept and shown in the Garmin settings.
 *
 * The same work also carries a long history (say 730 days: ~2,200 all-day requests and every
 * activity) to the end: while
 * requests are left, or the network dropped, it asks Android to run it again shortly, and each
 * run goes on from the last saved answer. So it doesn't depend on the screen staying open.
 */
class GarminSyncWorker(context: Context, params: WorkerParameters) : CoroutineWorker(context, params) {

    @EntryPoint
    @InstallIn(SingletonComponent::class)
    interface Deps {
        fun garminSync(): GarminSync
    }

    override suspend fun doWork(): Result {
        val sync = EntryPointAccessors.fromApplication(applicationContext, Deps::class.java).garminSync()
        if (!sync.settings.value.hasKey) return Result.success()
        return try {
            val outcome = sync.sync()
            if (outcome.wellness.remaining > 0 || outcome.history.remaining != 0) Result.retry() else Result.success()
        } catch (e: GarminException.Network) {
            Result.retry()
        } catch (e: GarminException) {
            // A refused key or an odd answer won't fix itself by retrying; it is shown in the settings.
            Result.success()
        }
    }

    companion object {
        private const val NAME = "garmin-sync"
        private const val HISTORY = "garmin-history"
        private const val EVERY_HOURS = 3L
        private const val BACKOFF_SECONDS = 30L

        private val online = Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build()

        /** Goes on with the all-day history in the background, now and again until nothing is left. */
        fun continueHistory(context: Context) {
            val request = OneTimeWorkRequestBuilder<GarminSyncWorker>()
                .setConstraints(online)
                .setBackoffCriteria(BackoffPolicy.LINEAR, BACKOFF_SECONDS, TimeUnit.SECONDS)
                .build()
            WorkManager.getInstance(context).enqueueUniqueWork(HISTORY, ExistingWorkPolicy.KEEP, request)
        }

        /** Keeps the periodic sync scheduled while there's a key, and off when there isn't. */
        fun schedule(context: Context, hasKey: Boolean) {
            val work = WorkManager.getInstance(context)
            if (!hasKey) {
                work.cancelUniqueWork(NAME)
                return
            }
            val request = PeriodicWorkRequestBuilder<GarminSyncWorker>(EVERY_HOURS, TimeUnit.HOURS)
                .setConstraints(online)
                .setBackoffCriteria(BackoffPolicy.LINEAR, BACKOFF_SECONDS, TimeUnit.SECONDS)
                .build()
            work.enqueueUniquePeriodicWork(NAME, ExistingPeriodicWorkPolicy.KEEP, request)
        }
    }
}
