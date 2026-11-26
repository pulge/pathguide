package org.pathguide.noise

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Bundle
import android.speech.RecognitionListener
import android.speech.RecognizerIntent
import android.speech.SpeechRecognizer
import androidx.core.content.ContextCompat
import expo.modules.kotlin.Promise
import expo.modules.kotlin.functions.Queues
import expo.modules.kotlin.modules.Module
import expo.modules.kotlin.modules.ModuleDefinition
import java.util.Locale

/**
 * Built-in Android SpeechRecognizer bridge for hands-free "Say 1 or 2" onboarding.
 * Runs locally through Android's OS recognizer (zero cloud API keys, zero extra dependencies).
 */
class VoiceCommandModule : Module() {
  private var recognizer: SpeechRecognizer? = null
  private var pendingPromise: Promise? = null

  override fun definition() = ModuleDefinition {
    Name("VoiceCommand")

    Function("isAvailable") {
      val ctx = appContext.reactContext ?: return@Function false
      SpeechRecognizer.isRecognitionAvailable(ctx)
    }

    AsyncFunction("listenOnce") { promise: Promise ->
      val ctx = appContext.reactContext
      if (ctx == null || !SpeechRecognizer.isRecognitionAvailable(ctx)) {
        promise.resolve(mapOf("choice" to "", "transcript" to "", "available" to false))
        return@AsyncFunction
      }
      if (ContextCompat.checkSelfPermission(ctx, Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
        promise.resolve(mapOf("choice" to "", "transcript" to "", "permissionDenied" to true))
        return@AsyncFunction
      }
      cancelActive()
      pendingPromise = promise
      val rec = SpeechRecognizer.createSpeechRecognizer(ctx)
      recognizer = rec
      rec.setRecognitionListener(object : RecognitionListener {
        override fun onReadyForSpeech(params: Bundle?) {}
        override fun onBeginningOfSpeech() {}
        override fun onRmsChanged(rmsdB: Float) {}
        override fun onBufferReceived(buffer: ByteArray?) {}
        override fun onEndOfSpeech() {}
        override fun onPartialResults(partialResults: Bundle?) {}
        override fun onEvent(eventType: Int, params: Bundle?) {}
        override fun onError(error: Int) {
          finish(mapOf("choice" to "", "transcript" to "", "errorCode" to error))
        }
        override fun onResults(results: Bundle?) {
          val matches = results?.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION) ?: arrayListOf()
          val choice = VoiceChoiceParser.parse(matches) ?: ""
          val transcript = matches.firstOrNull() ?: ""
          finish(mapOf("choice" to choice, "transcript" to transcript))
        }
      })
      val intent = Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH).apply {
        putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
        putExtra(RecognizerIntent.EXTRA_LANGUAGE, Locale.US.toLanguageTag())
        putExtra(RecognizerIntent.EXTRA_MAX_RESULTS, 5)
        putExtra(RecognizerIntent.EXTRA_SPEECH_INPUT_COMPLETE_SILENCE_LENGTH_MILLIS, 1200L)
        putExtra(RecognizerIntent.EXTRA_SPEECH_INPUT_POSSIBLY_COMPLETE_SILENCE_LENGTH_MILLIS, 1200L)
      }
      rec.startListening(intent)
    }.runOnQueue(Queues.MAIN)

    AsyncFunction("stop") {
      cancelActive()
      Unit
    }.runOnQueue(Queues.MAIN)
  }

  private fun finish(result: Map<String, Any>) {
    val p = pendingPromise
    pendingPromise = null
    try {
      recognizer?.destroy()
    } catch (_: Exception) {}
    recognizer = null
    p?.resolve(result)
  }

  private fun cancelActive() {
    val p = pendingPromise
    pendingPromise = null
    try {
      recognizer?.cancel()
      recognizer?.destroy()
    } catch (_: Exception) {}
    recognizer = null
    p?.resolve(mapOf("choice" to "", "transcript" to "", "cancelled" to true))
  }
}
