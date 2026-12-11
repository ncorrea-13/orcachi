package com.orcachi.orquita

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.util.Log

/**
 * adb shell am broadcast -n com.orcachi.orquita/.ConfigReceiver -a com.orcachi.CONFIG \
 *   --es hosts "100.x.y.z:8765,192.168.1.20:8765" --es proxy "socks5://127.0.0.1:48115" --es token "..."
 * Extras opcionales: source (mic|voice_recognition|unprocessed), --ez reset true para volver a los defaults.
 */
class ConfigReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val values = mapOf(
            "hosts" to intent.getStringExtra("hosts"),
            "proxy" to intent.getStringExtra("proxy"),
            "token" to intent.getStringExtra("token"),
            "source" to intent.getStringExtra("source"),
        )
        ConfigStore.update(context, values, intent.getBooleanExtra("reset", false))
        if (BuildConfig.DEBUG && intent.hasExtra("mood")) {
            DictationState.forcedMood.value = Mood.parse(intent.getStringExtra("mood"))
        }
        if (BuildConfig.DEBUG && intent.hasExtra("behavior")) {
            DictationState.forcedBehavior.value = Behavior.parse(intent.getStringExtra("behavior"))
        }
        val cfg = ConfigStore.load(context)
        // El token no se loguea.
        Log.i(TAG, "config: hosts=${cfg.hosts} proxy=${cfg.proxy} token=${if (cfg.token.isEmpty()) "vacío" else "definido"}")
    }
}
