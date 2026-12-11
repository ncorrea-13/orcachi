package com.orcachi.orquita

import android.content.Context
import android.media.MediaRecorder
import android.util.Log
import java.net.InetSocketAddress
import java.net.Proxy
import java.net.URI

data class AppConfig(
    val hosts: List<String>,
    val proxy: Proxy?,
    val token: String,
    val audioSource: Int,
)

/**
 * Defaults de compilación (BuildConfig, salen de las ORCACHI_* del build) y overrides guardados.
 * Un override vacío es válido: `proxy=""` desactiva el proxy aunque el build traiga uno.
 */
object ConfigStore {
    private const val PREFS = "orquita"

    fun load(context: Context): AppConfig {
        val prefs = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
        fun value(key: String, default: String) = prefs.getString(key, null) ?: default
        return AppConfig(
            hosts = parseHosts(value("hosts", BuildConfig.DEFAULT_HOSTS)),
            proxy = parseProxy(value("proxy", BuildConfig.DEFAULT_PROXY)),
            token = value("token", BuildConfig.DEFAULT_TOKEN),
            audioSource = parseSource(value("source", BuildConfig.DEFAULT_AUDIO_SOURCE)),
        )
    }

    fun update(context: Context, values: Map<String, String?>, reset: Boolean) {
        val edit = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit()
        if (reset) edit.clear()
        for ((key, value) in values) if (value != null) edit.putString(key, value)
        edit.apply()
    }

    fun parseHosts(raw: String): List<String> =
        raw.split(',').map { it.trim() }.filter { it.isNotEmpty() }

    fun parseProxy(raw: String): Proxy? {
        val spec = raw.trim()
        if (spec.isEmpty()) return null
        return try {
            val uri = URI(spec)
            require(uri.scheme.equals("socks5", ignoreCase = true) && uri.host != null && uri.port > 0)
            Proxy(Proxy.Type.SOCKS, InetSocketAddress.createUnresolved(uri.host, uri.port))
        } catch (e: Exception) {
            Log.w(TAG, "proxy ignorado, se espera socks5://host:puerto (recibido: $spec)")
            null
        }
    }

    fun parseSource(raw: String): Int = when (raw.trim().lowercase()) {
        "voice_recognition", "vr" -> MediaRecorder.AudioSource.VOICE_RECOGNITION
        "unprocessed" -> MediaRecorder.AudioSource.UNPROCESSED
        "camcorder" -> MediaRecorder.AudioSource.CAMCORDER
        else -> MediaRecorder.AudioSource.MIC
    }
}

const val TAG = "Orquita"
