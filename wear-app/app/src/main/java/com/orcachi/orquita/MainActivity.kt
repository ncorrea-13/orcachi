package com.orcachi.orquita

import android.Manifest
import android.content.pm.PackageManager
import android.os.Bundle
import androidx.activity.OnBackPressedCallback
import android.view.WindowManager
import androidx.activity.ComponentActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.core.content.ContextCompat
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.lifecycleScope
import androidx.lifecycle.repeatOnLifecycle
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.collect
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlin.coroutines.coroutineContext

class MainActivity : ComponentActivity() {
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
            )
        }
        lifecycleScope.launch {
            // Mientras la pantalla es visible se consulta el estado del demonio; además deja la ruta de red caliente.
            repeatOnLifecycle(Lifecycle.State.STARTED) { pollStatus() }
        }
    }

    private suspend fun pollStatus() {
        while (coroutineContext.isActive) {
            val cfg = ConfigStore.load(applicationContext)
            val previous = DictationState.remote.value.mood
            val next = when (val pick = Net.pickHost(Net.client(cfg), cfg)) {
                is Pick.Found -> Remote(
                    DictationState.parseMood(pick.body) ?: Mood.IDLE,
                    focus = DictationState.parseFocus(pick.body),
                )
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
    }
}

@Composable
private fun OrquitaScreen(onTap: () -> Unit) {
    val ui by DictationState.flow.collectAsStateWithLifecycle()
    val remote by DictationState.remote.collectAsStateWithLifecycle()
    val forced by DictationState.forcedMood.collectAsStateWithLifecycle()
    val forcedBehavior by DictationState.forcedBehavior.collectAsStateWithLifecycle()

    // Durante un dictado manda lo que pasa en el reloj; fuera de él, lo que informa el demonio.
    val mood = forced ?: if (forcedBehavior != null) Mood.IDLE else when (ui.phase) {
        Phase.RECORDING -> Mood.LISTENING
        Phase.STOPPING -> Mood.THINKING
        Phase.ERROR -> Mood.ERROR
        Phase.CONNECTING, Phase.IDLE -> remote.mood
    }
    val caption = if (forced != null) forced?.name?.lowercase().orEmpty() else if (forcedBehavior != null) "Tap to dictate" else when (ui.phase) {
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

    Box(
        modifier = Modifier
            .fillMaxSize()
            .background(Color.Black)
            .clickable(interactionSource = remember { MutableInteractionSource() }, indication = null, onClick = onTap),
    ) {
        // Las travesuras solo se juegan cuando está lista para dictar y el demonio está bien.
        val playful = forced == null && ui.phase == Phase.IDLE && remote.mood == Mood.IDLE
        // El chat solo se muestra en reposo: durante un dictado la cara cuenta otra cosa.
        val label = remote.focus.takeIf { forced == null && ui.phase == Phase.IDLE }
        OrquitaFace(
            label = label,
            mood = mood,
            level = ui.level,
            caption = caption,
            playful = playful,
            forcedBehavior = forcedBehavior,
            modifier = Modifier.fillMaxSize(),
        )
    }
}
