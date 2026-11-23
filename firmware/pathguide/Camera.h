
#pragma once

#include <esp_camera.h>
#include <esp_arduino_version.h>
#include <esp_log.h>
#include <Wire.h>

#define BOARD_AI_THINKER_S3
// #define BOARD_XIAO_ESP32S3_SENSE

#ifdef BOARD_AI_THINKER_S3
#define PWDN_GPIO_NUM  -1
#define RESET_GPIO_NUM -1
#define XCLK_GPIO_NUM  15
#define SIOD_GPIO_NUM  4
#define SIOC_GPIO_NUM  5
#define Y9_GPIO_NUM    16
#define Y8_GPIO_NUM    17
#define Y7_GPIO_NUM    18
#define Y6_GPIO_NUM    12
#define Y5_GPIO_NUM    10
#define Y4_GPIO_NUM    8
#define Y3_GPIO_NUM    9
#define Y2_GPIO_NUM    11
#define VSYNC_GPIO_NUM 6
#define HREF_GPIO_NUM  7
#define PCLK_GPIO_NUM  13
#else

#define PWDN_GPIO_NUM  -1
#define RESET_GPIO_NUM -1
#define XCLK_GPIO_NUM  10
#define SIOD_GPIO_NUM  40
#define SIOC_GPIO_NUM  39
#define Y9_GPIO_NUM    48
#define Y8_GPIO_NUM    11
#define Y7_GPIO_NUM    12
#define Y6_GPIO_NUM    14
#define Y5_GPIO_NUM    16
#define Y4_GPIO_NUM    18
#define Y3_GPIO_NUM    17
#define Y2_GPIO_NUM    15
#define VSYNC_GPIO_NUM 38
#define HREF_GPIO_NUM  47
#define PCLK_GPIO_NUM  13
#endif


#define STREAM_JPEG_QUALITY 12
// Frame size sent to the server. 640x480 (VGA) is plenty for SmolVLM, which downsizes
// images to a few hundred pixels anyway, and it cuts Wi-Fi transfer time and inference
// time compared with 1280x720. Try FRAMESIZE_QVGA (320x240) after benchmarking
// (docs/TESTING.md). Larger sizes (SVGA, HD) only slow the response down.
#define MAX_FRAME_SIZE FRAMESIZE_VGA

// Fallback order if the sensor rejects MAX_FRAME_SIZE: never larger than the previous entry.
static const framesize_t FRAME_SIZE_LADDER[] = {
    MAX_FRAME_SIZE,
    FRAMESIZE_VGA,
    FRAMESIZE_QVGA,
};

static framesize_t activeFrameSize = FRAMESIZE_VGA;
static void diagnosticProbe();

static void printFramesize(framesize_t f) {
  static const struct { framesize_t size; int w; int h; } dims[] = {
    { FRAMESIZE_QXGA, 2048, 1536 },
    { FRAMESIZE_UXGA, 1600, 1200 },
    { FRAMESIZE_HD,   1280, 720  },
    { FRAMESIZE_XGA,  1024, 768  },
    { FRAMESIZE_SVGA, 800,  600  },
    { FRAMESIZE_VGA,  640,  480  },
  };
  int count = sizeof(dims) / sizeof(dims[0]);
  for (int i = 0; i < count; i++) {
    if (dims[i].size == f) {
      Serial.printf("%dx%d", dims[i].w, dims[i].h);
      return;
    }
  }
  Serial.print(f);
}

static bool initCamera() {
  camera_config_t config{};
  config.ledc_channel = LEDC_CHANNEL_0;
  config.ledc_timer   = LEDC_TIMER_0;
  config.pin_d0       = Y2_GPIO_NUM;
  config.pin_d1       = Y3_GPIO_NUM;
  config.pin_d2       = Y4_GPIO_NUM;
  config.pin_d3       = Y5_GPIO_NUM;
  config.pin_d4       = Y6_GPIO_NUM;
  config.pin_d5       = Y7_GPIO_NUM;
  config.pin_d6       = Y8_GPIO_NUM;
  config.pin_d7       = Y9_GPIO_NUM;
  config.pin_xclk     = XCLK_GPIO_NUM;
  config.pin_pclk     = PCLK_GPIO_NUM;
  config.pin_vsync    = VSYNC_GPIO_NUM;
  config.pin_href     = HREF_GPIO_NUM;
  config.pin_sccb_sda = SIOD_GPIO_NUM;
  config.pin_sccb_scl = SIOC_GPIO_NUM;
  config.pin_pwdn     = PWDN_GPIO_NUM;
  config.pin_reset    = RESET_GPIO_NUM;
  config.xclk_freq_hz = 20000000;
  config.pixel_format = PIXFORMAT_JPEG;
  config.jpeg_quality = STREAM_JPEG_QUALITY;

  if (psramFound()) {
    config.fb_location = CAMERA_FB_IN_PSRAM;
    config.fb_count    = 2;
    config.grab_mode   = CAMERA_GRAB_LATEST;
    config.frame_size  = MAX_FRAME_SIZE;
  } else {
    config.fb_location = CAMERA_FB_IN_DRAM;
    config.fb_count    = 1;
    config.frame_size  = FRAMESIZE_VGA;
    Serial.println("WARNING: no PSRAM found, locked to 640x480");
  }

  esp_err_t cameraError = esp_camera_init(&config);
  if (cameraError != ESP_OK) {
    Serial.printf("ERROR: esp_camera_init failed: 0x%X\n", cameraError);
    ESP_LOGE("BADGEbeta", "camera init failed; running one SCCB scan now");
    diagnosticProbe();
    return false;
  }

  sensor_t* sensor = esp_camera_sensor_get();
  if (sensor == NULL) {
    Serial.println("ERROR: esp_camera_sensor_get failed");
    return false;
  }

  if (sensor->set_framesize(sensor, config.frame_size) != 0) {
    int ladderCount = sizeof(FRAME_SIZE_LADDER) / sizeof(FRAME_SIZE_LADDER[0]);
    for (int i = 0; i < ladderCount; i++) {
      if (sensor->set_framesize(sensor, FRAME_SIZE_LADDER[i]) == 0) {
        Serial.printf("Camera: %d rejected, stepped down\n", config.frame_size);
        break;
      }
    }
  }

  sensor->set_quality(sensor, STREAM_JPEG_QUALITY);
  Serial.print("Camera ready: ");
  printFramesize(sensor->status.framesize);
  Serial.println(" (max supported)");
  return true;
}

static camera_fb_t* cameraCaptureFrame() {
  return esp_camera_fb_get();
}

static void cameraReturnFrame(camera_fb_t* fb) {
  if (fb) esp_camera_fb_return(fb);
}

static void diagnosticProbe() {

#if ESP_ARDUINO_VERSION >= ESP_ARDUINO_VERSION_VAL(3, 0, 0)
  bool xclkStarted = ledcAttach(XCLK_GPIO_NUM, 20000000, 1);
  if (xclkStarted) ledcWrite(XCLK_GPIO_NUM, 1);
#else
  bool xclkStarted = ledcSetup(LEDC_CHANNEL_0, 20000000, 1) > 0;
  if (xclkStarted) {
    ledcAttachPin(XCLK_GPIO_NUM, LEDC_CHANNEL_0);
    ledcWrite(LEDC_CHANNEL_0, 1);
  }
#endif
  Serial.printf("Diagnostic XCLK: %s\n", xclkStarted ? "20 MHz" : "FAILED");
  ESP_LOGE("BADGEbeta", "diagnostic XCLK on GPIO %d: %s",
           XCLK_GPIO_NUM, xclkStarted ? "20 MHz" : "FAILED");
  delay(20);

  Wire.begin(SIOD_GPIO_NUM, SIOC_GPIO_NUM);
  delay(200);
  Serial.println("I2C scan:");
  ESP_LOGE("BADGEbeta", "I2C scan starting on SIOD=%d/SIOC=%d", SIOD_GPIO_NUM, SIOC_GPIO_NUM);

  bool foundAny = false;
  for (uint8_t addr = 0x08; addr < 0x78; addr++) {
    Wire.beginTransmission(addr);
    if (Wire.endTransmission() != 0) continue;
    foundAny = true;

    Serial.printf("  device at 0x%02X\n", addr);
    ESP_LOGE("BADGEbeta", "I2C device at 0x%02X", addr);

    uint16_t legacy = 0;
    Wire.beginTransmission(addr);
    Wire.write(0x0A);
    if (Wire.endTransmission(false) == 0 && Wire.requestFrom(addr, 2) == 2) {
      legacy = (Wire.read() << 8) | Wire.read();
    }

    uint16_t ext = 0;
    Wire.beginTransmission(addr);
    Wire.write(0x30);
    Wire.write(0x0A);
    if (Wire.endTransmission(false) == 0 && Wire.requestFrom(addr, 2) == 2) {
      ext = (Wire.read() << 8) | Wire.read();
    }

    Serial.printf("    legacy ID 0x%04X, ext ID 0x%04X\n", legacy, ext);
    ESP_LOGE("BADGEbeta", "address 0x%02X: legacy ID 0x%04X, ext ID 0x%04X",
             addr, legacy, ext);
  }

  if (!foundAny) {
    Serial.println("  NO DEVICES FOUND on SIOD=40/SIOC=39");
    Serial.println("  -> flex cable not seated, or wrong pins for this board");
    ESP_LOGE("BADGEbeta", "NO I2C DEVICES FOUND on SIOD=%d/SIOC=%d",
             SIOD_GPIO_NUM, SIOC_GPIO_NUM);
  }
  Serial.println("I2C scan done");
  ESP_LOGE("BADGEbeta", "I2C scan done");
}
