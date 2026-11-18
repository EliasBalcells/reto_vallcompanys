#include "watch_app.h"

void startWiFiBackground() {
  if (configuredWifiSsid.length() == 0) {
    return;
  }
  if (WiFi.status() == WL_CONNECTED) {
    wifiBackgroundStarted = true;
    configureSpainTime();
    return;
  }

  WiFi.persistent(false);
  WiFi.mode(WIFI_STA);
  WiFi.setSleep(true);
  WiFi.begin(configuredWifiSsid.c_str(), configuredWifiPass.c_str());
  if (!wifiBackgroundStarted) {
    USBSerial.println("WiFi iniciado en background");
  }
  wifiBackgroundStarted = true;
}

void serviceBackgroundWiFi() {
  if (WiFi.status() == WL_CONNECTED) {
    configureSpainTime();
  }
}

void disableWiFiForIdle() {
  WiFi.setSleep(true);
  if (WiFi.status() == WL_CONNECTED) {
    USBSerial.println("WiFi en modem-sleep, conexion mantenida");
  }
}


bool connectWiFi(bool fullScreen) {
  if (WiFi.status() == WL_CONNECTED) {
    configureSpainTime();
    return true;
  }

  if (configuredWifiSsid.length() == 0) {
    wifiStatusMessage = "Configura una WiFi";
    startWiFiSelection();
    return false;
  }

  startWiFiBackground();

  if (fullScreen) {
    showMessage("Conectando WiFi", RGB565_WHITE, 3);
  }
  USBSerial.println("Conectando WiFi...");

  int tries = 0;
  while (WiFi.status() != WL_CONNECTED && tries < 40) {
    delay(500);
    USBSerial.print(".");
    tries++;
  }

  if (WiFi.status() == WL_CONNECTED) {
    USBSerial.println();
    USBSerial.println("WiFi conectada");
    USBSerial.print("IP reloj: ");
    USBSerial.println(WiFi.localIP());
    configureSpainTime();
    wifiBackgroundStarted = true;

    if (fullScreen) {
      showMessage("WiFi OK", RGB565_GREEN, 4);
      delay(1200);
    }
    return true;
  } else {
    USBSerial.println();
    USBSerial.println("No se pudo conectar al WiFi");
    disableWiFiForIdle();
    wifiBackgroundStarted = false;
    if (uiMode == UI_MODE_CHAT) {
      startWiFiSelection();
    } else {
      wifiStatusMessage = "No conecta. Revisa clave";
      renderCurrentUi();
    }
    if (fullScreen) {
      showMessage("Error WiFi", RGB565_RED, 4);
      delay(1200);
    }
    return false;
  }
}

bool ensureWiFiConnected() {
  return connectWiFi(false);
}

String serverBaseUrl() {
  String value = String(SERVER_URL);
  const int lastSlash = value.lastIndexOf('/');
  if (lastSlash > 8) {
    value = value.substring(0, lastSlash);
  }
  return value;
}

String buildServerUrl(const char *path) {
  String url = serverBaseUrl();
  if (path == nullptr || path[0] == '\0') {
    return url;
  }
  if (path[0] != '/') {
    url += '/';
  }
  url += path;
  return url;
}

bool postReminderAction(const char *path, const String& reminderId) {
  if (reminderId.length() == 0 || WiFi.status() != WL_CONNECTED) {
    return false;
  }

  HTTPClient http;
  WiFiClientSecure secureClient;
  secureClient.setInsecure();

  const String url = buildServerUrl(path);
  if (!http.begin(secureClient, url)) {
    return false;
  }

  http.setTimeout(10000);
  http.setFollowRedirects(HTTPC_STRICT_FOLLOW_REDIRECTS);
  http.addHeader("Content-Type", "application/json");
  http.addHeader("Accept", "application/json");
  http.addHeader("X-Device-Id", DEVICE_ID);

  DynamicJsonDocument requestDoc(256);
  requestDoc["device_id"] = DEVICE_ID;
  requestDoc["reminder_id"] = reminderId;
  String requestBody;
  serializeJson(requestDoc, requestBody);

  const int httpCode = http.POST((uint8_t *)requestBody.c_str(), requestBody.length());
  const bool ok = (httpCode >= 200 && httpCode < 300);
  USBSerial.print("Reminder POST ");
  USBSerial.print(url);
  USBSerial.print(" -> ");
  USBSerial.println(httpCode);
  http.end();
  return ok;
}

ReminderFetchResult fetchPendingReminder() {
  ReminderFetchResult result = {false, false, "", "", "", ""};
  if (WiFi.status() != WL_CONNECTED) {
    return result;
  }

  HTTPClient http;
  WiFiClientSecure secureClient;
  secureClient.setInsecure();

  String url = buildServerUrl(REMINDER_PENDING_PATH);
  url += "?device_id=";
  url += DEVICE_ID;

  if (!http.begin(secureClient, url)) {
    return result;
  }

  http.setTimeout(12000);
  http.setFollowRedirects(HTTPC_STRICT_FOLLOW_REDIRECTS);
  http.addHeader("Accept", "application/json");
  http.addHeader("X-Device-Id", DEVICE_ID);

  const int httpCode = http.GET();
  if (httpCode < 200 || httpCode >= 300) {
    USBSerial.print("Reminder GET failed: ");
    USBSerial.println(httpCode);
    http.end();
    return result;
  }

  const String response = http.getString();
  http.end();

  DynamicJsonDocument doc(3072);
  if (deserializeJson(doc, response)) {
    USBSerial.println("Reminder JSON invalido");
    return result;
  }

  result.ok = true;
  result.hasReminder =
    (doc["has_reminder"] | false) ||
    !doc["reminder"].isNull() ||
    !doc["reminder_id"].isNull() ||
    !doc["id"].isNull();
  if (!result.hasReminder) {
    return result;
  }

  JsonVariant reminder = doc["reminder"];
  if (reminder.is<JsonObject>()) {
    result.reminderId = String((const char *)(reminder["reminder_id"] | reminder["id"] | ""));
    result.text = String((const char *)(reminder["text"] | reminder["message"] | ""));
    result.scheduledAt = String((const char *)(reminder["scheduled_at"] | reminder["datetime"] | ""));
    result.tone = String((const char *)(reminder["tone"] | ""));
  } else {
    result.reminderId = String((const char *)(doc["reminder_id"] | doc["id"] | ""));
    result.text = String((const char *)(doc["text"] | doc["message"] | ""));
    result.scheduledAt = String((const char *)(doc["scheduled_at"] | doc["datetime"] | ""));
    result.tone = String((const char *)(doc["tone"] | ""));
  }

  result.reminderId.trim();
  result.text.trim();
  result.scheduledAt.trim();
  result.tone.trim();
  result.hasReminder = result.reminderId.length() > 0 &&
    (result.text.length() > 0 || result.scheduledAt.length() > 0);
  return result;
}

String normalizedReminderToneName(const String& tone) {
  String value = tone;
  value.trim();
  value.toLowerCase();

  if (value.length() == 0) {
    return String(DEFAULT_REMINDER_TONE_NAME);
  }

  value.replace(".wav", "");
  value.replace("/", "");
  value.replace("\\", "");
  value.replace("..", "");

  String sanitized = "";
  for (size_t i = 0; i < value.length(); ++i) {
    const char ch = value.charAt(i);
    if (isalnum((unsigned char)ch) || ch == '_' || ch == '-') {
      sanitized += ch;
    }
  }

  sanitized.trim();
  if (sanitized.length() == 0) {
    return String(DEFAULT_REMINDER_TONE_NAME);
  }

  return sanitized;
}

String reminderTonePathForName(const String& toneName) {
  return String(REMINDER_TONE_DIR) + normalizedReminderToneName(toneName) + ".wav";
}

void showReminderOverlay(const String& reminderId, const String& text, const String& scheduledAt, const String& tone) {
  reminderOverlay.visible = true;
  reminderOverlay.reminderId = reminderId;
  reminderOverlay.text = sanitizeDisplayText(text, true);
  reminderOverlay.scheduledAt = formatReminderScheduleText(scheduledAt);
  reminderOverlay.tone = normalizedReminderToneName(tone);

  if (screenLocked) {
    screenLocked = false;
    setDisplayPowerState(true);
  }

  markUserInteraction();
  renderChatScreen();
  playReminderToneFromSd();
  lastReminderTonePlayedMs = millis();
  postReminderAction(REMINDER_SHOWN_PATH, reminderOverlay.reminderId);
}

void dismissReminderOverlay(bool notifyServer) {
  if (!reminderOverlay.visible) {
    return;
  }

  const String reminderId = reminderOverlay.reminderId;
  reminderOverlay.visible = false;
  reminderOverlay.reminderId = "";
  reminderOverlay.text = "";
  reminderOverlay.scheduledAt = "";
  reminderOverlay.tone = "";
  lastReminderTonePlayedMs = 0;

  if (notifyServer) {
    postReminderAction(REMINDER_DISMISS_PATH, reminderId);
  }

  setStatusMessage("Recordatorio cerrado", RGB565_CYAN);
}

void pollReminderIfNeeded() {
  if (uiMode != UI_MODE_CHAT || configuredWifiSsid.length() == 0) {
    return;
  }
  if (appState != STATE_IDLE || uploadTaskRunning) {
    return;
  }

  const uint32_t now = millis();
  if ((now - lastReminderPollMs) < REMINDER_POLL_INTERVAL_MS) {
    return;
  }
  lastReminderPollMs = now;

  if (WiFi.status() != WL_CONNECTED) {
    return;
  }

  ReminderFetchResult result = fetchPendingReminder();
  if (!result.ok || !result.hasReminder) {
    return;
  }

  if (reminderOverlay.visible && reminderOverlay.reminderId == result.reminderId) {
    return;
  }

  USBSerial.print("Reminder recibido: ");
  USBSerial.println(result.reminderId);
  showReminderOverlay(result.reminderId, result.text, result.scheduledAt, result.tone);
}


