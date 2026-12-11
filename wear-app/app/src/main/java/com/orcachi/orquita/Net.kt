package com.orcachi.orquita

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.channels.awaitClose
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.callbackFlow
import kotlinx.coroutines.withContext
import okhttp3.OkHttpClient
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.Request
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import okhttp3.RequestBody.Companion.toRequestBody
import org.json.JSONObject
import java.io.IOException
import java.net.Proxy
import java.net.ProxySelector
import java.net.SocketAddress
import java.net.URI
import java.util.concurrent.TimeUnit

sealed interface Pick {
    data class Found(val host: String, val body: String) : Pick
    data class Rejected(val message: String) : Pick
    data object Unreachable : Pick
}

/** 100.64.0.0/10, el rango de Tailscale. Solo esos destinos pasan por el proxy SOCKS (PLAN §7.1). */
fun isTailnet(host: String): Boolean {
    val parts = host.split('.')
    if (parts.size != 4) return false
    val first = parts[0].toIntOrNull()
    val second = parts[1].toIntOrNull()
    return first == 100 && second != null && second in 64..127
}

private class TailnetProxySelector(private val proxy: Proxy?) : ProxySelector() {
    override fun select(uri: URI?): MutableList<Proxy> {
        val host = uri?.host
        val chosen = if (proxy != null && host != null && isTailnet(host)) proxy else Proxy.NO_PROXY
        return mutableListOf(chosen)
    }

    override fun connectFailed(uri: URI?, sa: SocketAddress?, ioe: IOException?) = Unit
}

object Net {
    /** Pide que Orca muestre el chat `sessionId`. Devuelve `null` si salió bien, o el texto del error. */
    suspend fun focus(client: OkHttpClient, cfg: AppConfig, host: String, sessionId: String): String? =
        withContext(Dispatchers.IO) {
            val body = JSONObject().put("session", sessionId).toString().toRequestBody("application/json".toMediaType())
            val request = Request.Builder()
                .url("http://$host/focus")
                .header("Authorization", "Bearer ${cfg.token}")
                .post(body)
                .build()
            try {
                client.newBuilder().callTimeout(8_000, TimeUnit.MILLISECONDS).build().newCall(request).execute().use { r ->
                    if (r.isSuccessful) return@withContext null
                    val json = runCatching { JSONObject(r.body.string()) }.getOrNull()
                    describeError(json?.optString("error")?.ifEmpty { null }, json?.optString("detail"))
                }
            } catch (_: IOException) {
                "No connection"
            }
        }

    /** Canal /events del demonio: cada mensaje es el cuerpo de /status. El flujo termina cuando se cae la conexión. */
    fun events(client: OkHttpClient, cfg: AppConfig, host: String): Flow<String> = callbackFlow {
        val request = Request.Builder()
            .url("http://$host/events")
            .header("Authorization", "Bearer ${cfg.token}")
            .build()
        val socket = client.newBuilder().pingInterval(20, TimeUnit.SECONDS).build().newWebSocket(
            request,
            object : WebSocketListener() {
                override fun onMessage(webSocket: WebSocket, text: String) {
                    trySend(text)
                }

                override fun onClosing(webSocket: WebSocket, code: Int, reason: String) {
                    webSocket.close(1000, null)
                    close()
                }

                override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) {
                    close(t)
                }
            },
        )
        awaitClose { socket.cancel() }
    }

    // La primera conexión tras un rato inactivo pasa por tailscaled en el reloj y puede tardar más de 1 s.
    private const val PROBE_CALL_TIMEOUT_MS = 2500L

    fun client(cfg: AppConfig): OkHttpClient = OkHttpClient.Builder()
        .proxySelector(TailnetProxySelector(cfg.proxy))
        .connectTimeout(2000, TimeUnit.MILLISECONDS)
        .build()

    /** Recorre `hosts` en orden y se queda con el primero que contesta /status (así Tailscale gana si vuelve). */
    suspend fun pickHost(client: OkHttpClient, cfg: AppConfig): Pick = withContext(Dispatchers.IO) {
        val probe = client.newBuilder().callTimeout(PROBE_CALL_TIMEOUT_MS, TimeUnit.MILLISECONDS).build()
        for (host in cfg.hosts) {
            val request = Request.Builder()
                .url("http://$host/status")
                .header("Authorization", "Bearer ${cfg.token}")
                .build()
            try {
                probe.newCall(request).execute().use { response ->
                    when (response.code) {
                        200 -> return@withContext Pick.Found(host, response.body.string())
                        401 -> return@withContext Pick.Rejected("Token rejected")
                        403 -> return@withContext Pick.Rejected("Origin not allowed")
                        else -> Unit
                    }
                }
            } catch (_: IOException) {
                // sigue con el próximo host
            } catch (_: IllegalArgumentException) {
                // host mal escrito en la configuración
            }
        }
        Pick.Unreachable
    }
}
