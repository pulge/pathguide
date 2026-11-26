package org.pathguide.noise

import android.content.Intent
import android.os.Build
import expo.modules.kotlin.functions.Queues
import expo.modules.kotlin.modules.Module
import expo.modules.kotlin.modules.ModuleDefinition

class GuardianMonitorModule : Module() {
  override fun definition() = ModuleDefinition {
    Name("GuardianMonitor")
    Function("status") { GuardianMonitorService.snapshot() }
    AsyncFunction("start") { address: String, token: String ->
      val context = appContext.currentActivity ?: appContext.reactContext ?: error("PathGuide is not available.")
      val url = RelayAddress.normalize(address)
      val intent = Intent(context, GuardianMonitorService::class.java)
        .putExtra("serverUrl", url)
        .putExtra("token", token)
      if (Build.VERSION.SDK_INT >= 26) context.startForegroundService(intent) else context.startService(intent)
      Unit
    }.runOnQueue(Queues.MAIN)
    AsyncFunction("stop") {
      val context = appContext.reactContext ?: error("PathGuide is not available.")
      context.stopService(Intent(context, GuardianMonitorService::class.java))
      Unit
    }.runOnQueue(Queues.MAIN)
  }
}
