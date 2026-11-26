package org.pathguide.noise

import java.net.HttpURLConnection
import java.net.Proxy
import java.net.URI
import java.io.ByteArrayOutputStream
import java.util.concurrent.ConcurrentHashMap

/** One attempt, no redirects, no proxy, bounded response; failed events are never replayed. */
class RelayTransport(address: String) : AutoCloseable {
  private val base = RelayAddress.normalize(address)
  private val connections = ConcurrentHashMap.newKeySet<HttpURLConnection>()
  @Volatile private var closed = false

  fun request(kind: String? = null): String {
    require(kind == null || kind == "crowd" || kind == "spike")
    check(!closed) { "Listening stopped" }
    val path = if (kind == null) "/health" else "/noise"
    val connection = URI(base + path).toURL().openConnection(Proxy.NO_PROXY) as HttpURLConnection
    connections.add(connection)
    try {
      check(!closed) { "Listening stopped" }
      connection.connectTimeout = 400
      connection.readTimeout = 500
      connection.instanceFollowRedirects = false
      connection.useCaches = false
      if (kind != null) {
        val body = "{\"kind\":\"$kind\"}".toByteArray(Charsets.UTF_8)
        connection.requestMethod = "POST"
        connection.doOutput = true
        connection.setRequestProperty("Content-Type", "application/json")
        connection.setFixedLengthStreamingMode(body.size)
        connection.outputStream.use { it.write(body) }
      }
      check(connection.responseCode == 200) { "Relay HTTP ${connection.responseCode}" }
      val bytes = connection.inputStream.use { input ->
        val out = ByteArrayOutputStream()
        val buffer = ByteArray(512)
        while (true) {
          val count = input.read(buffer)
          if (count < 0) break
          check(out.size() + count <= 4096) { "Relay response too large" }
          out.write(buffer, 0, count)
        }
        out.toByteArray()
      }
      return bytes.toString(Charsets.UTF_8)
    } finally {
      connections.remove(connection)
      connection.disconnect()
    }
  }

  override fun close() {
    closed = true
    connections.forEach { it.disconnect() }
  }
}
