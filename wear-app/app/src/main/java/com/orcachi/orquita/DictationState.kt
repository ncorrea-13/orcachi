package com.orcachi.orquita

import kotlinx.coroutines.flow.MutableStateFlow
import org.json.JSONObject

enum class Phase { IDLE, CONNECTING, RECORDING, STOPPING, ERROR }

/** El chat de un agente de Orca que el demonio eligió mostrar. */
data class Focus(val repo: String?, val workspace: String?, val title: String?, val state: String?) {
    /** Primera línea: el proyecto, y el worktree si no es el principal. */
    val project: String?
        get() = repo?.let { r -> if (workspace.isNullOrBlank() || workspace in MAIN_WORKSPACES) r else "$r/$workspace" }

    private companion object {
        val MAIN_WORKSPACES = setOf("main", "master")
    }
}

data class Remote(val mood: Mood = Mood.IDLE, val note: String = "", val focus: Focus? = null)

data class UiState(
    val phase: Phase = Phase.IDLE,
    val level: Float = 0f,
    val message: String = "",
)

/** Estado que el servicio publica y la pantalla observa. */
object DictationState {
    val flow = MutableStateFlow(UiState())

    /** Estado del demonio (`mood` de /status), consultado mientras la app está visible. */
    val remote = MutableStateFlow(Remote())

    /** Solo para revisar las caras en un build de debug: `am broadcast ... --es mood sleeping`. */
    val forcedMood = MutableStateFlow<Mood?>(null)

    /** Idem para las travesuras de `idle`: `--es behavior glasses` (`none` la quita). */
    val forcedBehavior = MutableStateFlow<Behavior?>(null)

    fun parseMood(body: String): Mood? =
        runCatching { Mood.parse(JSONObject(body).optString("mood")) }.getOrNull()

    fun parseFocus(body: String): Focus? = runCatching {
        val focus = JSONObject(body).optJSONObject("focus") ?: return null
        fun text(key: String) = if (focus.isNull(key)) null else focus.optString(key).ifBlank { null }
        Focus(text("repo"), text("workspace"), text("title"), text("state")).takeIf { it.project != null }
    }.getOrNull()

    fun set(phase: Phase, message: String = "") {
        flow.value = UiState(phase, if (phase == Phase.RECORDING) flow.value.level else 0f, message)
    }

    fun level(value: Float) {
        val current = flow.value
        if (current.phase == Phase.IDLE || current.phase == Phase.ERROR) return
        if (kotlin.math.abs(current.level - value) >= 0.03f) flow.value = current.copy(level = value)
    }
}
