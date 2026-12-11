package com.orcachi.orquita

import android.content.Context
import android.os.VibrationAttributes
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

    /**
     * Aviso de que un agente necesita a una persona. Pulsos largos y a máxima amplitud: los de 80 ms apenas se
     * sienten en la mesa. El uso `ALARM` evita que el modo No molestar del reloj lo calle.
     */
    fun alert(context: Context) {
        val vibrator = context.getSystemService(VibratorManager::class.java)?.defaultVibrator ?: return
        val effect = VibrationEffect.createWaveform(
            longArrayOf(0, 350, 150, 350),
            intArrayOf(0, 255, 0, 255),
            -1,
        )
        vibrator.vibrate(effect, VibrationAttributes.createForUsage(VibrationAttributes.USAGE_ALARM))
    }
}
