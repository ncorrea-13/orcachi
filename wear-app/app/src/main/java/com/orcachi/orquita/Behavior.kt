package com.orcachi.orquita

import kotlin.random.Random

/** Travesuras de Orquita mientras espera ("Tocá para dictar"). `seconds` es lo que dura cada una. */
enum class Behavior(val seconds: Float) {
    GLASSES(5f),
    READING(6f),
    PHONE(5f),
    LOOKING(4f),
    YAWN(3.5f),
    BEAT(3f);

    companion object {
        fun parse(raw: String?): Behavior? = entries.firstOrNull { it.name.equals(raw, ignoreCase = true) }
    }
}

/**
 * Elige una conducta al azar cada 8 a 15 s (la primera, a los 4 a 8 s) y no repite la anterior.
 * Es determinista respecto del tiempo que recibe: se puede llamar en cada fotograma.
 */
class IdleDirector(private val random: Random = Random.Default) {
    private var current: Behavior? = null
    private var last: Behavior? = null
    private var startedAt = 0f
    private var nextAt = -1f

    fun reset() {
        current = null
        nextAt = -1f
    }

    /** La conducta en curso y los segundos que lleva, o `null` si ahora toca la cara normal. */
    fun at(t: Float): Pair<Behavior?, Float> {
        if (nextAt < 0f) nextAt = t + 4f + random.nextFloat() * 4f
        val running = current
        if (running == null) {
            if (t >= nextAt) {
                val pick = Behavior.entries.filter { it != last }.random(random)
                current = pick
                last = pick
                startedAt = t
            }
        } else if (t - startedAt >= running.seconds) {
            current = null
            nextAt = t + 8f + random.nextFloat() * 7f
        }
        val now = current
        return if (now != null) now to (t - startedAt) else null to 0f
    }
}
