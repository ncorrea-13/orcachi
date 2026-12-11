package com.orcachi.orquita

/** Texto corto para la pantalla a partir del código de error del demonio (README, "Error codes"). */
fun describeError(code: String?, detail: String? = null): String = when (code) {
    "orca_closed" -> "Orca is closed"
    "screen_locked" -> "Notebook locked"
    "audio_unavailable" -> "Audio unavailable"
    "focus_failed" -> "Could not focus Orca"
    "no_capture" -> "Orca did not start listening"
    "busy" -> "Daemon busy"
    "unauthorized" -> "Token rejected"
    "forbidden" -> "Origin not allowed"
    "bad_hello", "bad_frame" -> "Invalid protocol"
    "session_not_found" -> "That chat is gone"
    "switch_failed" -> "Could not switch chat"
    "switch_unsupported" -> "Cannot switch to that chat"
    "rate_limited" -> "Too fast"
    else -> detail?.takeIf { it.isNotBlank() } ?: code ?: "Daemon error"
}
