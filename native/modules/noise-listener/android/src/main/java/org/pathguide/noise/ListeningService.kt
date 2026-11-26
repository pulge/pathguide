package org.pathguide.noise

import android.app.*
import android.content.Intent
import android.content.pm.ServiceInfo
import android.media.AudioFormat
import android.media.AudioRecord
import android.media.MediaRecorder
import android.os.*
import org.json.JSONObject
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean

/** Owns capture, detection AND HTTP independently of the React Native runtime. */
class ListeningService : Service() {
  companion object {
    @Volatile var state = ListeningState(); private set
    private const val CHANNEL = "pathguide-listening"
    private const val NOTICE = 4101
    private const val STOP = "org.pathguide.noise.STOP"
  }
  private var session = ListeningState()
  @Volatile private var active = false
  @Volatile private var recorder: AudioRecord? = null
  @Volatile private var lastFrameAt = 0L
  private var wakeLock: PowerManager.WakeLock? = null
  private var transport: RelayTransport? = null
  private val main = Handler(Looper.getMainLooper())
  private val healthWorker = Executors.newSingleThreadScheduledExecutor()
  private val eventWorker = Executors.newSingleThreadExecutor()
  private val sending = AtomicBoolean(false)

  override fun onBind(intent: Intent?) = null

  override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
    if (intent?.action == STOP) { stopSelf(); return START_NOT_STICKY }
    if (active) return START_NOT_STICKY
    try {
      val url = RelayAddress.normalize(intent?.getStringExtra("relayUrl") ?: "")
      session = ListeningState(url)
      state = session
      session.update { running = true; message = "Starting microphone" }
      val manager = getSystemService(NotificationManager::class.java)
      if (Build.VERSION.SDK_INT >= 26) manager.createNotificationChannel(
        NotificationChannel(CHANNEL, "Noise listening", NotificationManager.IMPORTANCE_LOW)
      )
      val notice = notification("Starting microphone")
      if (Build.VERSION.SDK_INT >= 29) startForeground(NOTICE, notice, ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE)
      else startForeground(NOTICE, notice)
      transport = RelayTransport(url)
      active = true
      lastFrameAt = SystemClock.elapsedRealtime()
      wakeLock = (getSystemService(POWER_SERVICE) as PowerManager)
        .newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "PathGuide:NoiseListener").apply { acquire() }
      healthWorker.scheduleWithFixedDelay({ checkRelay() }, 0, 2, TimeUnit.SECONDS)
      Thread({ capture() }, "PathGuide microphone").start()
    } catch (e: Exception) {
      session.update { running = false; message = "Cannot start listening: ${e.message ?: "microphone unavailable"}" }
      stopSelf()
    }
    // Never try to restart a microphone service from the background after process death.
    return START_NOT_STICKY
  }

  private fun notification(text: String): Notification {
    val open = packageManager.getLaunchIntentForPackage(packageName)!!
    val openAction = PendingIntent.getActivity(this, 0, open, PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
    val stopAction = PendingIntent.getService(this, 1, Intent(this, ListeningService::class.java).setAction(STOP),
      PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
    val builder = if (Build.VERSION.SDK_INT >= 26) Notification.Builder(this, CHANNEL) else Notification.Builder(this)
    return builder.setContentTitle("PathGuide listening").setContentText(text)
      .setSmallIcon(android.R.drawable.ic_btn_speak_now).setContentIntent(openAction)
      .setOngoing(true).setOnlyAlertOnce(true)
      .addAction(Notification.Action.Builder(null, "Stop listening", stopAction).build()).build()
  }

  private fun checkRelay() {
    if (!active) return
    if (SystemClock.elapsedRealtime() - lastFrameAt > 3_000) {
      session.update { message = "Listening stopped: microphone stopped supplying sound levels" }
      main.post { if (active) stopSelf() }
      return
    }
    var text = "Listening; PC relay unavailable"
    try {
      val result = JSONObject(transport!!.request())
      val band = result.getBoolean("band")
      val audio = result.getBoolean("audio")
      if (active) session.update {
        relay = true; this.band = band; this.audio = audio; checkedAt = SystemClock.elapsedRealtime()
      }
      text = if (!band) "Listening; band disconnected" else if (!audio) "Listening; speaker link unavailable" else "Listening; band and speaker links connected"
    } catch (_: Exception) {
      if (active) session.update { relay = false; band = false; audio = false; checkedAt = SystemClock.elapsedRealtime() }
    }
    val noticeText = text
    main.post { if (active) getSystemService(NotificationManager::class.java).notify(NOTICE, notification(noticeText)) }
  }

  private fun capture() {
    var audio: AudioRecord? = null
    try {
      val rate = 16_000
      val frame = ShortArray(rate / 10) // 100 ms RMS; no recording file or PCM upload.
      val minimum = AudioRecord.getMinBufferSize(rate, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT)
      check(minimum > 0) { "16 kHz microphone capture is unavailable on this phone" }
      audio = AudioRecord(MediaRecorder.AudioSource.VOICE_RECOGNITION, rate, AudioFormat.CHANNEL_IN_MONO,
        AudioFormat.ENCODING_PCM_16BIT, maxOf(minimum, frame.size * 4))
      check(audio.state == AudioRecord.STATE_INITIALIZED) { "Microphone could not initialize" }
      recorder = audio
      if (!active) return
      audio.startRecording()
      check(audio.recordingState == AudioRecord.RECORDSTATE_RECORDING) { "Microphone is unavailable" }
      val detector = NoiseDetector()
      while (active) {
        var used = 0
        while (used < frame.size && active) {
          val count = audio.read(frame, used, frame.size - used, AudioRecord.READ_BLOCKING)
          check(count > 0) { "Microphone stopped or was taken by another app" }
          used += count
        }
        if (!active) break
        if (Build.VERSION.SDK_INT >= 29) check(audio.activeRecordingConfiguration?.isClientSilenced != true) {
          "Android silenced the microphone. Stop the other recording app, then start again."
        }
        val now = SystemClock.elapsedRealtime()
        lastFrameAt = now
        val kind = detector.accept(NoiseDetector.dbfs(frame), now)
        session.update {
          calibrated = detector.calibrated; dbfs = detector.level; baseline = detector.baseline
          message = if (calibrated) "Listening" else "Learning quiet level — wait 3 seconds"
        }
        if (kind != null) sendEvent(kind, now)
      }
    } catch (e: Exception) {
      if (active) session.update { message = "Listening stopped: ${e.message ?: "microphone error"}" }
    } finally {
      try { audio?.stop() } catch (_: Exception) { }
      audio?.release()
      recorder = null
      main.post { if (active) stopSelf() }
    }
  }

  private fun sendEvent(kind: String, detectedAt: Long) {
    if (!active || !sending.compareAndSet(false, true)) return // no event backlog
    session.update { lastEvent = "$kind detected; contacting relay" }
    eventWorker.execute {
      try {
        if (!active) return@execute
        if (SystemClock.elapsedRealtime() - detectedAt > 250) {
          session.update { lastEvent = "$kind: expired before send; not retried" }
          return@execute
        }
        val result = JSONObject(transport!!.request(kind))
        val elapsed = SystemClock.elapsedRealtime() - detectedAt
        val description = if (!result.getBoolean("sent")) {
          "held: ${result.optString("reason", "relay declined") }"
        } else if (!result.isNull("motor_ms") && result.optBoolean("voice", false)) {
          "relay reports motor and voice sent"
        } else { "relay reports incomplete output" }
        if (active) session.update { lastEvent = "$kind: $description (${elapsed} ms to reply; playback unconfirmed)" }
      } catch (_: Exception) {
        if (active) session.update { lastEvent = "$kind: relay reply unavailable; delivery unknown, not retried" }
      } finally { sending.set(false) }
    }
  }

  override fun onDestroy() {
    active = false
    transport?.close()
    healthWorker.shutdownNow()
    eventWorker.shutdownNow()
    try { recorder?.stop() } catch (_: Exception) { }
    wakeLock?.let { if (it.isHeld) it.release() }
    wakeLock = null
    session.update {
      running = false; calibrated = false
      if (!message.startsWith("Listening stopped:") && !message.startsWith("Cannot start")) message = "Stopped"
      relay = false; band = false; audio = false
    }
    stopForeground(STOP_FOREGROUND_REMOVE)
    super.onDestroy()
  }
}
