package com.orcachi.orquita

import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.clipRect
import androidx.compose.ui.text.TextMeasurer
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.drawText
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.rememberTextMeasurer
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Constraints
import kotlin.math.abs
import kotlin.math.cos
import kotlin.math.PI
import kotlin.math.floor
import kotlin.math.max
import kotlin.math.min
import kotlin.math.sin

// Paleta del plan (§8.3), la misma de estados.svg.
private val Cyan = Color(0xFF7FD8E8)
private val Amber = Color(0xFFF5C26B)
private val Red = Color(0xFFE8606A)
private val Violet = Color(0xFFB9A6F5)
private val Indigo = Color(0xFF7C8AD8)
private val Mint = Color(0xFF6EE7A8)
private val MintFill = Color(0xFF18291F)
private val Pink = Color(0xFFF472B6)
private val Coral = Color(0xFFFF6B57)
private val Gold = Color(0xFFFFD166)
private val White = Color(0xFFFFFFFF)
private val FaceFill = Color(0xFF0B0B0C)
private val Ring = Color(0xFF3A3A3E)
private val KeyFill = Color(0xFF1E2A2E)

/** Un punto del aro por sesión de agente; `selected` es la que se muestra arriba. */
data class Dot(val state: String?, val selected: Boolean)

private val LABELLED = setOf(Mood.IDLE, Mood.WORKING, Mood.WAITING, Mood.CELEBRATING)

/** Cuánto se desplaza el título al cambiar de chat, en unidades del SVG. */
private const val HEADER_TRAVEL = 24f

/** Mitad del ancho de la cara en unidades del SVG (radio 56) más un margen. */
private const val HALF_EXTENT = 62f

/**
 * Orquita, dibujada con Canvas sobre las mismas coordenadas de estados.svg (relativas al centro, radio 56).
 * Fondo negro y una deriva de unos pocos píxeles: en una pantalla AMOLED una imagen fija termina marcándola.
 */
@Composable
fun OrquitaFace(
    mood: Mood,
    level: Float,
    caption: String,
    modifier: Modifier = Modifier,
    playful: Boolean = false,
    forcedBehavior: Behavior? = null,
    label: Focus? = null,
    labelFrom: Focus? = null,
    labelSlide: Float = 1f,
    labelDirection: Int = 0,
    dots: List<Dot> = emptyList(),
) {
    val measurer = rememberTextMeasurer()
    val director = remember { IdleDirector() }
    val smoothLevel by animateFloatAsState(level, tween(90), label = "level")
    val time = produceState(0f) {
        var last = 0L
        while (true) {
            androidx.compose.runtime.withFrameNanos { now ->
                // ~30 fps alcanza para esta cara y gasta menos batería que 60.
                if (now - last >= 33_000_000L) {
                    last = now
                    value = now / 1_000_000_000f
                }
            }
        }
    }

    Canvas(modifier) {
        val t = time.value
        val unit = size.minDimension / 2f / HALF_EXTENT
        val driftX = sin(t / 9f) * 3f
        val driftY = cos(t / 11f) * 3f
        val pen = Pen(this, size.width / 2f + driftX, size.height / 2f + driftY, unit, measurer)
        val (behavior, local) = when {
            mood != Mood.IDLE -> { director.reset(); null to 0f }
            forcedBehavior != null -> forcedBehavior to (t % forcedBehavior.seconds)
            playful -> director.at(t)
            else -> { director.reset(); null to 0f }
        }
        pen.face(mood, t, smoothLevel, behavior, local)
        if (label != null && mood in LABELLED) {
            val travel = HEADER_TRAVEL * labelDirection
            if (labelFrom != null && labelSlide < 1f) {
                pen.header(labelFrom, mood, dx = -travel * labelSlide, alpha = 1f - labelSlide)
                pen.header(label, mood, dx = travel * (1f - labelSlide), alpha = labelSlide)
            } else {
                pen.header(label, mood)
            }
        }
        if (dots.size >= 2 && mood in LABELLED) pen.dots(dots)
        if (caption.isNotEmpty()) pen.caption(caption)
    }
}

private class Pen(
    val d: DrawScope,
    val cx: Float,
    val cy: Float,
    val u: Float,
    val measurer: TextMeasurer,
) {
    fun o(x: Float, y: Float) = Offset(cx + x * u, cy + y * u)

    fun circle(color: Color, x: Float, y: Float, r: Float, alpha: Float = 1f) =
        d.drawCircle(color.copy(alpha = alpha), r * u, o(x, y))

    fun ellipse(color: Color, x: Float, y: Float, rx: Float, ry: Float) =
        d.drawOval(color, o(x - rx, y - ry), Size(2f * rx * u, 2f * ry * u))

    fun line(color: Color, x0: Float, y0: Float, x1: Float, y1: Float, width: Float, alpha: Float = 1f) =
        d.drawLine(color.copy(alpha = alpha), o(x0, y0), o(x1, y1), width * u, StrokeCap.Round)

    fun curve(color: Color, x0: Float, y0: Float, cx1: Float, cy1: Float, x1: Float, y1: Float, width: Float) {
        val p = Path().apply {
            moveTo(o(x0, y0).x, o(x0, y0).y)
            quadraticTo(o(cx1, cy1).x, o(cx1, cy1).y, o(x1, y1).x, o(x1, y1).y)
        }
        d.drawPath(p, color, style = Stroke(width * u, cap = StrokeCap.Round))
    }

    fun poly(points: List<Pair<Float, Float>>, fill: Color?, stroke: Color?, width: Float = 1.2f, alpha: Float = 1f) {
        val p = Path().apply {
            points.forEachIndexed { i, (x, y) ->
                val at = o(x, y)
                if (i == 0) moveTo(at.x, at.y) else lineTo(at.x, at.y)
            }
            close()
        }
        if (fill != null) d.drawPath(p, fill.copy(alpha = fill.alpha * alpha))
        if (stroke != null) d.drawPath(p, stroke.copy(alpha = stroke.alpha * alpha), style = Stroke(width * u, cap = StrokeCap.Round))
    }

    fun roundRect(
        fill: Color?, stroke: Color?, x: Float, y: Float, w: Float, h: Float, radius: Float,
        width: Float = 1.4f, alpha: Float = 1f,
    ) {
        if (fill != null) d.drawRoundRect(fill.copy(alpha = fill.alpha * alpha), o(x, y), Size(w * u, h * u), CornerRadius(radius * u))
        if (stroke != null) d.drawRoundRect(stroke.copy(alpha = stroke.alpha * alpha), o(x, y), Size(w * u, h * u), CornerRadius(radius * u), Stroke(width * u))
    }

    fun ring(color: Color, x: Float, y: Float, r: Float, width: Float, alpha: Float = 1f) =
        d.drawCircle(color.copy(alpha = alpha), r * u, o(x, y), style = Stroke(width * u))

    /** Texto centrado en x, con la línea base aproximada en y (unidades del SVG). */
    fun text(value: String, color: Color, x: Float, y: Float, size: Float, bold: Boolean = false, alpha: Float = 1f) {
        val layout = measurer.measure(
            text = value,
            style = TextStyle(
                fontSize = with(d) { (size * u).toSp() },
                fontWeight = if (bold) FontWeight.Bold else FontWeight.Normal,
            ),
        )
        val at = o(x, y - size * 0.85f)
        d.drawText(layout, color.copy(alpha = alpha), Offset(at.x - layout.size.width / 2f, at.y))
    }

    /** Un punto por sesión repartido por el aro desde las 12 en sentido horario; el elegido es más grande y con borde. */
    fun dots(list: List<Dot>) {
        list.forEachIndexed { i, dot ->
            val angle = -PI.toFloat() / 2f + 2f * PI.toFloat() * i / list.size
            val x = 56f * cos(angle)
            val y = 56f * sin(angle)
            val color = when (dot.state) {
                "working" -> Mint
                "waiting", "blocked" -> Amber
                else -> White.copy(alpha = 0.45f)
            }
            if (dot.selected) {
                circle(FaceFill, x, y, 4.6f)
                circle(color, x, y, 3.4f)
                ring(White, x, y, 4.6f, 1.2f)
            } else {
                circle(FaceFill, x, y, 3f)
                circle(color, x, y, 2.2f)
            }
        }
    }

    /** Proyecto y nombre del chat arriba, donde no tapan el texto de estado de abajo. */
    fun header(focus: Focus, mood: Mood, dx: Float = 0f, alpha: Float = 1f) {
        val project = focus.project ?: return
        val accent = when (mood) {
            Mood.WAITING -> Amber
            Mood.WORKING -> Mint
            Mood.CELEBRATING -> Pink
            else -> White.copy(alpha = 0.75f)
        }
        val first = measurer.measure(
            text = project,
            style = TextStyle(fontSize = with(d) { (6.5f * u).toSp() }, fontWeight = FontWeight.Bold),
            overflow = TextOverflow.Ellipsis,
            softWrap = false,
            maxLines = 1,
            constraints = Constraints(maxWidth = (54f * u).toInt()),
        )
        val topFirst = o(dx, -47f)
        d.drawText(first, accent.copy(alpha = accent.alpha * alpha), Offset(topFirst.x - first.size.width / 2f, topFirst.y))
        val chat = focus.title ?: return
        val second = measurer.measure(
            text = chat,
            style = TextStyle(fontSize = with(d) { (5.5f * u).toSp() }),
            overflow = TextOverflow.Ellipsis,
            softWrap = false,
            maxLines = 1,
            constraints = Constraints(maxWidth = (72f * u).toInt()),
        )
        val topSecond = o(dx, -39f)
        d.drawText(second, White.copy(alpha = 0.6f * alpha), Offset(topSecond.x - second.size.width / 2f, topSecond.y))
    }

    fun caption(value: String) {
        val layout = measurer.measure(
            text = value,
            style = TextStyle(fontSize = with(d) { (6.5f * u).toSp() }),
            overflow = TextOverflow.Ellipsis,
            softWrap = false,
            maxLines = 1,
            constraints = Constraints(maxWidth = (68f * u).toInt()),
        )
        val at = o(0f, 40f)
        d.drawText(layout, White.copy(alpha = 0.7f), Offset(at.x - layout.size.width / 2f, at.y))
    }

    fun face(mood: Mood, t: Float, level: Float, behavior: Behavior?, local: Float) {
        // El aro toma un tinte suave del estado, para distinguirlo de un vistazo aun sin mirar la cara.
        val ring = when (mood) {
            Mood.LISTENING -> Red
            Mood.SLEEPING -> Indigo.copy(alpha = 0.5f)
            Mood.WORKING -> Mint.copy(alpha = 0.5f)
            Mood.WAITING -> Amber.copy(alpha = 0.55f)
            Mood.THINKING -> Violet.copy(alpha = 0.55f)
            Mood.CELEBRATING -> Pink.copy(alpha = 0.6f)
            Mood.ERROR -> Coral.copy(alpha = 0.65f)
            Mood.MIC -> Cyan.copy(alpha = 0.7f)
            Mood.IDLE -> Ring
        }
        d.drawCircle(FaceFill, 56f * u, o(0f, 0f))
        d.drawCircle(ring, 56f * u, o(0f, 0f), style = Stroke(3f * u))
        when (mood) {
            Mood.SLEEPING -> sleeping(t)
            Mood.IDLE -> idle(t, behavior, local)
            Mood.WORKING -> working(t)
            Mood.WAITING -> waiting(t)
            Mood.LISTENING -> listening(t, level)
            Mood.THINKING -> thinking(t)
            Mood.CELEBRATING -> celebrating(t)
            Mood.ERROR -> error(t)
            Mood.MIC -> mic(t, level)
        }
    }

    private fun sleeping(t: Float) {
        curve(Indigo, -22f, -2f, -14f, 5f, -6f, -2f, 3f)
        curve(Indigo, 6f, -2f, 14f, 5f, 22f, -2f, 3f)
        line(Indigo, -6f, 20f, 6f, 20f, 2f)
        for (k in 0..1) {
            val phase = ((t * 0.45f) + k * 0.5f) % 1f
            text("z", Indigo, 22f + phase * 10f, -16f - phase * 18f, 14f - 2f * k, bold = k == 0, alpha = 1f - phase)
        }
    }

    // ---- idle y sus travesuras --------------------------------------------------------------------

    private fun ease(x: Float) = x * x * (3f - 2f * x)

    private fun ramp(v: Float, from: Float, to: Float) = ((v - from) / (to - from)).coerceIn(0f, 1f)

    private fun eyes(gx: Float = 0f, gy: Float = 0f, openness: Float = 1f, scale: Float = 1f) {
        val ry = 8f * openness * scale
        ellipse(Cyan, -14f, -4f, 6f * scale, ry)
        ellipse(Cyan, 14f, -4f, 6f * scale, ry)
        if (openness > 0.45f) {
            val reach = max(0f, ry - 3.5f)
            val px = gx.coerceIn(-3f, 3f)
            val py = (2f + gy).coerceIn(-reach, reach)
            circle(FaceFill, -14f + px, -4f + py, 2.5f)
            circle(FaceFill, 14f + px, -4f + py, 2.5f)
        }
    }

    private fun smile() = curve(Cyan, -8f, 20f, 0f, 24f, 8f, 20f, 2.2f)

    private fun idle(t: Float, behavior: Behavior?, local: Float) {
        when (behavior) {
            null -> {
                val blinkAt = t % 4.6f
                val closed = if (blinkAt < 0.16f) 1f - abs(blinkAt - 0.08f) / 0.08f else 0f
                eyes(gx = sin(t * 0.6f) * 3f, gy = -2f, openness = 1f - 0.92f * closed)
                smile()
            }
            Behavior.GLASSES -> glasses(local)
            Behavior.READING -> reading(local)
            Behavior.PHONE -> phone(local)
            Behavior.LOOKING -> looking(local)
            Behavior.YAWN -> yawn(local)
            Behavior.BEAT -> beat(local)
        }
    }

    /** Aparece y desaparece una pieza desde un borde: 0 fuera, 1 en su lugar. */
    private fun presence(local: Float, inEnd: Float, outStart: Float, outEnd: Float) =
        ease(ramp(local, 0f, inEnd)) - ease(ramp(local, outStart, outEnd))

    private fun glasses(local: Float) {
        val on = presence(local, 0.9f, 4.1f, 5f)
        eyes(gx = 0f, gy = -2f, scale = 1f + 0.15f * on)
        curve(Cyan, -8f, 21f, 2f, 25f, 9f, 18f, 2.2f)
        val dy = (1f - on) * -36f
        val frame = Gold
        for (side in intArrayOf(-1, 1)) {
            circle(Gold, side * 14f, -4f + dy, 11.5f, alpha = 0.07f)
            ring(frame, side * 14f, -4f + dy, 11.5f, 1.8f, alpha = 0.95f)
            line(frame, side * 25.5f, -6f + dy, side * 34f, -11f + dy, 1.6f, alpha = 0.95f)
        }
        line(frame, -2.5f, -5f + dy, 2.5f, -5f + dy, 1.8f, alpha = 0.95f)
        // Un destello que cruza cada cristal, como si los acabara de limpiar.
        for ((i, side) in intArrayOf(-1, 1).withIndex()) {
            val a = 1.3f + i * 0.9f
            val p = ramp(local, a, a + 0.7f)
            if (p > 0f && p < 1f) {
                val x = side * 14f - 7f + 14f * p
                line(White, x - 2f, -9f, x + 2f, 1f, 1.6f, alpha = 0.9f * sin(p * PI.toFloat()))
            }
        }
    }

    private fun reading(local: Float) {
        val on = presence(local, 0.6f, 5.4f, 6f)
        val sweep = (local * 0.9f) % 1f
        eyes(gx = -4f + 8f * sweep, gy = 3f, openness = 0.82f)
        val b = Pen(d, cx, cy + (1f - on) * 6f * u, u, measurer)
        val page = Color(0xFF3A2D1C)
        b.poly(listOf(-26f to 16f, -1f to 19f, -1f to 34f, -26f to 31f), page, Gold, alpha = on)
        b.poly(listOf(1f to 19f, 26f to 16f, 26f to 31f, 1f to 34f), page, Gold, alpha = on)
        for (k in 0..2) {
            val y = 21f + k * 4f
            b.line(Gold, -22f, y - 0.5f, -5f, y + 1.8f, 1.1f, alpha = 0.5f * on)
            b.line(Gold, 5f, y + 1.8f, 22f, y - 0.5f, 1.1f, alpha = 0.5f * on)
        }
        val flip = ramp(local, 3.1f, 3.7f)
        if (flip > 0f && flip < 1f) {
            val edge = 26f - 52f * ease(flip)
            val lift = sin(flip * PI.toFloat()) * 5f
            b.poly(listOf(1f to 19f, edge to 17f - lift, edge to 32f - lift, 1f to 34f), Color(0xFF4A3A24), Gold, alpha = on)
        }
    }

    private fun phone(local: Float) {
        val on = presence(local, 0.5f, 4.5f, 5f)
        eyes(gx = 0f, gy = 3f + sin(local * 6f) * 1.2f, openness = 0.9f)
        val ph = Pen(d, cx, cy + (1f - on) * 6f * u, u, measurer)
        ph.roundRect(MintFill, Mint, -8f, 12f, 16f, 24f, 3f, alpha = on)
        val offset = (local * 11f) % 6f
        d.clipRect(ph.o(-6f, 14.5f).x, ph.o(-6f, 14.5f).y, ph.o(6f, 33.5f).x, ph.o(6f, 33.5f).y) {
            for (k in -1..5) {
                val w = 4f + ((k + 3) * 7 % 5) * 1.6f
                val y = 14f + k * 6f - offset
                ph.roundRect(Mint.copy(alpha = 0.55f), null, -5f, y, w, 2.6f, 1.2f, alpha = on)
            }
        }
    }

    private fun looking(local: Float) {
        val gx = -4.5f * ease(ramp(local, 0f, 0.6f)) + 9f * ease(ramp(local, 0.9f, 1.6f)) -
            4.5f * ease(ramp(local, 1.9f, 2.4f))
        val gy = -4f * ease(ramp(local, 1.9f, 2.4f)) + 4f * ease(ramp(local, 2.4f, 3f))
        val surprise = ease(ramp(local, 2.9f, 3.1f)) - ease(ramp(local, 3.4f, 3.7f))
        val hop = Pen(d, cx, cy - 4f * surprise * u, u, measurer)
        hop.eyes(gx = gx, gy = gy, scale = 1f + 0.25f * surprise)
        if (surprise > 0.05f) {
            hop.ellipse(Cyan, 0f, 22f, 3f, 3.5f * surprise)
            hop.text("!", Amber, 28f, -22f, 18f, bold = true, alpha = surprise)
        } else {
            hop.smile()
        }
    }

    private fun yawn(local: Float) {
        val open = ease(ramp(local, 0.3f, 1.5f)) * (1f - ease(ramp(local, 2.3f, 3.1f)))
        eyes(gy = -1f, openness = 1f - 0.88f * open)
        if (open > 0.04f) {
            ellipse(Cyan, 0f, 22f, 4f + 5f * open, 2f + 11f * open)
            ellipse(KeyFill, 0f, 22f, 2.6f + 4.6f * open, 1f + 9.4f * open)
        } else {
            smile()
        }
        val z = ramp(local, 2.5f, 3.5f)
        if (z > 0f) text("z", Indigo, 24f + z * 8f, -14f - z * 16f, 13f, alpha = 1f - z)
    }

    private fun beat(local: Float) {
        val phase = (local * 1.6f) % 1f
        val closed = if (phase < 0.14f) 1f - abs(phase - 0.07f) / 0.07f else 0f
        val bob = Pen(d, cx, cy - abs(sin(local * PI.toFloat() * 1.6f)) * 2.5f * u, u, measurer)
        bob.eyes(gy = -1f, openness = 1f - 0.9f * closed)
        bob.curve(Cyan, -10f, 19f, 0f, 28f, 10f, 19f, 2.4f)
        for (k in 0..1) {
            val cycle = ((local * 0.6f) + k * 0.5f) % 1f
            val nx = 26f + sin(local * 5f + k * 2f) * 2f
            val ny = -14f - cycle * 16f
            val alpha = 1f - cycle
            bob.ellipse(Pink.copy(alpha = alpha), nx, ny, 3f, 2.3f)
            bob.line(Pink, nx + 2.6f, ny, nx + 2.6f, ny - 9f, 1.5f, alpha = alpha)
            bob.curve(Pink.copy(alpha = alpha), nx + 2.6f, ny - 9f, nx + 7f, ny - 8f, nx + 6f, ny - 4f, 1.5f)
        }
    }

    private fun working(t: Float) {
        ellipse(Mint, -14f, -6f, 6f, 8f)
        ellipse(Mint, 14f, -6f, 6f, 8f)
        circle(FaceFill, -14f, -1f, 2.5f)
        circle(FaceFill, 14f, -1f, 2.5f)
        d.drawRoundRect(MintFill, o(-24f, 14f), Size(48f * u, 16f * u), CornerRadius(3f * u))
        d.drawRoundRect(Mint, o(-24f, 14f), Size(48f * u, 16f * u), CornerRadius(3f * u), Stroke(1.5f * u))
        val keys = listOf(-18f to -12f, -8f to -2f, 2f to 8f, 12f to 18f)
        val active = (t * 7f).toInt() % (keys.size + 1)
        keys.forEachIndexed { i, (a, b) -> line(Mint, a, 20f, b, 20f, 1.5f, alpha = if (i == active) 1f else 0.4f) }
        line(Mint, -14f, 25f, 14f, 25f, 1.5f, alpha = if (active == keys.size) 1f else 0.4f)
    }

    private fun waiting(t: Float) {
        ellipse(Amber, -14f, -4f, 7f, 9f)
        ellipse(Amber, 14f, -4f, 7f, 9f)
        val jitter = sin(t * 2.3f) * 0.8f
        circle(FaceFill, -14f + jitter, -4f, 3f)
        circle(FaceFill, 14f + jitter, -4f, 3f)
        curve(Amber, -8f, 20f, 0f, 16f, 8f, 20f, 2.5f)
        text("?", Amber, 28f, -19f + sin(t * 3f) * 2f, 14f, bold = true)
    }

    private fun listening(t: Float, level: Float) {
        circle(White, -14f, -4f, 10f)
        circle(White, 14f, -4f, 10f)
        circle(FaceFill, -14f, -4f, 4f)
        circle(FaceFill, 14f, -4f, 4f)
        ellipse(Red, 0f, 22f, 5f, 6f * (1f + level * 0.8f))
        // Las ondas siguen el nivel real del micrófono; en silencio respiran apenas.
        val k = 0.45f + level * 1.6f + sin(t * 4f) * 0.06f
        for (side in intArrayOf(-1, 1)) {
            curve(Red, side * 38f, -14f, side * (38f + 8f * k), 0f, side * 38f, 14f, 2f)
            curve(Red, side * 46f, -20f, side * (46f + 12f * k), 0f, side * 46f, 20f, 2f)
        }
    }

    /** Orquita con un micrófono delante: las ondas de los costados siguen el nivel real, como en `listening` pero en cian. */
    private fun mic(t: Float, level: Float) {
        circle(Cyan, -14f, -12f, 8f)
        circle(Cyan, 14f, -12f, 8f)
        circle(FaceFill, -12.5f, -10f, 3.2f)
        circle(FaceFill, 15.5f, -10f, 3.2f)
        line(Cyan, 0f, 8f, 0f, 19f, 13f)
        for (y in floatArrayOf(11f, 14f, 17f)) line(FaceFill, -3.5f, y, 3.5f, y, 1.3f)
        curve(Cyan, -11f, 14f, 0f, 38f, 11f, 14f, 2f)
        line(Cyan, 0f, 27f, 0f, 33f, 2f)
        line(Cyan, -6f, 33f, 6f, 33f, 2f)
        val k = 0.35f + level * 1.6f + sin(t * 4f) * 0.05f
        for (side in intArrayOf(-1, 1)) {
            curve(Cyan, side * 38f, -12f, side * (38f + 8f * k), 0f, side * 38f, 12f, 2f)
            curve(Cyan, side * 46f, -18f, side * (46f + 12f * k), 0f, side * 46f, 18f, 2f)
        }
    }

    private fun thinking(t: Float) {
        ellipse(Violet, -12f, -6f, 6f, 8f)
        ellipse(Violet, 14f, -6f, 6f, 8f)
        circle(FaceFill, -10f, -10f, 2.5f)
        circle(FaceFill, 16f, -10f, 2.5f)
        for (i in 0..2) {
            val pulse = (sin(t * 4f - i * 0.9f) + 1f) / 2f
            circle(Violet, -14f + i * 14f, 22f, 3f, alpha = 0.3f + 0.7f * pulse)
        }
    }

    private fun celebrating(t: Float) {
        val jump = abs(sin(t * 5f)) * 6f
        val raised = Pen(d, cx, cy - jump * u, u, measurer)
        raised.curve(Pink, -20f, 0f, -14f, -9f, -8f, 0f, 3f)
        raised.curve(Pink, 8f, 0f, 14f, -9f, 20f, 0f, 3f)
        raised.curve(Pink, -12f, 14f, 0f, 28f, 12f, 14f, 3f)
    }

    private fun error(t: Float) {
        val wobble = max(0f, sin(t * 6f)) * 0.8f
        for (side in intArrayOf(-1, 1)) {
            val x = side * 14f
            line(Coral, x - 5f, -9f + wobble, x + 5f, 1f + wobble, 3f)
            line(Coral, x - 5f, 1f + wobble, x + 5f, -9f + wobble, 3f)
        }
        text("!", Coral, 0f, 26f, 22f, bold = true)
    }
}
