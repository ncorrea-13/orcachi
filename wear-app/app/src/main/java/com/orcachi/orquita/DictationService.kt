package com.orcachi.orquita

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.net.wifi.WifiManager
import android.os.PowerManager
import android.util.Log
import androidx.core.content.ContextCompat
import androidx.lifecycle.LifecycleService
import androidx.lifecycle.lifecycleScope
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.TimeoutCancellationException
import kotlinx.coroutines.channels.BufferOverflow
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withTimeout
import kotlinx.coroutines.withTimeoutOrNull
import okhttp3.Request
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import okio.ByteString.Companion.toByteString
import org.json.JSONObject
import java.util.concurrent.TimeUnit

/** El demonio rechazó el WebSocket (el upgrade devolvió un HTTP de error, con `{"error": código}` en el cuerpo). */
private class WsRejected(val code: String?, val detail: String?) : Exception(code ?: detail)

private sealed interface Event {
    data object StopRequested : Event
    data object CancelRequested : Event
    data class Server(val type: String, val state: String?, val code: String?, val detail: String?) : Event
    data class Closed(val reason: String) : Event
}

/**
 * Un toque = una sesión de dictado (PLAN §7.2): abre el micro de inmediato, guarda los primeros frames
 * mientras conecta, los manda cuando el WebSocket abre, y al volver a tocar sigue 500 ms para no cortar el final.
 * El micrófono solo está abierto mientras dura la sesión.
 */
class DictationService : LifecycleService() {
    private var inbox: Channel<Event>? = null
    private var session: Job? = null
    private var wakeLock: PowerManager.WakeLock? = null
    private var wifiLock: WifiManager.WifiLock? = null

    @Volatile
    private var connected = false

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        super.onStartCommand(intent, flags, startId)
        goForeground()
        when (intent?.action) {
            ACTION_TOGGLE -> toggle()
            ACTION_MIC_START -> if (session?.isActive != true) toggle(mic = true)
            ACTION_CANCEL -> cancel()
        }
        return START_NOT_STICKY
    }

    private fun toggle(mic: Boolean = false) {
        val running = session?.isActive == true
        if (!running) {
            session = lifecycleScope.launch {
                try {
                    DictationState.micMode.value = mic
                    runSession(ConfigStore.load(applicationContext), mic)
                } finally {
                    DictationState.micMode.value = false
                    // Si la sesión se cortó desde afuera, la pantalla no puede quedar en "grabando".
                    val phase = DictationState.flow.value.phase
                    if (phase != Phase.IDLE && phase != Phase.ERROR) DictationState.set(Phase.IDLE)
                    releaseLocks()
                    stopForeground(STOP_FOREGROUND_REMOVE)
                    stopSelf()
                }
            }
            return
        }
        when (DictationState.flow.value.phase) {
            Phase.CONNECTING, Phase.RECORDING -> inbox?.trySend(Event.StopRequested)
            else -> Unit
        }
    }

    /** Botón de atrás: descarta el dictado. Antes de que abra el WebSocket no hay nada en el demonio que cancelar. */
    private fun cancel() {
        val job = session
        if (job == null || !job.isActive) {
            stopForeground(STOP_FOREGROUND_REMOVE)
            stopSelf()
            return
        }
        when (DictationState.flow.value.phase) {
            Phase.CONNECTING -> if (connected) inbox?.trySend(Event.CancelRequested) else job.cancel()
            Phase.RECORDING -> inbox?.trySend(Event.CancelRequested)
            else -> Unit
        }
    }

    private suspend fun runSession(cfg: AppConfig, mic: Boolean) {
        connected = false
        val events = Channel<Event>(Channel.UNLIMITED)
        inbox = events
        // El dictado guarda 5 s mientras conecta; el micrófono en vivo solo 100 ms, o esa demora quedaría fija en la llamada.
        val frames = Channel<ByteArray>(if (mic) MIC_PREROLL_FRAMES else MAX_PREROLL_FRAMES, BufferOverflow.DROP_OLDEST)
        val capture = AudioCapture(
            cfg.audioSource,
            onFrame = { frame, level ->
                frames.trySend(frame)
                DictationState.level(level)
            },
            onError = { reason -> events.trySend(Event.Closed(reason)) },
        )
        var ws: WebSocket? = null
        var sender: Job? = null
        try {
            DictationState.set(Phase.CONNECTING)
            acquireLocks(mic)
            capture.start()

            val client = Net.client(cfg)
            val host = when (val pick = Net.pickHost(client, cfg)) {
                is Pick.Found -> pick.host
                is Pick.Rejected -> return fail(pick.message)
                Pick.Unreachable -> return fail("No connection")
            }

            val opened = CompletableDeferred<Unit>()
            val request = Request.Builder()
                .url("http://$host/audio")
                .header("Authorization", "Bearer ${cfg.token}")
                .build()
            val socket = client.newBuilder().readTimeout(0, TimeUnit.MILLISECONDS)
                .pingInterval(15, TimeUnit.SECONDS).build()
                .newWebSocket(request, listener(events, opened))
            ws = socket
            withTimeout(OPEN_TIMEOUT_MS) { opened.await() }
            socket.send(if (mic) HELLO_MIC else HELLO)
            connected = true
            Log.i(TAG, "connected to $host")

            sender = lifecycleScope.launch(Dispatchers.IO) {
                for (frame in frames) {
                    // Con la conexión atrasada es mejor perder audio que acumular segundos de retraso.
                    if (socket.queueSize() < MAX_QUEUE_BYTES) socket.send(frame.toByteString())
                }
            }
            awaitOutcome(events, capture, frames, sender, socket)
        } catch (e: TimeoutCancellationException) {
            fail("No connection")
        } catch (e: CancellationException) {
            throw e
        } catch (e: WsRejected) {
            fail(describe(e.code, e.detail))
        } catch (e: Exception) {
            Log.w(TAG, "session failed", e)
            fail(e.message ?: "Error")
        } finally {
            capture.stop()
            frames.close()
            sender?.cancel()
            ws?.close(1000, null)
            inbox = null
            connected = false
        }
    }

    private suspend fun awaitOutcome(
        events: Channel<Event>,
        capture: AudioCapture,
        frames: Channel<ByteArray>,
        sender: Job,
        ws: WebSocket,
    ) {
        var stopping = false
        var cancelling = false
        var deadline = now() + RECORDING_TIMEOUT_MS
        while (true) {
            val event = withTimeoutOrNull(maxOf(1L, deadline - now())) { events.receive() }
                ?: return if (cancelling) DictationState.set(Phase.IDLE) else fail(if (stopping) "Daemon did not confirm the stop" else "Daemon did not respond")
            when (event) {
                Event.CancelRequested -> if (!stopping && !cancelling) {
                    cancelling = true
                    // Se descarta: sin cola de 500 ms y sin esperar a que termine de sonar lo ya enviado.
                    capture.stop()
                    frames.close()
                    sender.cancel()
                    ws.send(CANCEL)
                    DictationState.set(Phase.IDLE)
                    buzz(40, 60, 40)
                    deadline = now() + CANCEL_TIMEOUT_MS
                }
                Event.StopRequested -> if (!stopping && !cancelling) {
                    stopping = true
                    DictationState.set(Phase.STOPPING)
                    delay(TAIL_MS)
                    capture.stop()
                    frames.close()
                    sender.join()
                    ws.send(STOP)
                    deadline = now() + STOP_TIMEOUT_MS
                }
                is Event.Server -> when {
                    event.type == "state" && event.state == "recording" && !stopping && !cancelling -> {
                        DictationState.set(Phase.RECORDING)
                        buzz(60)
                        deadline = Long.MAX_VALUE / 2
                    }
                    event.type == "state" && event.state == "idle" -> {
                        DictationState.set(Phase.IDLE)
                        if (!cancelling) buzz(150)
                        return
                    }
                    event.type == "error" -> return fail(describe(event.code, event.detail))
                }
                is Event.Closed -> return if (cancelling) DictationState.set(Phase.IDLE) else fail(if (stopping) "Stop not confirmed" else "Connection lost")
            }
        }
    }

    private fun listener(events: Channel<Event>, opened: CompletableDeferred<Unit>) = object : WebSocketListener() {
        override fun onOpen(webSocket: WebSocket, response: Response) {
            opened.complete(Unit)
        }

        override fun onMessage(webSocket: WebSocket, text: String) {
            val json = runCatching { JSONObject(text) }.getOrNull() ?: return
            events.trySend(
                Event.Server(
                    json.optString("type"),
                    json.optString("state").ifEmpty { null },
                    json.optString("code").ifEmpty { null },
                    json.optString("detail").ifEmpty { null },
                ),
            )
        }

        override fun onClosing(webSocket: WebSocket, code: Int, reason: String) {
            events.trySend(Event.Closed("cerrado por el demonio ($code)"))
            webSocket.close(1000, null)
        }

        override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) {
            val rejection = response?.let { rejection(it) }
            opened.completeExceptionally(rejection ?: t)
            events.trySend(Event.Closed(t.message ?: "falla de red"))
        }

        private fun rejection(response: Response): WsRejected {
            val json = runCatching { JSONObject(response.body.string()) }.getOrNull()
            val code = json?.optString("error")?.ifEmpty { null } ?: when (response.code) {
                401 -> "unauthorized"
                403 -> "forbidden"
                else -> null
            }
            Log.w(TAG, "daemon rejected the WebSocket: HTTP ${response.code} $code ${json?.optString("detail").orEmpty()}")
            return WsRejected(code, json?.optString("detail")?.ifEmpty { null })
        }
    }

    private fun describe(code: String?, detail: String?): String = describeError(code, detail)

    private fun fail(message: String) {
        Log.w(TAG, "error: $message")
        DictationState.set(Phase.ERROR, message)
        buzz(80, 100, 80)
    }

    private fun now() = System.currentTimeMillis()

    private fun buzz(vararg timings: Long) = Haptics.buzz(this, *timings)

    private fun goForeground() {
        val manager = getSystemService(NotificationManager::class.java)
        manager.createNotificationChannel(
            NotificationChannel(CHANNEL, "Dictation", NotificationManager.IMPORTANCE_LOW),
        )
        val notification = Notification.Builder(this, CHANNEL)
            .setSmallIcon(android.R.drawable.ic_btn_speak_now)
            .setContentTitle("Orquita")
            .setContentText("Dictating")
            .setOngoing(true)
            .build()
        startForeground(NOTIFICATION_ID, notification, ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE)
    }

    private fun acquireLocks(mic: Boolean) {
        wakeLock = getSystemService(PowerManager::class.java)
            .newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "orquita:dictation")
            // El micrófono puede quedar abierto horas: sin límite, se suelta al cerrar la sesión (releaseLocks).
            .apply { setReferenceCounted(false); if (mic) acquire() else acquire(WAKE_LOCK_MS) }
        // Con la pantalla apagada el Wi-Fi del reloj entra en ahorro y la latencia se dispara (PLAN §5.0).
        wifiLock = getSystemService(WifiManager::class.java)
            ?.createWifiLock(WifiManager.WIFI_MODE_FULL_LOW_LATENCY, "orquita:dictation")
            ?.apply { setReferenceCounted(false); acquire() }
    }

    private fun releaseLocks() {
        wakeLock?.takeIf { it.isHeld }?.release()
        wifiLock?.takeIf { it.isHeld }?.release()
        wakeLock = null
        wifiLock = null
    }

    companion object {
        private const val ACTION_TOGGLE = "com.orcachi.orquita.TOGGLE"
        private const val ACTION_CANCEL = "com.orcachi.orquita.CANCEL"
        private const val ACTION_MIC_START = "com.orcachi.orquita.MIC_START"
        private const val CHANNEL = "dictation"
        private const val NOTIFICATION_ID = 1
        private const val HELLO = """{"type":"hello","format":"s16le","rate":16000,"channels":1}"""
        private const val HELLO_MIC = """{"type":"hello","format":"s16le","rate":16000,"channels":1,"mode":"mic"}"""
        private const val STOP = """{"type":"stop"}"""
        private const val CANCEL = """{"type":"cancel"}"""
        private const val CANCEL_TIMEOUT_MS = 5_000L
        private const val MIC_PREROLL_FRAMES = 5
        private const val MAX_PREROLL_FRAMES = 250 // 5 s de audio guardado mientras se conecta
        private const val MAX_QUEUE_BYTES = 128 * 1024L
        private const val OPEN_TIMEOUT_MS = 3_000L
        private const val RECORDING_TIMEOUT_MS = 6_000L
        private const val STOP_TIMEOUT_MS = 12_000L
        private const val TAIL_MS = 500L
        private const val WAKE_LOCK_MS = 10 * 60 * 1000L

        fun cancel(context: Context) {
            val intent = Intent(context, DictationService::class.java).setAction(ACTION_CANCEL)
            ContextCompat.startForegroundService(context, intent)
        }

        fun micStart(context: Context) {
            val intent = Intent(context, DictationService::class.java).setAction(ACTION_MIC_START)
            ContextCompat.startForegroundService(context, intent)
        }

        fun toggle(context: Context) {
            val intent = Intent(context, DictationService::class.java).setAction(ACTION_TOGGLE)
            ContextCompat.startForegroundService(context, intent)
        }
    }
}
