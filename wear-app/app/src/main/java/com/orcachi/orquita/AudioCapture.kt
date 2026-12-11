package com.orcachi.orquita

import android.annotation.SuppressLint
import android.media.AudioFormat
import android.media.AudioRecord
import kotlin.concurrent.thread
import kotlin.math.min
import kotlin.math.sqrt

const val SAMPLE_RATE = 16_000
const val FRAME_MS = 20
const val FRAME_BYTES = SAMPLE_RATE / 1000 * FRAME_MS * 2

/** PCM s16le mono a 16 kHz en frames de 20 ms (640 bytes), más el nivel RMS de cada frame (0..1). */
class AudioCapture(
    private val source: Int,
    private val onFrame: (frame: ByteArray, level: Float) -> Unit,
    private val onError: (String) -> Unit,
) {
    private var record: AudioRecord? = null
    private var worker: Thread? = null

    @Volatile
    private var running = false

    @SuppressLint("MissingPermission") // el permiso lo pide MainActivity antes de arrancar el servicio
    fun start() {
        val minBuffer = AudioRecord.getMinBufferSize(
            SAMPLE_RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT,
        )
        val rec = AudioRecord(
            source, SAMPLE_RATE, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT,
            maxOf(minBuffer, FRAME_BYTES * 8),
        )
        if (rec.state != AudioRecord.STATE_INITIALIZED) {
            rec.release()
            throw IllegalStateException("No se pudo abrir el micrófono")
        }
        record = rec
        rec.startRecording()
        running = true
        worker = thread(name = "orquita-audio", isDaemon = true) { readLoop(rec) }
    }

    private fun readLoop(rec: AudioRecord) {
        val buffer = ByteArray(FRAME_BYTES)
        var filled = 0
        while (running) {
            val read = rec.read(buffer, filled, FRAME_BYTES - filled)
            if (read < 0) {
                if (running) onError("Error de micrófono ($read)")
                break
            }
            filled += read
            if (filled == FRAME_BYTES) {
                onFrame(buffer.copyOf(), level(buffer))
                filled = 0
            }
        }
    }

    /** Idempotente: se puede llamar más de una vez. */
    fun stop() {
        running = false
        worker?.join(300)
        worker = null
        record?.let {
            try {
                it.stop()
            } catch (_: IllegalStateException) {
                // ya estaba detenido
            }
            it.release()
        }
        record = null
    }

    private fun level(frame: ByteArray): Float {
        var sum = 0.0
        var i = 0
        while (i < frame.size) {
            val sample = ((frame[i + 1].toInt() shl 8) or (frame[i].toInt() and 0xFF)).toShort().toInt()
            sum += sample.toDouble() * sample
            i += 2
        }
        val rms = sqrt(sum / (frame.size / 2)) / 32768.0
        return min(1f, (rms * 8).toFloat())
    }
}
