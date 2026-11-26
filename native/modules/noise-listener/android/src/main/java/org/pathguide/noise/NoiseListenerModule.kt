package org.pathguide.noise

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import androidx.core.content.ContextCompat
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleOwner
import expo.modules.kotlin.modules.Module
import expo.modules.kotlin.modules.ModuleDefinition
import expo.modules.kotlin.functions.Queues

class NoiseListenerModule : Module() {
  override fun definition() = ModuleDefinition {
    Name("NoiseListener")
    Function("status") { ListeningService.state.snapshot() }
    AsyncFunction("start") { address: String ->
      val activity = appContext.currentActivity ?: error("Open PathGuide to start listening.")
      check((activity as? LifecycleOwner)?.lifecycle?.currentState?.isAtLeast(Lifecycle.State.RESUMED) == true) {
        "Keep PathGuide visible when starting the microphone."
      }
      check(ContextCompat.checkSelfPermission(activity, Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED) {
        "Allow microphone access in Android settings, then try again."
      }
      val url = RelayAddress.normalize(address)
      val intent = Intent(activity, ListeningService::class.java).putExtra("relayUrl", url)
      if (Build.VERSION.SDK_INT >= 26) activity.startForegroundService(intent) else activity.startService(intent)
      Unit
    }.runOnQueue(Queues.MAIN)
    AsyncFunction("stop") {
      val context = appContext.reactContext ?: error("PathGuide is not available.")
      context.stopService(Intent(context, ListeningService::class.java))
      Unit
    }.runOnQueue(Queues.MAIN)
  }
}
