#include "watch_app.h"

namespace {
constexpr uint8_t irqEnable = 0x41, irqStatus = 0x49;
constexpr uint8_t pressEdge = 0x02, releaseEdge = 0x01;
constexpr uint8_t edges = pressEdge | releaseEdge;
constexpr uint32_t pollMs = 15, retryMs = 1000;
bool irqReady = false, axpHeld = false;
uint32_t lastPoll = 0;

bool enableKeyEdges() {
  uint8_t mask;
  return i2cReadRegister(PMU_I2C_ADDRESS, irqEnable, mask) &&
         i2cWriteRegister(PMU_I2C_ADDRESS, irqEnable, mask | edges) &&
         i2cWriteRegister(PMU_I2C_ADDRESS, irqStatus, edges);
}

uint8_t pollKeyEdges(uint32_t now) {
  if (!batteryMonitorReady || now - lastPoll < (irqReady ? pollMs : retryMs)) return 0;
  lastPoll = now;
  if (!irqReady) {
    irqReady = enableKeyEdges();  // Discard stale flags on boot or reconnection.
    if (irqReady) USBSerial.println("PWR: lectura AXP2101 lista");
    return 0;
  }
  uint8_t flags;
  if (i2cReadRegister(PMU_I2C_ADDRESS, irqStatus, flags)) {
    flags &= edges;
    // Write-one-to-clear only the observed edges, never battery/charger flags.
    if (!flags || i2cWriteRegister(PMU_I2C_ADDRESS, irqStatus, flags)) return flags;
  }
  irqReady = false;
  powerButton.begin(LOW);  // Lost the source: do not synthesize a release action.
  powerVolumeAdjustActive = false;
  axpHeld = false;
  return 0;
}
}

void beginPowerButton() {
  powerButton.begin(LOW);
  axpHeld = irqReady = false;
  lastPoll = millis() - retryMs;
}

void updatePowerButton() {
  const uint32_t now = millis();
  const uint8_t flags = pollKeyEdges(now);
  const bool completed = (flags & releaseEdge) && (axpHeld || (flags & pressEdge));
  if (flags & releaseEdge) axpHeld = false;
  else if (flags & pressEdge) axpHeld = true;

  const bool wasPressed = powerButton.isPressed();
  powerButton.update(axpHeld ? HIGH : LOW);
  if (!wasPressed && completed) {
    // A whole tap can arrive between two samples during audio or a network request.
    powerButton.begin(LOW);
    powerButton.pressedEvent = powerButton.releasedEvent = true;
  }
  if (powerButton.pressedEvent) {
    powerButtonPressStartedMs = millis();
    powerVolumeAdjustActive = false;
    lastPowerVolumeStepMs = 0;
  }
}
