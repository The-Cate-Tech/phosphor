// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 Dennis Godowsky
package org.catetech.phosphor.link

import android.app.Application
import android.content.Context
import android.os.Build
import java.io.File

/** When the app stops on an error, what happened is kept in the app's own private
 *  storage (nothing is sent anywhere) and shown once at the next start, so it can be
 *  copied into a bug report. */
object CrashLog {
    private fun file(c: Context) = File(c.filesDir, "last-crash.txt")

    fun install(app: Application) {
        val before = Thread.getDefaultUncaughtExceptionHandler()
        Thread.setDefaultUncaughtExceptionHandler { t, e ->
            try {
                file(app).writeText("Phosphor Link ${app.packageManager
                    .getPackageInfo(app.packageName, 0).versionName} on Android " +
                    "${Build.VERSION.RELEASE} (${Build.MODEL}), thread ${t.name}\n\n" +
                    e.stackTraceToString().take(12_000))
            } catch (_: Throwable) {}
            before?.uncaughtException(t, e)
        }
    }

    /** The last crash, once (it is deleted as it is read). */
    fun take(c: Context): String? {
        val f = file(c)
        if (!f.exists()) return null
        return try { f.readText().also { f.delete() } } catch (_: Exception) { null }
    }
}

class LinkApp : Application() {
    override fun onCreate() {
        super.onCreate()
        CrashLog.install(this)
    }
}
