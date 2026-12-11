package com.orcachi.orquita

/** Los ocho estados de Orquita (PLAN §8.3) y `MIC`, el del micrófono mientras se mantiene apretada la cara. */
enum class Mood {
    SLEEPING, IDLE, WORKING, WAITING, LISTENING, THINKING, CELEBRATING, ERROR, MIC;

    companion object {
        fun parse(raw: String?): Mood? = entries.firstOrNull { it.name.equals(raw, ignoreCase = true) }
    }
}
