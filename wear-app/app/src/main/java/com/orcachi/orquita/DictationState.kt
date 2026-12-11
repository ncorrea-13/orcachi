package com.orcachi.orquita

import kotlinx.coroutines.flow.MutableStateFlow
import org.json.JSONObject

enum class Phase { IDLE, CONNECTING, RECORDING, STOPPING, ERROR }

/** El chat de un agente de Orca que se muestra arriba de la cara. `project` es `repo` o `repo/worktree`. */
data class Focus(val id: String?, val project: String?, val title: String?, val state: String?)

/** Una sesión de agente: cada una es un punto en el aro. */
data class Session(val id: String, val project: String?, val title: String?, val state: String?) {
    fun toFocus() = Focus(id, project, title, state)
}

data class Remote(
    val mood: Mood = Mood.IDLE,
    val note: String = "",
    val focus: Focus? = null,
    val sessions: List<Session> = emptyList(),
)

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

    /** Verdadero mientras la sesión actual es de micrófono (mantener apretado) y no un dictado hacia Orca. */
    val micMode = MutableStateFlow(false)

    /** Solo para revisar las caras en un build de debug: `am broadcast ... --es mood sleeping`. */
    val forcedMood = MutableStateFlow<Mood?>(null)

    /** Idem para las travesuras de `idle`: `--es behavior glasses` (`none` la quita). */
    val forcedBehavior = MutableStateFlow<Behavior?>(null)

    fun parseMood(body: String): Mood? =
        runCatching { Mood.parse(JSONObject(body).optString("mood")) }.getOrNull()

    private fun JSONObject.text(key: String): String? = if (isNull(key)) null else optString(key).ifBlank { null }

    fun parseFocus(body: String): Focus? = runCatching {
        val focus = JSONObject(body).optJSONObject("focus") ?: return null
        Focus(focus.text("id"), focus.text("project") ?: focus.text("repo"), focus.text("title"), focus.text("state"))
            .takeIf { it.project != null }
    }.getOrNull()

    fun parseSessions(body: String): List<Session> = runCatching {
        val rows = JSONObject(body).optJSONArray("sessions") ?: return emptyList()
        (0 until rows.length()).mapNotNull { i ->
            val row = rows.optJSONObject(i) ?: return@mapNotNull null
            val id = row.text("id") ?: return@mapNotNull null
            Session(id, row.text("project"), row.text("title"), row.text("state"))
        }
    }.getOrDefault(emptyList())

    /** Aviso breve en el lugar del texto de abajo, por ejemplo "Orca is closed". */
    val toast = MutableStateFlow<String?>(null)

    /** IP:puerto del demonio que respondió por última vez; el cambio de chat lo reutiliza. */
    @Volatile
    var host: String? = null

    fun set(phase: Phase, message: String = "") {
        flow.value = UiState(phase, if (phase == Phase.RECORDING) flow.value.level else 0f, message)
    }

    fun level(value: Float) {
        val current = flow.value
        if (current.phase == Phase.IDLE || current.phase == Phase.ERROR) return
        if (kotlin.math.abs(current.level - value) >= 0.03f) flow.value = current.copy(level = value)
    }
}
