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
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.tween
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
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
import java.io.IOException
import kotlinx.coroutines.withTimeoutOrNull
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
                onMic = {
                    if (ContextCompat.checkSelfPermission(this, Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED) {
                        DictationService.micStart(this)
                    } else {
                        permission.launch(Manifest.permission.RECORD_AUDIO)
                    }
                },
            )
        }
        lifecycleScope.launch {
            // Mientras la pantalla es visible se consulta el estado del demonio; además deja la ruta de red caliente.
            repeatOnLifecycle(Lifecycle.State.STARTED) { watchStatus() }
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

    /**
     * Mantiene el estado del demonio al día: una consulta a /status elige el host y después escucha /events,
     * que empuja cada cambio. Si el canal se cae, vuelve a empezar.
     */
    private suspend fun watchStatus() {
        var attention: Set<String>? = null

        fun apply(body: String) {
            val sessions = DictationState.parseSessions(body)
            val focus = DictationState.parseFocus(body)
            Sessions.onRemote(sessions, focus?.id, SystemClock.elapsedRealtime())
            DictationState.remote.value = Remote(DictationState.parseMood(body) ?: Mood.IDLE, focus = focus, sessions = sessions)
            // Vibra cuando un agente nuevo, esté o no en foco, empieza a necesitar a una persona (PLAN §8.3).
            val now = sessions.filter { it.state == "waiting" || it.state == "blocked" }.map { it.id }.toSet()
            val before = attention
            attention = now
            if (before != null && (now - before).isNotEmpty()) Haptics.alert(applicationContext)
        }

        while (coroutineContext.isActive) {
            val cfg = ConfigStore.load(applicationContext)
            val client = Net.client(cfg)
            when (val pick = Net.pickHost(client, cfg)) {
                is Pick.Found -> {
                    DictationState.host = pick.host
                    apply(pick.body)
                    val started = SystemClock.elapsedRealtime()
                    try {
                        Net.events(client, cfg, pick.host).collect { apply(it) }
                    } catch (_: IOException) {
                        // se reintenta abajo
                    }
                    if (SystemClock.elapsedRealtime() - started < FLAPPING_MS) delay(RETRY_MS)
                }
                is Pick.Rejected -> {
                    DictationState.remote.value = Remote(Mood.ERROR, pick.message)
                    delay(RETRY_MS)
                }
                Pick.Unreachable -> {
                    DictationState.remote.value = Remote(Mood.ERROR, "No connection")
                    attention = null
                    delay(RETRY_MS)
                }
            }
        }
    }

    private companion object {
        const val RETRY_MS = 3_000L
        const val FLAPPING_MS = 5_000L
        const val SETTLE_MS = 500L
        const val TOAST_MS = 2_500L
        const val TICK_MS = 12L
    }
}

// Un detent del bisel entrega un valor grande: se cuenta como un paso, sin importar su magnitud.
// Un paso cada 350 ms como mucho: una pasada rápida del dedo por el bisel mueve un chat, no cinco.
private const val ROTARY_COOLDOWN_MS = 350L
private const val TWO_FINGER_SWIPE_PX = 110f
private const val SLIDE_MS = 260
private const val HOLD_MS = 450L
private val MIC_PHASES = setOf(Phase.CONNECTING, Phase.RECORDING, Phase.STOPPING)

private enum class HoldOutcome { RELEASED, MOVED }

@Composable
private fun OrquitaScreen(onTap: () -> Unit, onStep: (Int) -> Unit, onMic: () -> Unit) {
    val ui by DictationState.flow.collectAsStateWithLifecycle()
    val remote by DictationState.remote.collectAsStateWithLifecycle()
    val forced by DictationState.forcedMood.collectAsStateWithLifecycle()
    val forcedBehavior by DictationState.forcedBehavior.collectAsStateWithLifecycle()
    val sessions by Sessions.view.collectAsStateWithLifecycle()
    val toast by DictationState.toast.collectAsStateWithLifecycle()
    val mic by DictationState.micMode.collectAsStateWithLifecycle()

    // Durante un dictado manda lo que pasa en el reloj; fuera de él, lo que informa el demonio.
    val mood = forced ?: if (forcedBehavior != null) Mood.IDLE else if (mic && ui.phase in MIC_PHASES) Mood.MIC else when (ui.phase) {
        Phase.RECORDING -> Mood.LISTENING
        Phase.STOPPING -> Mood.THINKING
        Phase.ERROR -> Mood.ERROR
        Phase.CONNECTING, Phase.IDLE -> remote.mood
    }
    val caption = toast ?: if (forced != null) forced?.name?.lowercase().orEmpty() else if (forcedBehavior != null) "Tap to dictate" else if (mic && ui.phase in MIC_PHASES) (if (ui.phase == Phase.CONNECTING) "Connecting…" else "Mic live") else when (ui.phase) {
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
    val currentOnMic by rememberUpdatedState(onMic)
    val idle by rememberUpdatedState(ui.phase == Phase.IDLE)
    val sessionCount by rememberUpdatedState(sessions.sessions.size)
    val focusRequester = remember { FocusRequester() }
    // Al cambiar de chat, el título saliente se va hacia un costado y el nuevo entra desde el otro (estilo de app).
    val slide = remember { Animatable(1f) }
    var slideFrom by remember { mutableStateOf<Focus?>(null) }
    var lastLabel by remember { mutableStateOf(label) }
    LaunchedEffect(label?.id) {
        val previous = lastLabel
        lastLabel = label
        if (previous != null && label != null && previous.id != label.id) {
            slideFrom = previous
            slide.snapTo(0f)
            slide.animateTo(1f, tween(SLIDE_MS, easing = FastOutSlowInEasing))
            slideFrom = null
        }
    }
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
                    // Cada punto ocupa 360/n grados; entre 60 y 90 para que un roce no salte de chat.
                    val degreesPerStep = (360f / max(sessionCount, 1)).coerceIn(60f, 90f)
                    val arc = Sessions.Accumulator { degreesPerStep }
                    var lastAngle = angleOf(down.position - center)
                    val lastDown = down.position
                    var moved = false
                    // Mantener apretado el centro enciende el micrófono; un toque corto después lo apaga (lo hace onTap).
                    if (!onRing && idle) {
                        val outcome = withTimeoutOrNull(HOLD_MS) {
                            var result: HoldOutcome? = null
                            while (result == null) {
                                val e = awaitPointerEvent(PointerEventPass.Main)
                                val pressed = e.changes.filter { it.pressed }
                                result = when {
                                    pressed.isEmpty() -> HoldOutcome.RELEASED
                                    pressed.size >= 2 || (pressed[0].position - lastDown).getDistance() > slop -> HoldOutcome.MOVED
                                    else -> null
                                }
                            }
                            result
                        }
                        when (outcome) {
                            HoldOutcome.RELEASED -> { currentOnTap(); return@awaitEachGesture }
                            HoldOutcome.MOVED -> moved = true
                            null -> {
                                currentOnMic()
                                // Se consume el resto del gesto para que soltar no cuente como el toque que lo apaga.
                                while (true) {
                                    val e = awaitPointerEvent(PointerEventPass.Main)
                                    e.changes.forEach { it.consume() }
                                    if (e.changes.none { it.pressed }) break
                                }
                                return@awaitEachGesture
                            }
                        }
                    }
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
            labelFrom = slideFrom,
            labelSlide = slide.value,
            labelDirection = sessions.direction,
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
