package com.orcachi.orquita

import kotlinx.coroutines.flow.MutableStateFlow
import kotlin.math.abs

/**
 * Qué sesión de agente está elegida en el reloj. Mientras se gira el bisel la elección es local; el demonio y Orca
 * se enteran cuando se deja de girar (ver MainActivity). Pasado un rato sin tocar, vuelve a seguir al demonio.
 */
object Sessions {
    data class View(val sessions: List<Session> = emptyList(), val selected: Int = -1, val direction: Int = 0) {
        val current: Session? get() = sessions.getOrNull(selected)
    }

    val view = MutableStateFlow(View())

    private var userChoice: String? = null
    private var touchedAt = 0L

    /** Llega una respuesta de /status. Respeta lo que el usuario eligió hace poco. */
    fun onRemote(sessions: List<Session>, focusId: String?, now: Long) {
        val keepChoice = userChoice != null && now - touchedAt < HOLD_MS && sessions.any { it.id == userChoice }
        val id = if (keepChoice) userChoice else focusId
        // El demonio manda del más reciente al más viejo; mientras se navega el orden queda quieto para no mover la lista bajo el dedo.
        val before = view.value.sessions.map { it.id }
        val sessions = if (keepChoice && before.isNotEmpty()) {
            sessions.sortedBy { s -> before.indexOf(s.id).let { if (it < 0) Int.MAX_VALUE else it } }
        } else {
            sessions
        }
        val index = sessions.indexOfFirst { it.id == id }.let { if (it >= 0) it else if (sessions.isEmpty()) -1 else 0 }
        view.value = View(sessions, index)
        if (!keepChoice) userChoice = null
    }

    /** Mueve la elección `delta` lugares, dando la vuelta al aro. Devuelve la sesión nueva, o null si no se movió. */
    fun step(delta: Int, now: Long): Session? {
        val current = view.value
        if (current.sessions.size < 2 || current.selected < 0) return null
        val next = Math.floorMod(current.selected + delta, current.sessions.size)
        if (next == current.selected) return null
        userChoice = current.sessions[next].id
        touchedAt = now
        view.value = current.copy(selected = next, direction = if (delta > 0) 1 else -1)
        return current.sessions[next]
    }

    /** Acumula un desplazamiento continuo (bisel o arrastre) y devuelve cuántos pasos enteros completó, con signo. */
    class Accumulator(private val stepSize: () -> Float) {
        private var acc = 0f

        fun add(amount: Float): Int {
            acc += amount
            val size = stepSize()
            var steps = 0
            while (abs(acc) >= size) {
                val sign = if (acc > 0) 1 else -1
                steps += sign
                acc -= sign * size
            }
            return steps
        }

        fun reset() {
            acc = 0f
        }
    }

    private const val HOLD_MS = 8_000L
}
