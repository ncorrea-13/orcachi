package com.orcachi.orquita

import android.Manifest
import android.content.pm.PackageManager
import android.os.Bundle
import android.os.SystemClock
import android.view.WindowManager
import androidx.activity.ComponentActivity
import androidx.activity.OnBackPressedCallback
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.focusable
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.ui.Modifier
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.input.pointer.PointerEventPass
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.input.rotary.onRotaryScrollEvent
import androidx.core.content.ContextCompat
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.lifecycleScope
import androidx.lifecycle.repeatOnLifecycle
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.collect
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlin.coroutines.coroutineContext
import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.atan2
import kotlin.math.max
import kotlin.math.min

class MainActivity : ComponentActivity() {
    private var focusJob: Job? = null

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        // El reloj está apoyado en el escritorio: mientras la app está abierta la pantalla no se apaga.
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        // El botón de atrás descarta un dictado en curso; con la app en reposo sale como siempre.
        val discard = object : OnBackPressedCallback(false) {
            override fun handleOnBackPressed() = DictationService.cancel(this@MainActivity)
        }
        onBackPressedDispatcher.addCallback(this, discard)
        lifecycleScope.launch {
            DictationState.flow.collect { discard.isEnabled = it.phase == Phase.CONNECTING || it.phase == Phase.RECORDING }
        }
        setContent {
            val permission = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
                if (granted) DictationService.toggle(this) else DictationState.set(Phase.ERROR, "Microphone permission missing")
            }
            OrquitaScreen(
                onTap = {
                    val granted = ContextCompat.checkSelfPermission(this, Manifest.permission.RECORD_AUDIO) ==
                        PackageManager.PERMISSION_GRANTED
                    if (granted) DictationService.toggle(this) else permission.launch(Manifest.permission.RECORD_AUDIO)
                },
                onStep = ::stepSession,
            )
        }
        lifecycleScope.launch {
            // Mientras la pantalla es visible se consulta el estado del demonio; además deja la ruta de red caliente.
            repeatOnLifecycle(Lifecycle.State.STARTED) { pollStatus() }
        }
    }

    /** Mueve la elección y, cuando se deja de girar, le pide al demonio que Orca muestre ese chat. */
    private fun stepSession(delta: Int) {
        val phase = DictationState.flow.value.phase
        if (phase != Phase.IDLE) return
        val chosen = Sessions.step(delta, SystemClock.elapsedRealtime()) ?: return
        Haptics.buzz(applicationContext, TICK_MS)
        focusJob?.cancel()
        focusJob = lifecycleScope.launch {
            delay(SETTLE_MS)
            val host = DictationState.host ?: return@launch
            val cfg = ConfigStore.load(applicationContext)
            val failure = Net.focus(Net.client(cfg), cfg, host, chosen.id)
            if (failure != null) flash(failure)
        }
    }

    private fun flash(message: String) {
        DictationState.toast.value = message
        lifecycleScope.launch {
            delay(TOAST_MS)
            if (DictationState.toast.value == message) DictationState.toast.value = null
        }
    }

    private suspend fun pollStatus() {
        while (coroutineContext.isActive) {
            val cfg = ConfigStore.load(applicationContext)
            val previous = DictationState.remote.value.mood
            val next = when (val pick = Net.pickHost(Net.client(cfg), cfg)) {
                is Pick.Found -> {
                    DictationState.host = pick.host
                    val sessions = DictationState.parseSessions(pick.body)
                    val focus = DictationState.parseFocus(pick.body)
                    Sessions.onRemote(sessions, focus?.id, SystemClock.elapsedRealtime())
                    Remote(DictationState.parseMood(pick.body) ?: Mood.IDLE, focus = focus, sessions = sessions)
                }
                is Pick.Rejected -> Remote(Mood.ERROR, pick.message)
                Pick.Unreachable -> Remote(Mood.ERROR, "No connection")
            }
            DictationState.remote.value = next
            // Una doble vibración avisa que un agente necesita a una persona (PLAN §8.3).
            if (next.mood == Mood.WAITING && previous != Mood.WAITING) Haptics.buzz(applicationContext, 80, 100, 80)
            delay(POLL_MS)
        }
    }

    private companion object {
        const val POLL_MS = 3_000L
        const val SETTLE_MS = 700L
        const val TOAST_MS = 2_500L
        const val TICK_MS = 12L
    }
}

// Un detent del bisel entrega un valor grande: se cuenta como un paso, sin importar su magnitud.
private const val ROTARY_COOLDOWN_MS = 50L
private const val TWO_FINGER_SWIPE_PX = 70f

@Composable
private fun OrquitaScreen(onTap: () -> Unit, onStep: (Int) -> Unit) {
    val ui by DictationState.flow.collectAsStateWithLifecycle()
    val remote by DictationState.remote.collectAsStateWithLifecycle()
    val forced by DictationState.forcedMood.collectAsStateWithLifecycle()
    val forcedBehavior by DictationState.forcedBehavior.collectAsStateWithLifecycle()
    val sessions by Sessions.view.collectAsStateWithLifecycle()
    val toast by DictationState.toast.collectAsStateWithLifecycle()

    // Durante un dictado manda lo que pasa en el reloj; fuera de él, lo que informa el demonio.
    val mood = forced ?: if (forcedBehavior != null) Mood.IDLE else when (ui.phase) {
        Phase.RECORDING -> Mood.LISTENING
        Phase.STOPPING -> Mood.THINKING
        Phase.ERROR -> Mood.ERROR
        Phase.CONNECTING, Phase.IDLE -> remote.mood
    }
    val caption = toast ?: if (forced != null) forced?.name?.lowercase().orEmpty() else if (forcedBehavior != null) "Tap to dictate" else when (ui.phase) {
        Phase.CONNECTING -> "Connecting…"
        Phase.RECORDING -> "Listening"
        Phase.STOPPING -> "Transcribing…"
        Phase.ERROR -> ui.message.ifEmpty { "Error" }
        Phase.IDLE -> when (remote.mood) {
            Mood.ERROR -> remote.note.ifEmpty { "No connection" }
            Mood.SLEEPING -> "Orca unavailable"
            else -> "Tap to dictate"
        }
    }

    val browsing = forced == null && ui.phase == Phase.IDLE
    // El chat de arriba es el elegido en el reloj, aunque Orca todavía no lo haya mostrado.
    val label = if (browsing) sessions.current?.toFocus() ?: remote.focus else null
    val dots = if (browsing) sessions.sessions.mapIndexed { i, s -> Dot(s.state, i == sessions.selected) } else emptyList()

    val currentOnTap by rememberUpdatedState(onTap)
    val currentOnStep by rememberUpdatedState(onStep)
    val sessionCount by rememberUpdatedState(sessions.sessions.size)
    val focusRequester = remember { FocusRequester() }
    LaunchedEffect(Unit) { focusRequester.requestFocus() }
    val lastRotary = remember { longArrayOf(0L) }

    Box(
        modifier = Modifier
            .fillMaxSize()
            .background(Color.Black)
            // Bisel: un detent mueve la elección; sentido horario = siguiente.
            .onRotaryScrollEvent { event ->
                val now = SystemClock.uptimeMillis()
                if (event.verticalScrollPixels != 0f && now - lastRotary[0] >= ROTARY_COOLDOWN_MS) {
                    lastRotary[0] = now
                    currentOnStep(if (event.verticalScrollPixels > 0f) 1 else -1)
                }
                true
            }
            .focusRequester(focusRequester)
            .focusable()
            .pointerInput(Unit) {
                val slop = viewConfiguration.touchSlop
                awaitEachGesture {
                    val down = awaitFirstDown(requireUnconsumed = false)
                    val center = Offset(size.width / 2f, size.height / 2f)
                    val ringStart = min(size.width, size.height) / 2f * 0.72f
                    val onRing = (down.position - center).getDistance() >= ringStart
                    // Cada punto ocupa 360/n grados; entre 30 y 60 para que ni sea inmanejable ni exija media vuelta.
                    val degreesPerStep = (360f / max(sessionCount, 1)).coerceIn(30f, 60f)
                    val arc = Sessions.Accumulator { degreesPerStep }
                    var lastAngle = angleOf(down.position - center)
                    var moved = false
                    var twoFingerStart: Float? = null
                    var twoFingerDone = false
                    while (true) {
                        val event = awaitPointerEvent(PointerEventPass.Main)
                        val pressed = event.changes.filter { it.pressed }
                        if (pressed.isEmpty()) break
                        if (pressed.size >= 2) {
                            moved = true
                            val x = pressed.map { it.position.x }.average().toFloat()
                            val start = twoFingerStart ?: x.also { twoFingerStart = it }
                            if (!twoFingerDone && abs(x - start) >= TWO_FINGER_SWIPE_PX) {
                                twoFingerDone = true
                                // Deslizar hacia la izquierda avanza, como pasar una página.
                                currentOnStep(if (x < start) 1 else -1)
                            }
                            event.changes.forEach { it.consume() }
                        } else if (onRing && twoFingerStart == null) {
                            val p = pressed[0]
                            val angle = angleOf(p.position - center)
                            val delta = wrapDegrees(angle - lastAngle)
                            lastAngle = angle
                            if ((p.position - down.position).getDistance() > slop) moved = true
                            if (moved) {
                                val steps = arc.add(delta)
                                if (steps != 0) currentOnStep(steps)
                                p.consume()
                            }
                        } else if ((pressed[0].position - down.position).getDistance() > slop) {
                            moved = true
                        }
                    }
                    if (!moved) currentOnTap()
                }
            },
    ) {
        OrquitaFace(
            label = label,
            dots = dots,
            mood = mood,
            level = ui.level,
            caption = caption,
            // Las travesuras solo se juegan cuando está lista para dictar y el demonio está bien.
            playful = forced == null && ui.phase == Phase.IDLE && remote.mood == Mood.IDLE,
            forcedBehavior = forcedBehavior,
            modifier = Modifier.fillMaxSize(),
        )
    }
}

/** Ángulo en grados, 0 a la derecha y creciendo en sentido horario (el eje y de la pantalla apunta hacia abajo). */
private fun angleOf(v: Offset): Float = (atan2(v.y, v.x) * 180f / PI.toFloat())

private fun wrapDegrees(d: Float): Float = when {
    d > 180f -> d - 360f
    d < -180f -> d + 360f
    else -> d
}
