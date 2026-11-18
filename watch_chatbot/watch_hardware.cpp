#include "watch_app.h"

void markUserInteraction() {
  lastInteractionMs = millis();

  if (screenLocked || displayDimmed) {
    displayDimmed = false;
    if (!screenLocked) {
      applyDisplayBrightness();
    }
  }
}

void applyDisplayBrightness() {
  if (amoled == nullptr || screenLocked) {
    return;
  }

  uint8_t target = displayBrightnessLevel;
  if (displayDimmed) {
    uint8_t dimTarget = displayBrightnessLevel / 3;
    if (dimTarget < DISPLAY_BRIGHTNESS_MIN) {
      dimTarget = DISPLAY_BRIGHTNESS_MIN;
    }
    target = dimTarget;
  }
  amoled->setBrightness(target);
}

void setDisplayDimmed(bool dimmed) {
  if (displayDimmed == dimmed) {
    return;
  }

  displayDimmed = dimmed;
  if (!screenLocked) {
    applyDisplayBrightness();
  }
}

void updateIdleDisplayPower() {
  if (appState != STATE_IDLE || screenLocked || recordButton.isPressed() || powerButton.isPressed()) {
    return;
  }

  const uint32_t inactiveMs = millis() - lastInteractionMs;
  if (!displayDimmed && inactiveMs >= SCREEN_DIM_TIMEOUT_MS) {
    USBSerial.println("Auto dim");
    setDisplayDimmed(true);
  }
}

bool shouldAvoidSleepForUsb() {
  return USBSerial.isPlugged() || USBSerial.isConnected();
}

void setDisplayPowerState(bool awake) {
  if (amoled == nullptr) {
    return;
  }

  if (awake) {
    amoled->displayOn();
    applyDisplayBrightness();
  } else {
    amoled->setBrightness(DISPLAY_SLEEP_BRIGHTNESS);
    delay(10);
    amoled->displayOff();
  }
}


void shutdownAudioForIdle() {
  resetAudioHardware(false);
}

void prepareIdlePeripherals() {
  shutdownAudioForIdle();
  disableWiFiForIdle();
}

void rearmButtonsAfterWake() {
  recordButton.begin();
  pinMode(POWER_BUTTON_PIN, INPUT_PULLDOWN);
  powerButton.begin(digitalRead(POWER_BUTTON_PIN));
  buttonPressStartedMs = millis();
  powerButtonPressStartedMs = millis();
  bootVolumeAdjustActive = false;
  powerVolumeAdjustActive = false;
  lastBootVolumeStepMs = 0;
  lastPowerVolumeStepMs = 0;
  buttonsBlockedAfterWake = true;
}

void enterIdleDeepSleep() {
  if (appState != STATE_IDLE) {
    return;
  }

  USBSerial.println("Entrando en sleep de pantalla");

  saveChatHistory();
  closeRecordingFile();
  shutdownAudioForIdle();
  disableWiFiForIdle();
  screenLocked = true;
  touchDown = false;
  setDisplayDimmed(false);
  setDisplayPowerState(false);
}

void lockScreen() {
  enterIdleDeepSleep();
}

void unlockScreen() {
  if (!screenLocked) {
    return;
  }

  screenLocked = false;
  displayDimmed = false;
  setDisplayPowerState(true);
  markUserInteraction();
  renderChatScreen();
}

bool ensureMainI2CBus() {
  if (wireStarted) {
    return true;
  }

  wireStarted = Wire.begin(IIC_SDA, IIC_SCL);
  if (!wireStarted) {
    USBSerial.println("No se pudo iniciar el bus I2C principal");
    return false;
  }

  Wire.setClock(100000);
  Wire.setTimeOut(50);
  return true;
}

bool i2cReadRegister(uint8_t address, uint8_t reg, uint8_t &value) {
  if (!ensureMainI2CBus()) {
    return false;
  }

  Wire.beginTransmission(address);
  Wire.write(reg);
  if (Wire.endTransmission(false) != 0) {
    return false;
  }

  if (Wire.requestFrom((int)address, 1) != 1) {
    return false;
  }

  value = Wire.read();
  return true;
}

bool i2cReadRegisters(uint8_t address, uint8_t reg, uint8_t *buffer, size_t len) {
  if (!ensureMainI2CBus()) {
    return false;
  }

  Wire.beginTransmission(address);
  Wire.write(reg);
  if (Wire.endTransmission(false) != 0) {
    return false;
  }

  if (Wire.requestFrom((int)address, (int)len) != (int)len) {
    return false;
  }

  for (size_t i = 0; i < len; i++) {
    buffer[i] = Wire.read();
  }
  return true;
}

bool i2cWriteRegister(uint8_t address, uint8_t reg, uint8_t value) {
  if (!ensureMainI2CBus()) {
    return false;
  }

  Wire.beginTransmission(address);
  Wire.write(reg);
  Wire.write(value);
  return Wire.endTransmission() == 0;
}

bool i2cSetRegisterBit(uint8_t address, uint8_t reg, uint8_t bitIndex) {
  uint8_t value = 0;
  if (!i2cReadRegister(address, reg, value)) {
    return false;
  }
  value |= (1 << bitIndex);
  return i2cWriteRegister(address, reg, value);
}

uint16_t readBatteryVoltageMv() {
  uint8_t raw[2] = {0, 0};
  if (!i2cReadRegisters(PMU_I2C_ADDRESS, PMU_REG_ADC_DATA0, raw, 2)) {
    return 0;
  }
  return (uint16_t)(((raw[0] & 0x1F) << 8) | raw[1]);
}

int estimateBatteryPercentFromVoltage(uint16_t millivolts) {
  if (millivolts <= 3300) {
    return 0;
  }
  if (millivolts >= 4200) {
    return 100;
  }
  return (int)(((millivolts - 3300UL) * 100UL) / 900UL);
}

bool initBatteryMonitor() {
  if (batteryMonitorReady) {
    return true;
  }

  uint8_t chipId = 0;
  if (!i2cReadRegister(PMU_I2C_ADDRESS, PMU_REG_CHIP_ID, chipId)) {
    USBSerial.println("AXP2101 no responde por I2C");
    batteryMonitorReady = false;
    return false;
  }

  if (chipId != PMU_CHIP_ID_AXP2101) {
    USBSerial.print("Chip PMU inesperado: 0x");
    USBSerial.println(chipId, HEX);
    batteryMonitorReady = false;
    return false;
  }

  batteryMonitorReady = true;
  i2cSetRegisterBit(PMU_I2C_ADDRESS, PMU_REG_ADC_CHANNEL_CTRL, 0);
  i2cSetRegisterBit(PMU_I2C_ADDRESS, PMU_REG_BAT_DET_CTRL, 0);
  USBSerial.println("AXP2101 listo");
  return true;
}

void updateBatteryStatus(bool force) {
  if (!force && (millis() - lastBatteryUpdateMs) < BATTERY_REFRESH_MS) {
    return;
  }

  lastBatteryUpdateMs = millis();

  if (!initBatteryMonitor()) {
    batteryPercent = -1;
    batteryCharging = false;
    batteryUsbPresent = false;
    batteryVoltageMv = 0;
    if (!screenLocked) {
      drawBatteryIndicator();
    }
    return;
  }

  uint8_t status1 = 0;
  uint8_t status2 = 0;
  uint8_t percentRaw = 0;

  if (!i2cReadRegister(PMU_I2C_ADDRESS, PMU_REG_STATUS1, status1) ||
      !i2cReadRegister(PMU_I2C_ADDRESS, PMU_REG_STATUS2, status2)) {
    USBSerial.println("No se pudo leer estado de bateria");
    batteryPercent = -1;
    batteryCharging = false;
    batteryUsbPresent = false;
    batteryVoltageMv = 0;
    if (!screenLocked) {
      drawBatteryIndicator();
    }
    return;
  }

  const bool batteryConnected = (status1 & (1 << 3)) != 0;
  batteryCharging = ((status2 >> 5) == 0x01);
  batteryUsbPresent = ((status1 & (1 << 5)) != 0) && ((status2 & (1 << 3)) == 0);

  if (!batteryConnected) {
    batteryPercent = -1;
    batteryVoltageMv = 0;
    if (!screenLocked) {
      drawBatteryIndicator();
    }
    return;
  }

  if (i2cReadRegister(PMU_I2C_ADDRESS, PMU_REG_BATTERY_PERCENT, percentRaw) && percentRaw <= 100) {
    batteryPercent = percentRaw;
  } else {
    batteryPercent = -1;
  }

  batteryVoltageMv = readBatteryVoltageMv();
  if (batteryPercent < 0 && batteryVoltageMv > 0) {
    batteryPercent = estimateBatteryPercentFromVoltage(batteryVoltageMv);
  }

  USBSerial.print("Bateria: ");
  if (batteryPercent >= 0) {
    USBSerial.print(batteryPercent);
    USBSerial.print("%");
  } else {
    USBSerial.print("--%");
  }
  USBSerial.print(" | charging=");
  USBSerial.print(batteryCharging ? "1" : "0");
  USBSerial.print(" | usb=");
  USBSerial.print(batteryUsbPresent ? "1" : "0");
  USBSerial.print(" | mv=");
  USBSerial.println(batteryVoltageMv);

  if (!screenLocked) {
    drawBatteryIndicator();
  }
}

String hexAddressString(uint8_t address) {
  String result = "0x";
  if (address < 0x10) {
    result += "0";
  }
  result += String(address, HEX);
  result.toUpperCase();
  return result;
}

bool probeI2CDevice(uint8_t address) {
  if (!ensureMainI2CBus()) {
    return false;
  }
  Wire.beginTransmission(address);
  return Wire.endTransmission() == 0;
}

int findFirstI2CDevice(const uint8_t *addresses, size_t addressCount) {
  for (size_t i = 0; i < addressCount; i++) {
    if (probeI2CDevice(addresses[i])) {
      return addresses[i];
    }
  }
  return -1;
}

bool initTouchController() {
  if (touchReady) {
    return true;
  }

  if (touchInitAttempted) {
    return false;
  }

  touchInitAttempted = true;

  if (!ensureMainI2CBus()) {
    return false;
  }

  pinMode(TP_RESET, OUTPUT);
  digitalWrite(TP_RESET, LOW);
  delay(8);
  digitalWrite(TP_RESET, HIGH);
  delay(80);
  pinMode(TP_INT, INPUT_PULLUP);

  const uint8_t touchCandidates[] = {TOUCH_I2C_ADDRESS_PRIMARY, TOUCH_I2C_ADDRESS_SECONDARY};
  const int detectedTouch = findFirstI2CDevice(touchCandidates, sizeof(touchCandidates) / sizeof(touchCandidates[0]));
  if (detectedTouch < 0) {
    USBSerial.println("FT3168 no detectado");
    return false;
  }

  touchAddress = (uint8_t)detectedTouch;
  touchReady = true;
  USBSerial.print("Touch FT3168 en ");
  USBSerial.println(hexAddressString(touchAddress));
  return true;
}

bool readTouchPoint(TouchPoint &point) {
  point.touched = false;
  point.x = 0;
  point.y = 0;

  if (!initTouchController()) {
    return false;
  }

  uint8_t touchCount = 0;
  if (!i2cReadRegister(touchAddress, TOUCH_REG_TOUCH_COUNT, touchCount)) {
    return false;
  }

  touchCount &= TOUCH_TOUCH_COUNT_MASK;
  if (touchCount == 0) {
    return true;
  }

  uint8_t coords[4] = {0, 0, 0, 0};
  if (!i2cReadRegisters(touchAddress, TOUCH_REG_P1_XH, coords, sizeof(coords))) {
    return false;
  }

  point.touched = true;
  point.x = (uint16_t)(((coords[0] & TOUCH_COORD_HIGH_MASK) << 8) | coords[1]);
  point.y = (uint16_t)(((coords[2] & TOUCH_COORD_HIGH_MASK) << 8) | coords[3]);
  return true;
}

bool readPowerButtonLevel(int &level) {
  level = digitalRead(POWER_BUTTON_PIN);
  return true;
}

void updatePowerButton() {
  int level = LOW;
  if (!readPowerButtonLevel(level)) {
    return;
  }

  if (!powerButtonDetected && level == HIGH) {
    powerButtonDetected = true;
    USBSerial.println("PWR detectado en GPIO10 (HIGH al pulsar)");
  }

  powerButton.update(level);
}

void handleTouchScroll() {
  const uint32_t now = millis();
  if ((now - lastTouchPollMs) < TOUCH_POLL_MS) {
    return;
  }
  lastTouchPollMs = now;

  TouchPoint touchPoint;
  if (!readTouchPoint(touchPoint)) {
    return;
  }

  if (!touchPoint.touched) {
    touchDown = false;
    touchPressStartedMs = 0;
    return;
  }

  if (screenLocked) {
    USBSerial.println("Touch unlock");
    unlockScreen();
    return;
  }

  if (reminderOverlay.visible) {
    markUserInteraction();
    touchDown = false;
    return;
  }

  markUserInteraction();

  if (appState == STATE_RECORDING) {
    touchDown = false;
    return;
  }

  if (!touchDown) {
    touchDown = true;
    lastTouchX = touchPoint.x;
    lastTouchY = touchPoint.y;
    touchPressStartX = touchPoint.x;
    touchPressStartY = touchPoint.y;
    touchPressStartedMs = now;
    return;
  }

  const int holdDx = (int)touchPoint.x - (int)touchPressStartX;
  const int holdDy = (int)touchPoint.y - (int)touchPressStartY;
  (void)holdDx;
  (void)holdDy;

  if (appState != STATE_IDLE) {
    return;
  }

  const int dx = (int)touchPoint.x - (int)lastTouchX;
  const int dy = (int)touchPoint.y - (int)lastTouchY;
  if (abs(dy) < TOUCH_SWIPE_THRESHOLD_PX || abs(dy) < abs(dx)) {
    return;
  }

  if ((now - lastTouchSwipeMs) < TOUCH_SWIPE_COOLDOWN_MS) {
    return;
  }

  if (dy > 0) {
    scrollChatBy(CHAT_SCROLL_STEP_PX);
  } else {
    scrollChatBy(-CHAT_SCROLL_STEP_PX);
  }

  lastTouchSwipeMs = now;
  touchDown = false;
}


