package org.pathguide.noise

import kotlin.math.abs
import com.sun.net.httpserver.HttpServer
import java.net.Inet4Address
import java.net.InetSocketAddress
import java.net.NetworkInterface
import java.util.concurrent.atomic.AtomicInteger

private class Walk {
  val detector = NoiseDetector()
  var time = 0L
  fun frame(level: Double): String? { time += 100; return detector.accept(level, time) }
  fun warm(level: Double = -55.0) { repeat(30) { check(frame(level) == null) }; check(detector.calibrated) }
}

fun main() {
  var passed = 0
  fun test(name: String, body: () -> Unit) {
    body(); passed++; println("PASS $name")
  }
  test("PCM silence is finite") { check(NoiseDetector.dbfs(ShortArray(1600)) == -90.0) }
  test("PCM half amplitude and negative full scale") {
    check(abs(NoiseDetector.dbfs(ShortArray(100) { 16384 }) + 6.0206) < .001)
    check(NoiseDetector.dbfs(ShortArray(100) { Short.MIN_VALUE }) == 0.0)
  }
  test("calibration suppresses events for 3 seconds") {
    val w = Walk(); repeat(29) { check(w.frame(-10.0) == null) }
    check(!w.detector.calibrated); check(w.frame(-10.0) == null); check(w.detector.calibrated)
  }
  test("quiet input stays quiet") { val w = Walk(); w.warm(); repeat(600) { check(w.frame(-55.0) == null) } }
  test("spike triggers on onset") { val w = Walk(); w.warm(); check(w.frame(-12.0) == "spike") }
  test("relative rise below absolute floor is not a spike or crowd") {
    val w = Walk(); w.warm(-90.0); repeat(60) { check(w.frame(-50.0) == null) }
  }
  test("crowd needs 3 seconds of sustained elevation") {
    val w = Walk(); w.warm(); repeat(29) { check(w.frame(-32.0) == null) }
    check(w.frame(-32.0) == "crowd")
  }
  test("short quiet break resets crowd duration") {
    val w = Walk(); w.warm(); repeat(20) { check(w.frame(-32.0) == null) }; w.frame(-55.0)
    repeat(29) { check(w.frame(-32.0) == null) }; check(w.frame(-32.0) == "crowd")
  }
  test("crowd cooldown limits continuing noise") {
    val w = Walk(); w.warm(); repeat(30) { w.frame(-32.0) }
    repeat(299) { check(w.frame(-32.0) == null) }; check(w.frame(-32.0) == "crowd")
  }
  test("echo hold suppresses spike after crowd") {
    val w = Walk(); w.warm(); repeat(30) { w.frame(-32.0) }
    repeat(21) { check(w.frame(-12.0) == null) }
  }
  test("spike cooldown and release required") {
    val w = Walk(); w.warm(); check(w.frame(-12.0) == "spike")
    repeat(25) { w.frame(-55.0) }; check(w.frame(-12.0) == null)
    repeat(25) { w.frame(-55.0) }; check(w.frame(-12.0) == "spike")
  }
  test("continuing loud sound does not produce repeated spikes") {
    val w = Walk(); w.warm(); check(w.frame(-12.0) == "spike")
    repeat(100) { check(w.frame(-12.0) != "spike") }
  }
  test("capture gap recalibrates instead of joining disconnected samples") {
    val w = Walk(); w.warm(); repeat(20) { w.frame(-32.0) }; w.time += 2_000
    check(w.frame(-32.0) == null); check(!w.detector.calibrated)
  }
  test("invalid reading resets calibration") {
    val w = Walk(); w.warm(); check(w.frame(Double.NaN) == null); check(!w.detector.calibrated)
  }
  test("backward monotonic timestamp resets calibration") {
    val w = Walk(); w.warm(); check(w.detector.accept(-12.0, 1) == null); check(!w.detector.calibrated)
  }
  test("address accepts private IPv4 and refuses public, redirects and credentials") {
    check(RelayAddress.normalize("192.168.43.10") == "http://192.168.43.10:8790")
    check(RelayAddress.normalize("http://10.0.0.2:8800/") == "http://10.0.0.2:8800")
    for (v in listOf("8.8.8.8", "127.0.0.1", "172.32.0.1", "192.168.256.1", "10.0.0.1:0", "10.0.0.1:65536", "https://10.0.0.1", "10.0.0.1/noise", "http://u@10.0.0.1")) {
      check(runCatching { RelayAddress.normalize(v) }.isFailure) { v }
    }
  }
  test("LAN Guardian tracker skips historical warnings, alerts open SOS, and deduplicates new events") {
    val tracker = GuardianAlertTracker()
    val first = tracker.accept(listOf(
      LanEvent("h1", "hazard", false, "Obstacle"),
      LanEvent("s1", "sos", false, "SOS"),
    ))
    check(first.newSos?.id == "s1")
    check(first.newWarnings.isEmpty())

    val repeat = tracker.accept(listOf(
      LanEvent("h1", "hazard", false, "Obstacle"),
      LanEvent("s1", "sos", false, "SOS"),
    ))
    check(repeat.newSos == null && repeat.newWarnings.isEmpty())

    val next = tracker.accept(listOf(
      LanEvent("h1", "hazard", false, "Obstacle"),
      LanEvent("s1", "sos", true, "SOS"),
      LanEvent("on1", "online", false, "Online"),
      LanEvent("off1", "offline", false, "Offline"),
      LanEvent("s2", "sos", false, "SOS"),
    ))
    check(next.newSos?.id == "s2")
    check(next.newWarnings.map { it.id } == listOf("off1"))
  }
  test("voice choice parser maps spoken 1, 2, roles, repeat and SOS") {
    check(VoiceChoiceParser.parse(listOf("option one")) == "1")
    check(VoiceChoiceParser.parse(listOf("I am the wearer")) == "1")
    check(VoiceChoiceParser.parse(listOf("say two")) == "2")
    check(VoiceChoiceParser.parse(listOf("guardian")) == "2")
    check(VoiceChoiceParser.parse(listOf("repeat please")) == "repeat")
    check(VoiceChoiceParser.parse(listOf("S O S")) == "sos")
    check(VoiceChoiceParser.parse(listOf("random words")) == null)
  }
  // Real HTTP on this PC's private adapter. This is transport testing, not a phone/Wi-Fi latency measurement.
  val address = NetworkInterface.getNetworkInterfaces().toList().flatMap { it.inetAddresses.toList() }
    .filterIsInstance<Inet4Address>().firstOrNull { it.isSiteLocalAddress && !it.isLoopbackAddress }
    ?: error("HTTP tests need one private IPv4 adapter on this PC")
  val server = HttpServer.create(InetSocketAddress(address, 0), 0)
  val calls = AtomicInteger()
  var response = "{\"sent\":false,\"reason\":\"obstacle\"}"
  var code = 200
  var body = ""
  server.createContext("/health") { exchange ->
    val data = "{\"band\":true,\"audio\":false}".toByteArray()
    exchange.sendResponseHeaders(200, data.size.toLong()); exchange.responseBody.use { it.write(data) }
  }
  server.createContext("/noise") { exchange ->
    calls.incrementAndGet()
    body = exchange.requestBody.use { it.readBytes().toString(Charsets.UTF_8) }
    val data = response.toByteArray()
    if (code == 302) exchange.responseHeaders.add("Location", "http://8.8.8.8/noise")
    exchange.sendResponseHeaders(code, data.size.toLong()); exchange.responseBody.use { it.write(data) }
  }
  server.start()
  try {
    RelayTransport("http://${address.hostAddress}:${server.address.port}").use { transport ->
      test("health preserves separate band and audio flags") { check(transport.request().contains("\"audio\":false")) }
      test("noise POST has exact relay body and preserves suppressed result") {
        check(transport.request("crowd").contains("obstacle")); check(body == "{\"kind\":\"crowd\"}")
      }
      test("does not follow redirects or retry an event") {
        code = 302; val before = calls.get()
        check(runCatching { transport.request("spike") }.isFailure); check(calls.get() == before + 1); code = 200
      }
      test("rejects oversized relay response") {
        response = "x".repeat(4097); check(runCatching { transport.request("spike") }.isFailure)
      }
      test("stop prevents further event sends") {
        transport.close(); val before = calls.get()
        check(runCatching { transport.request("spike") }.isFailure); check(calls.get() == before)
      }
    }
  } finally { server.stop(0) }
  println("$passed engine checks passed")
}
