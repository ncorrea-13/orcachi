package com.orcachi.orquita

/** Los ocho estados de Orquita (PLAN §8.3). */
enum class Mood {
    SLEEPING, IDLE, WORKING, WAITING, LISTENING, THINKING, CELEBRATING, ERROR;

    companion object {
        fun parse(raw: String?): Mood? = entries.firstOrNull { it.name.equals(raw, ignoreCase = true) }
    }
}
