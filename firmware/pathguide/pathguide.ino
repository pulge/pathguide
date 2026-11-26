#include <WiFi.h>
#include <WiFiUdp.h>
#include <Wire.h>
#include "Camera.h"

// Wi-Fi name and password live in secrets.h (gitignored).
// Copy secrets.example.h to secrets.h and fill it in.
#if __has_include("secrets.h")
#include "secrets.h"
#else
#error "Missing firmware/pathguide/secrets.h: copy secrets.example.h to secrets.h and enter your Wi-Fi name and password."
#endif

#if ESP_ARDUINO_VERSION_MAJOR >= 3
#include <ESP_I2S.h>
#else
#include <driver/i2s.h>
#endif

const char* WIFI_SSID = SECRET_WIFI_SSID;
const char* WIFI_PASS = SECRET_WIFI_PASS;

#define DISCOVERY_PORT 8888
#define STREAM_PORT    9999
#define AUDIO_PORT     10000
#define LIDAR_PORT     10001

// R-03: Wi-Fi supervision (see wifiTask).
#define WIFI_ATTEMPT_TIMEOUT_MS 15000  // restart a connection attempt that hasn't succeeded by now
#define WIFI_CHECK_MS           500

// TF-Luna I2C wiring. GPIO16/17 from common ESP32 diagrams cannot be used on
// this camera board because they carry camera pixel data. Wire TF-Luna SDA to
// GPIO1, SCL to GPIO2, Mode to GND, plus 5V and GND. TF-Luna power is
// specified for 3.7-5.2V; its SDA/SCL logic level is still 3.3V.
#define LIDAR_SDA_PIN  1
#define LIDAR_SCL_PIN  2
#define LIDAR_ADDRESS  0x10
#define LIDAR_RATE_MS  100
#define COMMAND_POLL_MS 5   // how often server commands are read (R-04)

// On-device obstacle warning (FR-1, ADR-0003). Runs inside lidarTask with no network,
// server or AI involved, so it keeps working when Wi-Fi drops.
#define OBSTACLE_DEFAULT_CM       150   // vibrate when a valid reading is closer than this
#define OBSTACLE_MIN_CM           30    // CFG,OBSTACLE_CM is clamped to this range
#define OBSTACLE_MAX_CM           400
#define OBSTACLE_PULSE_MS         250
#define OBSTACLE_COOLDOWN_MS      1500  // minimum time between local warnings
#define OBSTACLE_CONFIRM_READINGS 2     // consecutive close readings (about 200 ms at 10 Hz)

// Change this pin if your ESP32-S3 camera board uses a different white LED.
// GPIO48 is the common onboard LED/flash output on ESP32-S3 camera boards.
#define FLASHLIGHT_PIN         48
#define FLASHLIGHT_ACTIVE_HIGH true

// GPIO3 is a CONTROL SIGNAL ONLY for a MOSFET/transistor driver.
// Never connect a coin vibration motor directly to this pin.
#define VIBRATION_MOTOR_PIN         3
#define VIBRATION_MOTOR_ACTIVE_HIGH true

// MAX98357 wiring for the selected AI Thinker ESP32-S3 camera board.
// Change these only if your board does not expose one of these unused pins.
#define AUDIO_BCLK_PIN 14
#define AUDIO_LRC_PIN  21
#define AUDIO_DOUT_PIN 47
#define AUDIO_RATE     12000

static const char* PING_MAGIC  = "BADGEBETA_DISCOVER";
static const char* HERE_PREFIX = "BADGEBETA_HERE";
static const char* START_MAGIC = "BADGEBETA_START";

WiFiUDP udp;
WiFiServer tcpServer(STREAM_PORT);
WiFiServer* audioServer = nullptr;
WiFiServer* lidarServer = nullptr;
WiFiClient streamClient;
TwoWire* lidarWire = nullptr;

#if ESP_ARDUINO_VERSION_MAJOR >= 3
I2SClass* audioI2S = nullptr;
#endif

bool handshakeDone = false;
String handshakeBuffer = "";
bool flashlightOn = false;
bool vibrationMotorOn = false;
unsigned long vibrationMotorOffAt = 0;
// R-15 & R-16/R-09: motor priority arbitration and non-blocking vibration patterns.
portMUX_TYPE motorMux = portMUX_INITIALIZER_UNLOCKED;
volatile bool obstacleMotorActive = false;
unsigned long obstacleMotorHoldUntil = 0;
bool remotePatternActive = false;
bool remotePatternInGap = false;
unsigned long remotePatternNextAt = 0;
unsigned long remotePatternOnMs = 0;
unsigned long remotePatternOffMs = 0;
uint8_t remotePatternRemaining = 0;
// R-08: backward-compatible audio interrupt (local obstacle or AUDIO,STOP).
volatile bool audioClipPlaying = false;
volatile bool audioInterruptRequested = false;
volatile uint16_t obstacleThresholdCm = OBSTACLE_DEFAULT_CM;
bool lidarReady = false;
volatile bool netServicesStarted = false;   // set by wifiTask once Wi-Fi is first up
volatile bool udpRestartRequested = false;  // set after a reconnect; handled in loop()
String telemetryCommand = "";

bool initAudio();
void audioTask(void* parameter);
void requestAudioInterrupt();
void cameraStreamTask(void* parameter);
void wifiTask(void* parameter);
void startNetworkServices();
void handleDiscovery();
void handleStreaming();
bool readAudioExact(WiFiClient& client, uint8_t* buffer, size_t length);
bool readAudioHandshake(WiFiClient& client);
bool writeAudio(const uint8_t* data, size_t length);
bool writeStreamExact(WiFiClient& client, const uint8_t* data, size_t length);
bool isCompleteJpeg(const camera_fb_t* frame);
bool initLidar();
bool readLidar(uint16_t& distanceCm, uint16_t& strength, float& temperatureC);
void lidarTask(void* parameter);
bool checkLocalObstacle(bool valid, uint16_t distanceCm);
void setFlashlight(bool enabled);
void setVibrationMotor(bool enabled);
void triggerLocalObstacleMotor();
void pulseVibrationMotor(unsigned long durationMs);
void startRemoteVibrationPattern(unsigned long onMs, unsigned long offMs, uint8_t count);
void updateVibrationMotor();
void handleTelemetryCommands(WiFiClient& client);
void setup() {
  Serial.begin(115200);
  Serial0.begin(115200);
  delay(100);
  Serial.println("BOOT 1: setup entered");
  Serial0.println("BOOT 1: setup entered");
  delay(400);
  Serial0.println("\nBADGEbeta ESP32-S3 camera streamer starting...");
  Serial0.printf("ESP32 Arduino core: %s\n", ESP_ARDUINO_VERSION_STR);
  ESP_LOGE("BADGEbeta", "CURRENT STREAMER BUILD %s %s", __DATE__, __TIME__);

  Serial0.println("DIAG: starting camera init...");
  if (!initCamera()) {
    Serial0.println("FATAL: camera init failed. Check board selection and pins.");
    while (true) { delay(1000); }
  }
  Serial0.println("DIAG: camera init OK");

  pinMode(FLASHLIGHT_PIN, OUTPUT);
  setFlashlight(false);
  pinMode(VIBRATION_MOTOR_PIN, OUTPUT);
  setVibrationMotor(false);

  // R-03: nothing below waits for Wi-Fi. The LiDAR task (which holds the on-device
  // obstacle warning, R-02) starts first and runs whether or not Wi-Fi ever connects.
  lidarReady = initLidar();
  xTaskCreatePinnedToCore(lidarTask, "badge-telemetry", 4096,
                          nullptr, 1, nullptr, 0);
  xTaskCreatePinnedToCore(cameraStreamTask, "badge-camera", 8192,
                          nullptr, 4, nullptr, 1);

  // Non-blocking connect. wifiTask retries, reconnects after a drop, and starts the
  // network services (UDP, camera, audio, telemetry sockets) the first time Wi-Fi is up.
  WiFi.persistent(false);
  WiFi.mode(WIFI_STA);
  WiFi.setSleep(false);
  WiFi.setAutoReconnect(true);
  WiFi.begin(WIFI_SSID, WIFI_PASS);
  xTaskCreatePinnedToCore(wifiTask, "badge-wifi", 6144,
                          nullptr, 1, nullptr, 0);
  Serial0.printf("LiDAR %s; Wi-Fi connecting in the background\n",
                 lidarReady ? "ready" : "disabled");
  Serial0.println("DIAG: setup complete, entering loop");
}

void loop() {
  // After a Wi-Fi drop the discovery socket is re-opened here, on the thread that uses it.
  if (udpRestartRequested) {
    udp.stop();
    udp.begin(DISCOVERY_PORT);
    udpRestartRequested = false;
  }
  if (netServicesStarted) handleDiscovery();
  updateVibrationMotor();
  delay(5);
}

void cameraStreamTask(void* parameter) {
  while (true) {
    if (netServicesStarted) {
      handleStreaming();
      vTaskDelay(pdMS_TO_TICKS(1));
    } else {
      vTaskDelay(pdMS_TO_TICKS(100));  // Wi-Fi not up yet
    }
  }
}

// R-03: owns the Wi-Fi connection. Never blocks setup(), retries a stuck connection
// attempt, and notices a mid-walk drop. The first time Wi-Fi is up it starts the network
// services; after a later reconnect it re-opens the UDP discovery socket.
void wifiTask(void* parameter) {
  bool wasConnected = false;
  unsigned long attemptStart = millis();
  while (true) {
    if (WiFi.status() == WL_CONNECTED) {
      if (!wasConnected) {
        wasConnected = true;
        Serial0.printf("Wi-Fi: connected, IP %s, MAC %s\n",
                       WiFi.localIP().toString().c_str(), WiFi.macAddress().c_str());
        if (!netServicesStarted) startNetworkServices();
        else udpRestartRequested = true;
      }
    } else {
      if (wasConnected) {
        wasConnected = false;
        attemptStart = millis();
        Serial0.println("Wi-Fi: connection lost, reconnecting");
      }
      if (millis() - attemptStart > WIFI_ATTEMPT_TIMEOUT_MS) {
        Serial0.println("Wi-Fi: still not connected, retrying");
        WiFi.disconnect();
        WiFi.begin(WIFI_SSID, WIFI_PASS);
        attemptStart = millis();
      }
    }
    vTaskDelay(pdMS_TO_TICKS(WIFI_CHECK_MS));
  }
}

// Starts everything that needs a network. Called once, the first time Wi-Fi is up.
void startNetworkServices() {
  udp.begin(DISCOVERY_PORT);
  tcpServer.begin();
  bool audioReady = initAudio();
  if (audioReady) {
    audioServer = new WiFiServer(AUDIO_PORT);
    audioServer->begin();
    xTaskCreatePinnedToCore(audioTask, "badge-audio", 6144,
                            nullptr, 2, nullptr, 0);
  }
  WiFiServer* telemetryServer = new WiFiServer(LIDAR_PORT);
  telemetryServer->begin();
  lidarServer = telemetryServer;  // lidarTask starts accepting once this is set
  netServicesStarted = true;
  Serial0.printf("UDP discovery %d, camera TCP %d, audio TCP %d (%s), telemetry TCP %d\n",
                 DISCOVERY_PORT, STREAM_PORT, AUDIO_PORT,
                 audioReady ? "ready" : "disabled", LIDAR_PORT);
}

void handleDiscovery() {
  int packetSize = udp.parsePacket();
  if (packetSize <= 0) return;

  char buf[64];
  int n = udp.read(buf, sizeof(buf) - 1);
  if (n <= 0) return;
  buf[n] = '\0';

  if (strncmp(buf, PING_MAGIC, strlen(PING_MAGIC)) == 0) {
    String reply = String(HERE_PREFIX) + " " + WiFi.macAddress() +
                   " " + WiFi.localIP().toString() + ":" + STREAM_PORT;
    udp.beginPacket(udp.remoteIP(), udp.remotePort());
    udp.print(reply);
    udp.endPacket();
    Serial.println("Discovery: answered");
  }
}

void handleStreaming() {
  if (!streamClient || !streamClient.connected()) {
    WiFiClient newClient = tcpServer.accept();
    if (newClient) {
      newClient.setNoDelay(true);
      streamClient = newClient;
      handshakeDone = false;
      handshakeBuffer = "";
      Serial.printf("Stream: client connected from %s\n",
                    newClient.remoteIP().toString().c_str());
    }
    return;
  }

  if (!handshakeDone) {
    while (streamClient.available()) {
      char c = streamClient.read();
      handshakeBuffer += c;
      if (handshakeBuffer.indexOf(START_MAGIC) >= 0) {
        handshakeDone = true;
        Serial.printf("Stream: handshake OK (len=%d), streaming\n",
                      handshakeBuffer.length());
        break;
      }
      // Keep buffer from growing unbounded (paranoia guard)
      if (handshakeBuffer.length() > 256) {
        handshakeBuffer = handshakeBuffer.substring(handshakeBuffer.length() - 64);
      }
    }
    if (!handshakeDone) return;
  }

  camera_fb_t* fb = cameraCaptureFrame();
  if (!fb) {
    Serial.println("Stream: frame capture failed");
    return;
  }

  if (!isCompleteJpeg(fb)) {
    Serial0.printf("Stream: discarded corrupt JPEG (%u bytes)\n", fb->len);
    cameraReturnFrame(fb);
    return;
  }

  uint32_t len = fb->len;
  uint8_t header[4] = {
    (uint8_t)(len >> 24),
    (uint8_t)(len >> 16),
    (uint8_t)(len >> 8),
    (uint8_t)len
  };
  bool sent = writeStreamExact(streamClient, header, sizeof(header)) &&
              writeStreamExact(streamClient, fb->buf, fb->len);

  cameraReturnFrame(fb);
  if (!sent) {
    Serial0.println("Stream: incomplete frame send; closing client to preserve framing");
    streamClient.stop();
  }
}

bool isCompleteJpeg(const camera_fb_t* frame) {
  if (!frame || !frame->buf || frame->len < 4) return false;
  if (frame->buf[0] != 0xFF || frame->buf[1] != 0xD8) return false;
  size_t first = frame->len > 64 ? frame->len - 64 : 2;
  for (size_t i = frame->len - 1; i > first; i--) {
    if (frame->buf[i - 1] == 0xFF && frame->buf[i] == 0xD9) return true;
  }
  return false;
}

bool writeStreamExact(WiFiClient& client, const uint8_t* data, size_t length) {
  size_t sent = 0;
  unsigned long lastProgress = millis();
  while (sent < length && client.connected()) {
    size_t count = client.write(data + sent, length - sent);
    if (count > 0) {
      sent += count;
      lastProgress = millis();
    } else {
      if (millis() - lastProgress > 1000) return false;
      delay(1);
    }
  }
  return sent == length;
}

bool initAudio() {
#if ESP_ARDUINO_VERSION_MAJOR >= 3
  // Construct optional drivers here rather than during global startup. This
  // keeps failures visible after the BOOT marker instead of before setup().
  audioI2S = new I2SClass();
  audioI2S->setPins(AUDIO_BCLK_PIN, AUDIO_LRC_PIN, AUDIO_DOUT_PIN);
  if (!audioI2S->begin(I2S_MODE_STD, AUDIO_RATE,
                       I2S_DATA_BIT_WIDTH_16BIT, I2S_SLOT_MODE_STEREO)) {
    Serial0.println("Audio: I2S initialization failed");
    return false;
  }
#else
  i2s_config_t config = {};
  config.mode = (i2s_mode_t)(I2S_MODE_MASTER | I2S_MODE_TX);
  config.sample_rate = AUDIO_RATE;
  config.bits_per_sample = I2S_BITS_PER_SAMPLE_16BIT;
  config.channel_format = I2S_CHANNEL_FMT_RIGHT_LEFT;
  config.communication_format = I2S_COMM_FORMAT_STAND_I2S;
  config.intr_alloc_flags = ESP_INTR_FLAG_LEVEL1;
  config.dma_buf_count = 12;
  config.dma_buf_len = 512;
  config.use_apll = false;
  config.tx_desc_auto_clear = true;
  config.fixed_mclk = 0;

  i2s_pin_config_t pins = {};
  pins.mck_io_num = I2S_PIN_NO_CHANGE;
  pins.bck_io_num = AUDIO_BCLK_PIN;
  pins.ws_io_num = AUDIO_LRC_PIN;
  pins.data_out_num = AUDIO_DOUT_PIN;
  pins.data_in_num = I2S_PIN_NO_CHANGE;

  if (i2s_driver_install(I2S_NUM_1, &config, 0, nullptr) != ESP_OK ||
      i2s_set_pin(I2S_NUM_1, &pins) != ESP_OK) {
    Serial0.println("Audio: I2S initialization failed");
    return false;
  }
#endif
  Serial0.printf("Audio: MAX98357 ready, BCLK=%d LRC=%d DIN=%d, %d Hz\n",
                 AUDIO_BCLK_PIN, AUDIO_LRC_PIN, AUDIO_DOUT_PIN, AUDIO_RATE);
  return true;
}

void audioTask(void* parameter) {
  uint8_t mono[1024];
  uint8_t stereo[2048];

  while (true) {
    WiFiClient client = audioServer ? audioServer->accept() : WiFiClient();
    if (!client) {
      vTaskDelay(pdMS_TO_TICKS(10));
      continue;
    }

    client.setNoDelay(true);
    Serial0.printf("Audio: client connected from %s\n",
                   client.remoteIP().toString().c_str());
    if (!readAudioHandshake(client)) {
      Serial0.println("Audio: invalid or incomplete handshake");
      client.stop();
      continue;
    }

    while (client.connected()) {
      uint8_t header[4];
      if (!readAudioExact(client, header, sizeof(header))) break;
      uint32_t remaining = ((uint32_t)header[0] << 24) |
                           ((uint32_t)header[1] << 16) |
                           ((uint32_t)header[2] << 8) |
                           (uint32_t)header[3];
      if (remaining == 0 || remaining > 2 * 1024 * 1024 || (remaining & 1)) {
        Serial0.printf("Audio: rejected PCM length %lu\n", (unsigned long)remaining);
        break;
      }

      // R-08: allow urgent local obstacle or AUDIO,STOP to interrupt an active clip
      // without breaking BADGE_AUDIO_V1 TCP framing.
      audioInterruptRequested = false;
      audioClipPlaying = true;
      bool interrupted = false;

      while (remaining > 0 && client.connected()) {
        size_t chunk = remaining > sizeof(mono) ? sizeof(mono) : remaining;
        if (!readAudioExact(client, mono, chunk)) {
          client.stop();
          remaining = 0;
          break;
        }

        if (!interrupted && audioInterruptRequested) {
          interrupted = true;
          memset(stereo, 0, sizeof(stereo));
          writeAudio(stereo, sizeof(stereo));
          Serial0.println("Audio: interrupted playing clip for urgent alert (R-08)");
        }

        if (!interrupted) {
          // Duplicate mono samples into left and right I2S slots. This works
          // with either MAX98357 channel-selection setting.
          for (size_t source = 0, target = 0; source < chunk; source += 2) {
            stereo[target++] = mono[source];
            stereo[target++] = mono[source + 1];
            stereo[target++] = mono[source];
            stereo[target++] = mono[source + 1];
          }
          if (!writeAudio(stereo, chunk * 2)) {
            client.stop();
            remaining = 0;
            break;
          }
        }
        remaining -= chunk;
      }
      audioClipPlaying = false;
      audioInterruptRequested = false;
    }

    client.stop();
    Serial0.println("Audio: client disconnected");
  }
}

void requestAudioInterrupt() {
  if (audioClipPlaying) {
    audioInterruptRequested = true;
  }
}

bool readAudioHandshake(WiFiClient& client) {
  static const char expected[] = "BADGE_AUDIO_V1\n";
  for (size_t i = 0; i < sizeof(expected) - 1; i++) {
    uint8_t value;
    if (!readAudioExact(client, &value, 1) || value != (uint8_t)expected[i])
      return false;
  }
  return true;
}

bool readAudioExact(WiFiClient& client, uint8_t* buffer, size_t length) {
  size_t received = 0;
  while (received < length && client.connected()) {
    int count = client.read(buffer + received, length - received);
    if (count > 0) {
      received += count;
    } else {
      vTaskDelay(pdMS_TO_TICKS(1));
    }
  }
  return received == length;
}

bool writeAudio(const uint8_t* data, size_t length) {
#if ESP_ARDUINO_VERSION_MAJOR >= 3
  size_t written = 0;
  while (written < length) {
    size_t count = audioI2S->write(data + written, length - written);
    if (count == 0) return false;
    written += count;
  }
  return true;
#else
  size_t written = 0;
  return i2s_write(I2S_NUM_1, data, length, &written, portMAX_DELAY) == ESP_OK &&
         written == length;
#endif
}

bool initLidar() {
  // The ESP32-S3 camera driver owns hardware I2C controller 1 for SCCB.
  // Arduino's global Wire object uses controller 0, so use it for TF-Luna.
  lidarWire = &Wire;
  if (!lidarWire->begin(LIDAR_SDA_PIN, LIDAR_SCL_PIN, 400000)) {
    Serial0.println("LiDAR: I2C initialization failed");
    return false;
  }
  lidarWire->beginTransmission(LIDAR_ADDRESS);
  if (lidarWire->endTransmission() != 0) {
    Serial0.printf("LiDAR: TF-Luna not found at 0x%02X (SDA=%d SCL=%d)\n",
                   LIDAR_ADDRESS, LIDAR_SDA_PIN, LIDAR_SCL_PIN);
    return false;
  }
  Serial0.printf("LiDAR: TF-Luna ready at 0x%02X, SDA=%d SCL=%d\n",
                 LIDAR_ADDRESS, LIDAR_SDA_PIN, LIDAR_SCL_PIN);
  return true;
}

bool readLidar(uint16_t& distanceCm, uint16_t& strength, float& temperatureC) {
  // TF-Luna I2C registers 0x00..0x05: distance, amplitude, temperature.
  if (!lidarWire) return false;
  lidarWire->beginTransmission(LIDAR_ADDRESS);
  lidarWire->write((uint8_t)0x00);
  if (lidarWire->endTransmission(false) != 0 ||
      lidarWire->requestFrom((uint8_t)LIDAR_ADDRESS, (uint8_t)6) != 6) {
    return false;
  }

  distanceCm = lidarWire->read() | ((uint16_t)lidarWire->read() << 8);
  strength = lidarWire->read() | ((uint16_t)lidarWire->read() << 8);
  uint16_t rawTemperature = lidarWire->read() | ((uint16_t)lidarWire->read() << 8);
  temperatureC = rawTemperature / 100.0f;
  return distanceCm > 0 && distanceCm != 0xFFFF &&
         strength >= 100 && strength != 0xFFFF;
}

void lidarTask(void* parameter) {
  WiFiClient client;
  unsigned long nextSampleAt = 0;
  while (true) {
    if (!client || !client.connected()) {
      client = lidarServer ? lidarServer->accept() : WiFiClient();
      if (client) {
        client.setNoDelay(true);
        Serial0.printf("LiDAR: client connected from %s\n",
                       client.remoteIP().toString().c_str());
      }
    }

    // R-04: server commands (FLASH, MOTOR, CFG) are read every COMMAND_POLL_MS instead of
    // once per telemetry cycle, so they wait about 5 ms instead of up to 100 ms.
    bool connected = client && client.connected();
    if (connected) handleTelemetryCommands(client);

    // The LiDAR is still sampled every LIDAR_RATE_MS. R-02's debounce counts readings and
    // assumes this 10 Hz rate: don't change one without the other.
    if ((long)(millis() - nextSampleAt) >= 0) {
      nextSampleAt = millis() + LIDAR_RATE_MS;  // from now, so a stall never causes a burst of reads
      uint16_t distanceCm = 0;
      uint16_t strength = 0;
      float temperatureC = 0;
      bool valid = readLidar(distanceCm, strength, temperatureC);
      // Fast path first: this must never wait for, or depend on, the network.
      bool localWarning = checkLocalObstacle(valid, distanceCm);
      if (connected) {
        // One newline-delimited sample: LIDAR,distance_cm,strength,temp_c,valid
        client.printf("LIDAR,%u,%u,%.1f,%u\n", distanceCm, strength,
                      temperatureC, valid ? 1 : 0);
        client.printf("FLASH,%u\n", flashlightOn ? 1 : 0);
        client.printf("MOTOR,%u\n", vibrationMotorOn ? 1 : 0);
        // Tell the server the device already warned, so it can add a voice alert
        // without sending a duplicate vibration.
        if (localWarning) client.printf("LOCAL,OBSTACLE,%u\n", distanceCm);
      }
    }
    vTaskDelay(pdMS_TO_TICKS(COMMAND_POLL_MS));
  }
}

// Vibrates by itself when a valid LiDAR reading is closer than obstacleThresholdCm.
// Returns true on the cycle where a local warning was started. Debounced
// (OBSTACLE_CONFIRM_READINGS) and rate-limited (OBSTACLE_COOLDOWN_MS).
bool checkLocalObstacle(bool valid, uint16_t distanceCm) {
  static uint8_t closeReadings = 0;
  static bool warnedBefore = false;
  static unsigned long lastWarnAt = 0;

  if (valid && distanceCm < obstacleThresholdCm) {
    if (closeReadings < 255) closeReadings++;
  } else {
    closeReadings = 0;
  }

  if (closeReadings < OBSTACLE_CONFIRM_READINGS) return false;
  unsigned long now = millis();
  if (warnedBefore && now - lastWarnAt < OBSTACLE_COOLDOWN_MS) return false;

  warnedBefore = true;
  lastWarnAt = now;
  triggerLocalObstacleMotor();
  requestAudioInterrupt();
  Serial0.printf("LiDAR: local obstacle warning at %u cm (threshold %u cm)\n",
                 distanceCm, (unsigned)obstacleThresholdCm);
  return true;
}

void setFlashlight(bool enabled) {
  flashlightOn = enabled;
  digitalWrite(FLASHLIGHT_PIN,
               enabled == FLASHLIGHT_ACTIVE_HIGH ? HIGH : LOW);
}

void setVibrationMotor(bool enabled) {
  vibrationMotorOn = enabled;
  digitalWrite(VIBRATION_MOTOR_PIN,
               enabled == VIBRATION_MOTOR_ACTIVE_HIGH ? HIGH : LOW);
}

// R-15: Local close-obstacle motor warning always wins and preempts any remote motor command
// or multi-pulse noise pattern, holding priority for OBSTACLE_COOLDOWN_MS.
void triggerLocalObstacleMotor() {
  unsigned long now = millis();
  portENTER_CRITICAL(&motorMux);
  remotePatternActive = false;
  remotePatternInGap = false;
  remotePatternRemaining = 0;
  obstacleMotorActive = true;
  obstacleMotorHoldUntil = now + OBSTACLE_COOLDOWN_MS;
  vibrationMotorOffAt = now + OBSTACLE_PULSE_MS;
  setVibrationMotor(true);
  portEXIT_CRITICAL(&motorMux);
}

// R-15: Remote single-pulse MOTOR,<ms> (backward compatible) yields during local obstacle priority.
void pulseVibrationMotor(unsigned long durationMs) {
  if (durationMs < 50) durationMs = 50;
  if (durationMs > 2000) durationMs = 2000;
  unsigned long now = millis();
  bool dropped = false;
  portENTER_CRITICAL(&motorMux);
  if (obstacleMotorActive || (long)(now - obstacleMotorHoldUntil) < 0) {
    dropped = true;
  } else {
    remotePatternActive = false;
    remotePatternInGap = false;
    remotePatternRemaining = 0;
    vibrationMotorOffAt = now + durationMs;
    setVibrationMotor(true);
  }
  portEXIT_CRITICAL(&motorMux);
  if (dropped) {
    Serial0.println("Motor: dropped remote pulse during local obstacle priority (R-15)");
  }
}

// R-16 / R-09: Non-blocking multi-pulse pattern MOTOR,<on_ms>,<off_ms>,<count> so noise alerts
// feel distinct from the single obstacle warning pulse while still yielding to R-15.
void startRemoteVibrationPattern(unsigned long onMs, unsigned long offMs, uint8_t count) {
  if (onMs < 50) onMs = 50;
  if (onMs > 2000) onMs = 2000;
  if (offMs < 50) offMs = 50;
  if (offMs > 2000) offMs = 2000;
  if (count < 1) count = 1;
  if (count > 5) count = 5;
  unsigned long now = millis();
  bool dropped = false;
  portENTER_CRITICAL(&motorMux);
  if (obstacleMotorActive || (long)(now - obstacleMotorHoldUntil) < 0) {
    dropped = true;
  } else {
    remotePatternActive = true;
    remotePatternInGap = false;
    remotePatternOnMs = onMs;
    remotePatternOffMs = offMs;
    remotePatternRemaining = count - 1;
    remotePatternNextAt = now + onMs;
    vibrationMotorOffAt = now + onMs;
    setVibrationMotor(true);
  }
  portEXIT_CRITICAL(&motorMux);
  if (dropped) {
    Serial0.println("Motor: dropped remote pattern during local obstacle priority (R-15)");
  }
}

void updateVibrationMotor() {
  unsigned long now = millis();
  portENTER_CRITICAL(&motorMux);
  if (obstacleMotorActive) {
    if ((long)(now - vibrationMotorOffAt) >= 0) {
      setVibrationMotor(false);
      obstacleMotorActive = false;
    }
  } else if (remotePatternActive) {
    if ((long)(now - remotePatternNextAt) >= 0) {
      if (!remotePatternInGap) {
        setVibrationMotor(false);
        if (remotePatternRemaining > 0) {
          remotePatternInGap = true;
          remotePatternNextAt = now + remotePatternOffMs;
        } else {
          remotePatternActive = false;
        }
      } else {
        remotePatternInGap = false;
        remotePatternRemaining--;
        remotePatternNextAt = now + remotePatternOnMs;
        vibrationMotorOffAt = now + remotePatternOnMs;
        setVibrationMotor(true);
      }
    }
  } else if (vibrationMotorOn && (long)(now - vibrationMotorOffAt) >= 0) {
    setVibrationMotor(false);
  }
  portEXIT_CRITICAL(&motorMux);
}

void handleTelemetryCommands(WiFiClient& client) {
  while (client.available()) {
    char value = (char)client.read();
    if (value == '\n') {
      telemetryCommand.trim();
      if (telemetryCommand == "FLASH,1") setFlashlight(true);
      else if (telemetryCommand == "FLASH,0") setFlashlight(false);
      else if (telemetryCommand == "AUDIO,STOP") requestAudioInterrupt();
      else if (telemetryCommand.startsWith("MOTOR,")) {
        String args = telemetryCommand.substring(6);
        int c1 = args.indexOf(',');
        if (c1 < 0) {
          pulseVibrationMotor((unsigned long)args.toInt());
        } else {
          int c2 = args.indexOf(',', c1 + 1);
          if (c2 > c1) {
            unsigned long onMs = (unsigned long)args.substring(0, c1).toInt();
            unsigned long offMs = (unsigned long)args.substring(c1 + 1, c2).toInt();
            long count = args.substring(c2 + 1).toInt();
            if (count < 1) count = 1;
            if (count > 5) count = 5;
            startRemoteVibrationPattern(onMs, offMs, (uint8_t)count);
          } else {
            pulseVibrationMotor((unsigned long)args.substring(0, c1).toInt());
          }
        }
      }
      else if (telemetryCommand.startsWith("CFG,OBSTACLE_CM,")) {
        long cm = telemetryCommand.substring(16).toInt();
        if (cm < OBSTACLE_MIN_CM) cm = OBSTACLE_MIN_CM;
        if (cm > OBSTACLE_MAX_CM) cm = OBSTACLE_MAX_CM;
        obstacleThresholdCm = (uint16_t)cm;
        Serial0.printf("Config: obstacle threshold set to %ld cm\n", cm);
      }
      telemetryCommand = "";
    } else if (value != '\r') {
      if (telemetryCommand.length() < 32) telemetryCommand += value;
      else telemetryCommand = "";
    }
  }
}
