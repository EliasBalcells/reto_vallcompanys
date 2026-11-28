#pragma once

#include <Arduino.h>
#include <ArduinoJson.h>
#include <ESP_I2S.h>
#include <FS.h>
#include <HTTPClient.h>
#include <Preferences.h>
#include <SD_MMC.h>
#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <Wire.h>
#include <ctype.h>
#include <time.h>

#include "driver/gpio.h"
#include "driver/rtc_io.h"
#include "esp_check.h"
#include "esp_sleep.h"

#include "Arduino_GFX_Library.h"
#include "HWCDC.h"
#include "es7210.h"
#include "es8311.h"
#include "pin_config.h"

// Hardware services shared across the focused modules.
extern HWCDC USBSerial;
extern I2SClass i2s;
extern Preferences preferences;
extern Arduino_DataBus *displayBus;
extern Arduino_GFX *gfx;
extern Arduino_CO5300 *amoled;

// Connectivity and application configuration.
extern const char *const DEFAULT_WIFI_SSID;
extern const char *const DEFAULT_WIFI_PASS;
extern const char *const SERVER_URL;
extern const char *const DEVICE_ID;
extern const char *const FIRMWARE_TAG;
extern const char *const SPAIN_TZ;
extern const char *const REMINDER_PENDING_PATH;
extern const char *const REMINDER_SHOWN_PATH;
extern const char *const REMINDER_DISMISS_PATH;
extern const uint32_t REMINDER_POLL_INTERVAL_MS;

extern const int RECORD_BUTTON_PIN;
extern const uint32_t BUTTON_DEBOUNCE_MS;
extern const uint32_t BUTTON_VOLUME_HOLD_START_MS;
extern const uint32_t BUTTON_VOLUME_REPEAT_MS;

extern const uint32_t AUDIO_SAMPLE_RATE;
extern const uint8_t AUDIO_BITS_PER_SAMPLE;
extern const size_t WAV_HEADER_SIZE;
extern const size_t AUDIO_CHUNK_BYTES;
extern const size_t RECORDING_FLUSH_INTERVAL_BYTES;
extern const uint32_t AUDIO_READ_TIMEOUT_MS;
extern const uint32_t MIN_UPLOAD_AUDIO_MS;
extern const uint32_t MIN_RECORDING_STOP_MS;
extern const uint32_t RECORDING_PROGRESS_LOG_MS;
extern const bool PLAY_AUDIO_PREVIEW_BEFORE_UPLOAD;
extern const char *const RECORDING_FILE_PATH;
extern const char *const RESPONSE_AUDIO_FILE_PATH;
extern const char *const DEFAULT_REMINDER_TONE_NAME;
extern const char *const REMINDER_TONE_DIR;
extern const uint32_t REMINDER_TONE_REPEAT_DELAY_MS;

extern const uint8_t PMU_I2C_ADDRESS;
extern const uint8_t PMU_REG_STATUS1;
extern const uint8_t PMU_REG_STATUS2;
extern const uint8_t PMU_REG_CHIP_ID;
extern const uint8_t PMU_REG_ADC_CHANNEL_CTRL;
extern const uint8_t PMU_REG_ADC_DATA0;
extern const uint8_t PMU_REG_BAT_DET_CTRL;
extern const uint8_t PMU_REG_BATTERY_PERCENT;
extern const uint8_t PMU_CHIP_ID_AXP2101;
extern const uint32_t BATTERY_REFRESH_MS;
extern const int BATTERY_WIDGET_WIDTH;
extern const int BATTERY_WIDGET_HEIGHT;
extern const int BATTERY_WIDGET_MARGIN;

extern const int CHAT_HISTORY_MAX;
extern const int CHAT_TEXT_SIZE;
extern const int CHAT_LINE_HEIGHT;
extern const int CHAT_BUBBLE_MAX_CHARS;
extern const int CHAT_SPLIT_MAX_LINES;
extern const int CHAT_AREA_TOP;
extern const int CHAT_AREA_BOTTOM_MARGIN;
extern const int CHAT_SCROLL_STEP_PX;
extern const int CHAT_BUBBLE_SIDE_MARGIN;
extern const int CHAT_BUBBLE_TEXT_PADDING_X;
extern const int CHAT_BUBBLE_PADDING_Y;

extern const uint8_t TOUCH_I2C_ADDRESS_PRIMARY;
extern const uint8_t TOUCH_I2C_ADDRESS_SECONDARY;
extern const uint8_t TOUCH_REG_TOUCH_COUNT;
extern const uint8_t TOUCH_REG_P1_XH;
extern const uint8_t TOUCH_REG_P1_XL;
extern const uint8_t TOUCH_REG_P1_YH;
extern const uint8_t TOUCH_REG_P1_YL;
extern const uint8_t TOUCH_TOUCH_COUNT_MASK;
extern const uint8_t TOUCH_COORD_HIGH_MASK;
extern const uint32_t TOUCH_POLL_MS;
extern const uint32_t TOUCH_SWIPE_COOLDOWN_MS;
extern const int TOUCH_SWIPE_THRESHOLD_PX;
extern const int TOUCH_HOLD_MOVE_TOLERANCE_PX;

extern const uint32_t SCREEN_DIM_TIMEOUT_MS;
extern const uint32_t DEEP_SLEEP_TIMEOUT_MS;
extern const uint32_t WIFI_CONNECT_RETRY_MS;
extern const uint8_t DISPLAY_ACTIVE_BRIGHTNESS;
extern const uint8_t DISPLAY_BRIGHTNESS_MIN;
extern const uint8_t DISPLAY_BRIGHTNESS_MAX;
extern const uint8_t DISPLAY_BRIGHTNESS_STEP;
extern const uint8_t DISPLAY_SLEEP_BRIGHTNESS;

extern const int AUDIO_I2S_BCLK;
extern const int AUDIO_I2S_WS;
extern const int AUDIO_I2S_DOUT;
extern const int AUDIO_I2S_DIN;
extern const int AUDIO_I2S_MCLK;
extern const int AUDIO_ENABLE_PIN;
extern const unsigned int AUDIO_I2C_PORT;
extern const int AUDIO_VOLUME_DEFAULT;
extern const int AUDIO_VOLUME_MIN;
extern const int AUDIO_VOLUME_MAX;
extern const int AUDIO_VOLUME_STEP;
extern const char *const WIFI_PREF_NAMESPACE;
extern const char *const WIFI_PREF_SSID_KEY;
extern const char *const WIFI_PREF_PASS_KEY;
extern const char *const WIFI_PREF_FIRMWARE_KEY;
extern const char *const CHAT_PREF_NAMESPACE;
extern const char *const CHAT_PREF_KEY;
extern const int WIFI_SCAN_MAX_RESULTS;
extern const int WIFI_LIST_TOP;
extern const int WIFI_LIST_ROW_HEIGHT;
extern const int WIFI_ACTION_BAR_HEIGHT;
extern const int WIFI_KEYBOARD_TOP;
extern const int WIFI_KEY_HEIGHT;
extern const int WIFI_KEY_GAP;
extern const es8311_mic_gain_t AUDIO_MIC_GAIN;
extern const es7210_gain_t AUDIO_ES7210_GAIN;

enum AppState {
  STATE_IDLE,
  STATE_RECORDING,
  STATE_UPLOADING,
};

enum UiMode {
  UI_MODE_CHAT,
  UI_MODE_WIFI_LIST,
  UI_MODE_WIFI_PASSWORD,
};

enum AudioInputCodec {
  AUDIO_INPUT_CODEC_NONE,
  AUDIO_INPUT_CODEC_ES7210,
  AUDIO_INPUT_CODEC_ES8311,
};

struct AudioInitAttempt {
  AudioInputCodec codec;
  i2s_slot_mode_t slotMode;
  uint8_t channelCount;
  const char *label;
};

struct UploadResult {
  bool success;
  String message;
  String userText;
  String reply;
  String audioPath;
  bool hasAudio;
  int httpCode;
};

struct ChatMessage {
  String text;
  bool fromUser;
};

struct TouchPoint {
  bool touched;
  uint16_t x;
  uint16_t y;
};

struct ReminderOverlayState {
  bool visible;
  String reminderId;
  String text;
  String scheduledAt;
  String tone;
};

struct ReminderFetchResult {
  bool ok;
  bool hasReminder;
  String reminderId;
  String text;
  String scheduledAt;
  String tone;
};

struct DebouncedButton {
  int pin;
  int activeLevel;
  uint32_t debounceMs;
  int stableState;
  int lastReading;
  uint32_t lastChangeMs;
  bool pressedEvent;
  bool releasedEvent;

  void begin();
  void update();
  bool isPressed() const;
};

struct DebouncedLevelButton {
  int activeLevel;
  uint32_t debounceMs;
  int stableState;
  int lastReading;
  uint32_t lastChangeMs;
  bool pressedEvent;
  bool releasedEvent;

  void begin(int initialState);
  void update(int reading);
  bool isPressed() const;
};

// Mutable application state. It intentionally lives in one translation unit.
extern DebouncedButton recordButton;
extern DebouncedLevelButton powerButton;
extern AppState appState;
extern AudioInputCodec audioInputCodec;
extern es8311_handle_t es8311Codec;
extern es7210_handle_t es7210Codec;
extern bool audioReady;
extern bool sdCardReady;
extern bool wireStarted;
extern bool i2sStarted;
extern bool batteryMonitorReady;
extern bool touchReady;
extern bool touchInitAttempted;
extern i2s_slot_mode_t audioSlotMode;
extern uint8_t audioChannelCount;
extern uint8_t touchAddress;
extern uint8_t es8311CodecAddress;
extern uint8_t es7210CodecAddress;
extern String audioPathLabel;
extern String lastAudioError;
extern String audioInitStep;
extern int batteryPercent;
extern bool batteryCharging;
extern bool batteryUsbPresent;
extern uint16_t batteryVoltageMv;
extern uint32_t lastBatteryUpdateMs;
extern UiMode uiMode;
extern ChatMessage chatHistory[];
extern int chatHistoryCount;
extern int chatScrollOffset;
extern String statusText;
extern uint16_t statusColor;
extern uint32_t buttonPressStartedMs;
extern uint32_t powerButtonPressStartedMs;
extern uint32_t lastTouchPollMs;
extern uint32_t lastTouchSwipeMs;
extern uint32_t lastBootVolumeStepMs;
extern uint32_t lastPowerVolumeStepMs;
extern uint32_t touchPressStartedMs;
extern uint16_t lastTouchX;
extern uint16_t lastTouchY;
extern uint16_t touchPressStartX;
extern uint16_t touchPressStartY;
extern int speakerVolumePercent;
extern uint8_t displayBrightnessLevel;
extern bool touchDown;
extern bool bootVolumeAdjustActive;
extern bool powerVolumeAdjustActive;
extern bool displayDimmed;
extern bool screenLocked;
extern bool buttonsBlockedAfterWake;
extern bool wifiBackgroundStarted;
extern bool wifiConnectAttemptInProgress;
extern bool wifiSelectionNeedsRescan;
extern bool wifiKeyboardUppercase;
extern bool wifiKeyboardSymbols;
extern bool wifiUiTouchDown;
extern uint16_t wifiUiTouchStartX;
extern uint16_t wifiUiTouchStartY;
extern uint16_t wifiUiLastX;
extern uint16_t wifiUiLastY;
extern int wifiNetworkCount;
extern int wifiSelectedNetworkIndex;
extern uint32_t lastWifiConnectAttemptMs;
extern uint32_t lastReminderPollMs;
extern String configuredWifiSsid;
extern String configuredWifiPass;
extern String wifiPasswordInput;
extern String wifiStatusMessage;
extern String wifiNetworkSsids[];
extern int32_t wifiNetworkRssi[];
extern File recordingFile;
extern size_t recordedPcmBytes;
extern size_t pendingFileFlushBytes;
extern uint32_t recordingStartedMs;
extern uint32_t lastRecordingProgressLogMs;
extern uint32_t lastInteractionMs;
extern bool timeSyncConfigured;
extern int lastRenderedClockMinute;
extern uint8_t audioScratch[];
extern UploadResult uploadTaskResult;
extern ReminderOverlayState reminderOverlay;
extern uint32_t lastReminderTonePlayedMs;
extern TaskHandle_t uploadTaskHandle;
extern volatile bool uploadTaskRunning;
extern volatile bool uploadTaskResultReady;

// Display and UI.
uint16_t uiColorBackground();
uint16_t uiColorHeader();
uint16_t uiColorPanel();
uint16_t uiColorUserBubble();
uint16_t uiColorReplyBubble();
uint16_t uiColorBubbleShadow();
uint16_t uiColorAccentBlue();
uint16_t uiColorAccentPink();
uint16_t uiColorMutedText();
uint16_t uiColorInk();
uint16_t uiColorOnInk();
void drawChatBackdrop();
int currentSpeakerVolume();
String singleLineStatus(const String& text);
void configureSpainTime();
String currentSpainTimeText();
String sanitizeDisplayText(const String& input, bool keepLineBreaks = true);
String asciiTextForNativeFont(const String& input);
void printUiText(const String& text);
String formatReminderScheduleText(const String& rawValue);
int utf8VisibleLength(const String& value);
int utf8SafePrefixLength(const String& value, int maxChars);
void drawBatteryIndicator();
void drawCenteredLine(const String& text, int centerY, uint16_t color, int textSize);
void useDefaultTextStyle();
void useUiTextStyle(uint16_t color, int32_t bgColor = -1);
void useChatTextStyle(uint16_t color, int32_t bgColor = -1);
int splitTextIntoLines(const String& msg, String lines[], int maxLines, int maxCharsPerLine);
void showMessage(const String& msg, uint16_t color = RGB565_WHITE, int textSize = 3);
void addChatMessage(const String& text, bool fromUser);
void saveChatHistory();
void loadChatHistory();
void clearChatHistory();
void scrollChatBy(int delta);
void drawReminderOverlay();
void updateIdleClockDisplay();
void renderChatScreen();
void setStatusMessage(const String& text, uint16_t color = RGB565_WHITE);
void showIdlePrompt();
void loadWiFiCredentials();
void saveWiFiCredentials(const String& ssid, const String& password);
void scanWiFiNetworks();
void renderCurrentUi();
void startWiFiSelection();
bool connectSelectedWifi();
void maybeAutoConnectConfiguredWifi();
bool handleWifiUiTouch();

// Hardware, power, buttons and touch.
void markUserInteraction();
void applyDisplayBrightness();
void setDisplayDimmed(bool dimmed);
void updateIdleDisplayPower();
bool shouldAvoidSleepForUsb();
void setDisplayPowerState(bool awake);
void disableWiFiForIdle();
void shutdownAudioForIdle();
void prepareIdlePeripherals();
void rearmButtonsAfterWake();
void enterIdleDeepSleep();
void lockScreen();
void unlockScreen();
bool ensureMainI2CBus();
bool i2cReadRegister(uint8_t address, uint8_t reg, uint8_t& value);
bool i2cReadRegisters(uint8_t address, uint8_t reg, uint8_t* buffer, size_t len);
bool i2cWriteRegister(uint8_t address, uint8_t reg, uint8_t value);
bool i2cSetRegisterBit(uint8_t address, uint8_t reg, uint8_t bitIndex);
int findFirstI2CDevice(const uint8_t* addresses, size_t addressCount);
void updateBatteryStatus(bool force = false);
String hexAddressString(uint8_t address);
bool initTouchController();
bool readTouchPoint(TouchPoint& point);
void beginPowerButton();
void updatePowerButton();
void handleTouchScroll();

// Network and reminders.
void startWiFiBackground();
void serviceBackgroundWiFi();
bool connectWiFi(bool fullScreen);
bool ensureWiFiConnected();
String serverBaseUrl();
String buildServerUrl(const char* path);
bool postReminderAction(const char* path, const String& reminderId);
ReminderFetchResult fetchPendingReminder();
String normalizedReminderToneName(const String& tone);
String reminderTonePathForName(const String& toneName);
void showReminderOverlay(const String& reminderId, const String& text, const String& scheduledAt, const String& tone);
void dismissReminderOverlay(bool notifyServer);
void pollReminderIfNeeded();
String trimmedServerMessage(const String& value, size_t maxLen = 64);
String urlDecode(const String& value);
bool saveHttpResponseBodyToFile(HTTPClient& http, const char* path, size_t* savedBytes = nullptr);

// Audio recording, upload and playback.
void setAudioInitStep(const String& step);
String composeAudioErrorMessage();
size_t currentAudioBytesPerSecond();
size_t minimumUploadPcmBytes();
uint32_t pcmBytesToMilliseconds(size_t pcmBytes);
void closeRecordingFile();
bool initSdCard();
bool beginRecordingFile();
bool finalizeRecordingFile();
void writeWavHeader(uint8_t* buffer, size_t pcmBytes);
void resetAudioHardware(bool releaseBuffer = false);
bool initAudioHardware();
bool playWavFileFromSd(const char* filePath, bool updateUi, const String& statusMessage, bool* stoppedByUser = nullptr);
bool playReminderToneFromSd();
void serviceReminderToneLoop();
void cancelRecordingAndDiscard();
void startRecording();
void captureRecordingChunk();
void startUploadTask();
void processCompletedUpload();
void stopRecordingAndUpload();
void handleButtonRelease(uint32_t pressDurationMs);
void handleHeldVolumeButtons();

// Application lifecycle called by the Arduino entry point.
void initializeWatchApplication();
void runWatchApplicationLoop();
