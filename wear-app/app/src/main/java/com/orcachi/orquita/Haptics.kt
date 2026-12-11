package com.orcachi.orquita

import android.content.Context
import android.os.VibrationEffect
import android.os.VibratorManager

object Haptics {
    /** Un valor es una vibración; varios alternan vibrar y pausar, empezando por vibrar. */
    fun buzz(context: Context, vararg timings: Long) {
        val vibrator = context.getSystemService(VibratorManager::class.java)?.defaultVibrator ?: return
        val effect = if (timings.size == 1) {
            VibrationEffect.createOneShot(timings[0], VibrationEffect.DEFAULT_AMPLITUDE)
        } else {
            VibrationEffect.createWaveform(longArrayOf(0, *timings), -1)
        }
        vibrator.vibrate(effect)
    }
}
