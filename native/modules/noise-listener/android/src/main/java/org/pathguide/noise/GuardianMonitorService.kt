package org.pathguide.noise

import android.app.*
import android.content.Intent
import android.content.pm.ServiceInfo
import android.media.AudioAttributes
import android.media.RingtoneManager
import android.os.*
import org.json.JSONArray
import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.net.HttpURLConnection
import java.net.Proxy
import java.net.URI
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicInteger

/**
 * Local-network-only (LAN) background Guardian monitor for Android.
 * Polls the PC alert server over private Wi-Fi IPv4 while the screen is locked,
 * and fires lock-screen OS notifications with sound + vibration — zero cloud, zero FCM/APNs, zero Telegram.
 */
class GuardianMonitorService : Service() {
  companion object {
    @Volatile var running = false; private set
    @Volatile var serverUrl = ""; private set
    @Volatile var lastOkAt = 0L; private set
    @Volatile var lastError = ""; private set

    private const val STATUS_CHANNEL = "pathguide-lan-guardian"
    private const val SOS_CHANNEL = "pathguide-lan-sos"
    private const val ALERT_CHANNEL = "pathguide-lan-alerts"
    private const val STATUS_NOTICE_ID = 4201
    private const val SOS_NOTICE_ID = 4202
    private const val STOP_ACTION = "org.pathguide.guardian.STOP"

    fun snapshot(): Map<String, Any> = mapOf(
      "running" to running,
      "serverUrl" to serverUrl,
      "lastOkAt" to lastOkAt,
      "lastError" to lastError,
    )
  }

  @Volatile private var active = false
  private var token = ""
  private var baseUrl = ""
  private var wakeLock: PowerManager.WakeLock? = null
  private val worker = Executors.newSingleThreadScheduledExecutor()
  private val tracker = GuardianAlertTracker()
  private val alertNoticeCounter = AtomicInteger(4210)

  override fun onBind(intent: Intent?) = null

  override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
    if (intent?.action == STOP_ACTION) {
      stopSelf()
      return START_NOT_STICKY
    }
    try {
      val rawUrl = intent?.getStringExtra("serverUrl") ?: ""
      val rawToken = intent?.getStringExtra("token") ?: ""
      val normalized = RelayAddress.normalize(rawUrl)
      baseUrl = normalized
      token = rawToken
      serverUrl = normalized
      lastError = ""
      if (active) {
        return START_NOT_STICKY
      }
      tracker.reset()
      ensureChannels()
      val statusNotice = buildStatusNotification("Monitoring LAN alerts at ${normalized.removePrefix("http://")}")
      if (Build.VERSION.SDK_INT >= 29) {
        startForeground(STATUS_NOTICE_ID, statusNotice, ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC)
      } else {
        startForeground(STATUS_NOTICE_ID, statusNotice)
      }
      active = true
      running = true
      wakeLock = (getSystemService(POWER_SERVICE) as PowerManager)
        .newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "PathGuide:LanGuardian").apply { acquire() }
      worker.scheduleWithFixedDelay({ pollOnce() }, 0, 4, TimeUnit.SECONDS)
    } catch (e: Exception) {
      lastError = e.message ?: "Could not start LAN Guardian monitor"
      running = false
      stopSelf()
    }
    return START_NOT_STICKY
  }

  private fun ensureChannels() {
    if (Build.VERSION.SDK_INT < 26) return
    val mgr = getSystemService(NotificationManager::class.java)
    mgr.createNotificationChannel(
      NotificationChannel(STATUS_CHANNEL, "Guardian LAN monitoring", NotificationManager.IMPORTANCE_LOW)
    )
    val sosSound = RingtoneManager.getDefaultUri(RingtoneManager.TYPE_ALARM)
      ?: RingtoneManager.getDefaultUri(RingtoneManager.TYPE_NOTIFICATION)
    val sosChannel = NotificationChannel(SOS_CHANNEL, "Guardian LAN Emergency SOS", NotificationManager.IMPORTANCE_HIGH).apply {
      enableVibration(true)
      vibrationPattern = longArrayOf(0, 500, 200, 500, 200, 500)
      lockscreenVisibility = Notification.VISIBILITY_PUBLIC
      setBypassDnd(true)
      setSound(
        sosSound,
        AudioAttributes.Builder()
          .setUsage(AudioAttributes.USAGE_ALARM)
          .setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION)
          .build()
      )
    }
    val alertChannel = NotificationChannel(ALERT_CHANNEL, "Guardian LAN Safety Alerts", NotificationManager.IMPORTANCE_HIGH).apply {
      enableVibration(true)
      vibrationPattern = longArrayOf(0, 250, 150, 250)
      lockscreenVisibility = Notification.VISIBILITY_PUBLIC
    }
    mgr.createNotificationChannel(sosChannel)
    mgr.createNotificationChannel(alertChannel)
  }

  private fun launchIntent(): PendingIntent {
    val open = packageManager.getLaunchIntentForPackage(packageName) ?: Intent()
    return PendingIntent.getActivity(this, 0, open, PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
  }

  private fun buildStatusNotification(text: String): Notification {
    val stopAction = PendingIntent.getService(
      this,
      2,
      Intent(this, GuardianMonitorService::class.java).setAction(STOP_ACTION),
      PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
    )
    val builder = if (Build.VERSION.SDK_INT >= 26) Notification.Builder(this, STATUS_CHANNEL) else Notification.Builder(this)
    return builder
      .setContentTitle("PathGuide Guardian (LAN)")
      .setContentText(text)
      .setSmallIcon(android.R.drawable.ic_dialog_info)
      .setContentIntent(launchIntent())
      .setOngoing(true)
      .setOnlyAlertOnce(true)
      .addAction(Notification.Action.Builder(null, "Stop", stopAction).build())
      .build()
  }

  private fun postAlertNotification(id: Int, channel: String, title: String, body: String, critical: Boolean) {
    val mgr = getSystemService(NotificationManager::class.java)
    val builder = if (Build.VERSION.SDK_INT >= 26) Notification.Builder(this, channel) else Notification.Builder(this)
    builder
      .setContentTitle(title)
      .setContentText(body)
      .setSmallIcon(if (critical) android.R.drawable.ic_dialog_alert else android.R.drawable.ic_dialog_info)
      .setContentIntent(launchIntent())
      .setAutoCancel(true)
      .setCategory(if (critical) Notification.CATEGORY_ALARM else Notification.CATEGORY_STATUS)
    if (Build.VERSION.SDK_INT < 26) {
      @Suppress("DEPRECATION")
      builder.setPriority(if (critical) Notification.PRIORITY_MAX else Notification.PRIORITY_HIGH)
    }
    mgr.notify(id, builder.build())
  }

  private fun pollOnce() {
    if (!active) return
    var conn: HttpURLConnection? = null
    try {
      conn = URI("$baseUrl/api/events").toURL().openConnection(Proxy.NO_PROXY) as HttpURLConnection
      conn.connectTimeout = 2000
      conn.readTimeout = 2000
      conn.instanceFollowRedirects = false
      conn.useCaches = false
      if (token.isNotEmpty()) {
        conn.setRequestProperty("Authorization", "Bearer $token")
      }
      val code = conn.responseCode
      if (code == 401) {
        lastError = "Guardian sign-in expired"
        return
      }
      if (code != 200) {
        lastError = "Server HTTP $code"
        return
      }
      val raw = conn.inputStream.use { input ->
        val out = ByteArrayOutputStream()
        val buf = ByteArray(1024)
        while (true) {
          val n = input.read(buf)
          if (n < 0) break
          if (out.size() + n > 65536) break
          out.write(buf, 0, n)
        }
        out.toString(Charsets.UTF_8.name())
      }
      val root = JSONObject(raw)
      val arr = root.optJSONArray("events") ?: JSONArray()
      val events = ArrayList<LanEvent>(arr.length())
      for (i in 0 until arr.length()) {
        val obj = arr.optJSONObject(i) ?: continue
        val type = obj.optString("type", "")
        val ack = !obj.isNull("ack")
        events.add(
          LanEvent(
            id = obj.optString("id", ""),
            type = type,
            acked = ack,
            title = GuardianAlertTracker.defaultTitle(type),
          )
        )
      }
      lastOkAt = SystemClock.elapsedRealtime()
      lastError = ""
      val diff = tracker.accept(events)
      if (diff.newSos != null) {
        postAlertNotification(
          SOS_NOTICE_ID,
          SOS_CHANNEL,
          "Emergency SOS — Wearer Needs Help",
          "Open PathGuide and tap I’m Responding.",
          true
        )
      }
      for (warning in diff.newWarnings) {
        val noticeId = alertNoticeCounter.incrementAndGet()
        postAlertNotification(
          noticeId,
          ALERT_CHANNEL,
          "PathGuide Alert",
          warning.title,
          false
        )
      }
    } catch (e: Exception) {
      lastError = e.message ?: "Reconnecting to LAN server"
    } finally {
      conn?.disconnect()
    }
  }

  override fun onDestroy() {
    active = false
    running = false
    worker.shutdownNow()
    wakeLock?.let { if (it.isHeld) it.release() }
    wakeLock = null
    stopForeground(STOP_FOREGROUND_REMOVE)
    super.onDestroy()
  }
}
