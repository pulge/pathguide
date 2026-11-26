package org.pathguide.noise

object RelayAddress {
  fun normalize(input: String): String {
    val m = Regex("^(?:http://)?(\\d{1,3}(?:\\.\\d{1,3}){3})(?::(\\d{1,5}))?/?$").matchEntire(input.trim())
      ?: throw IllegalArgumentException("Enter a private PC IPv4 address, for example 192.168.43.10:8790.")
    val parts = m.groupValues[1].split('.').map { it.toInt() }
    val port = m.groupValues[2].ifEmpty { "8790" }.toInt()
    require(parts.all { it in 0..255 } && port in 1..65535 &&
      (parts[0] == 10 || (parts[0] == 172 && parts[1] in 16..31) || (parts[0] == 192 && parts[1] == 168))) {
      "Use a private local network address and a port from 1 to 65535."
    }
    return "http://${parts.joinToString(".")}:$port"
  }
}
