#include "watch_app.h"

void setAudioInitStep(const String& step) {
  audioInitStep = step;
  USBSerial.print("Paso audio: ");
  USBSerial.println(audioInitStep);
}

String composeAudioErrorMessage() {
  if (lastAudioError.length() == 0 && audioInitStep.length() == 0) {
    return "Error audio";
  }

  if (lastAudioError.length() == 0) {
    return audioInitStep;
  }

  if (audioInitStep.length() == 0 || lastAudioError == audioInitStep) {
    return lastAudioError;
  }

  return lastAudioError + "\n" + audioInitStep;
}

size_t currentAudioBytesPerSecond() {
  return AUDIO_SAMPLE_RATE * audioChannelCount * (AUDIO_BITS_PER_SAMPLE / 8);
}

size_t minimumUploadPcmBytes() {
  return (currentAudioBytesPerSecond() * MIN_UPLOAD_AUDIO_MS) / 1000;
}

uint32_t pcmBytesToMilliseconds(size_t pcmBytes) {
  const size_t bytesPerSecond = currentAudioBytesPerSecond();
  if (bytesPerSecond == 0) {
    return 0;
  }
  return (uint32_t)((pcmBytes * 1000ULL) / bytesPerSecond);
}


String trimmedServerMessage(const String& value, size_t maxLen) {
  String text = sanitizeDisplayText(value, false);
  text.trim();
  text.replace("\r", " ");
  text.replace("\n", " ");
  if (utf8VisibleLength(text) <= (int)maxLen) {
    return text;
  }
  return text.substring(0, utf8SafePrefixLength(text, (int)maxLen));
}

int hexNibbleValue(char c) {
  if (c >= '0' && c <= '9') {
    return c - '0';
  }
  if (c >= 'a' && c <= 'f') {
    return 10 + (c - 'a');
  }
  if (c >= 'A' && c <= 'F') {
    return 10 + (c - 'A');
  }
  return -1;
}

String urlDecode(const String& value) {
  String decoded = "";
  decoded.reserve(value.length());

  for (size_t i = 0; i < value.length(); i++) {
    const char c = value[i];

    if (c == '+') {
      decoded += ' ';
      continue;
    }

    if (c == '%' && (i + 2) < value.length()) {
      const char hi = value[i + 1];
      const char lo = value[i + 2];
      const int highNibble = hexNibbleValue(hi);
      const int lowNibble = hexNibbleValue(lo);
      if (highNibble >= 0 && lowNibble >= 0) {
        decoded += (char)((highNibble << 4) | lowNibble);
        i += 2;
        continue;
      }
    }

    decoded += c;
  }

  return decoded;
}

bool saveHttpResponseBodyToFile(HTTPClient &http, const char *path, size_t *savedBytes) {
  if (!sdCardReady) {
    return false;
  }

  SD_MMC.remove(path);
  File outputFile = SD_MMC.open(path, FILE_WRITE);
  if (!outputFile) {
    USBSerial.print("No se pudo abrir para escritura: ");
    USBSerial.println(path);
    return false;
  }

  const int written = http.writeToStream(&outputFile);
  outputFile.flush();
  const size_t fileSize = outputFile.size();
  outputFile.close();

  USBSerial.print("Respuesta guardada en SD, bytes: ");
  USBSerial.println(fileSize);

  if (savedBytes != nullptr) {
    *savedBytes = fileSize;
  }

  if (written < 0 || fileSize == 0) {
    SD_MMC.remove(path);
    return false;
  }

  return true;
}

void closeRecordingFile() {
  if (recordingFile) {
    recordingFile.flush();
    recordingFile.close();
  }
  pendingFileFlushBytes = 0;
}

bool initSdCard() {
  if (sdCardReady) {
    return true;
  }

  setAudioInitStep("SD init");
  SD_MMC.end();

  if (!SD_MMC.setPins(SDMMC_CLK, SDMMC_CMD, SDMMC_DATA)) {
    USBSerial.println("No se pudieron configurar los pines de la SD");
    lastAudioError = "Error SD";
    audioInitStep = "Pines SD";
    return false;
  }

  if (!SD_MMC.begin("/sdcard", true, false)) {
    USBSerial.println("No se pudo montar la tarjeta SD");
    lastAudioError = "Error SD";
    audioInitStep = "Monta SD";
    return false;
  }

  if (SD_MMC.cardType() == CARD_NONE) {
    USBSerial.println("No se detecta tarjeta SD");
    lastAudioError = "Sin SD";
    audioInitStep = "Detecta SD";
    SD_MMC.end();
    return false;
  }

  sdCardReady = true;
  USBSerial.print("SD lista, tamano MB: ");
  USBSerial.println((unsigned long)(SD_MMC.cardSize() / (1024ULL * 1024ULL)));
  return true;
}

bool beginRecordingFile() {
  if (!initSdCard()) {
    return false;
  }

  closeRecordingFile();
  SD_MMC.remove(RECORDING_FILE_PATH);

  setAudioInitStep("Crea WAV");
  recordingFile = SD_MMC.open(RECORDING_FILE_PATH, FILE_WRITE);
  if (!recordingFile) {
    USBSerial.println("No se pudo abrir el archivo WAV en la SD");
    lastAudioError = "Error SD";
    audioInitStep = "Abre WAV";
    return false;
  }

  uint8_t wavHeader[WAV_HEADER_SIZE];
  memset(wavHeader, 0, sizeof(wavHeader));
  writeWavHeader(wavHeader, 0);

  if (recordingFile.write(wavHeader, sizeof(wavHeader)) != sizeof(wavHeader)) {
    USBSerial.println("No se pudo escribir la cabecera WAV");
    closeRecordingFile();
    lastAudioError = "Error SD";
    audioInitStep = "Header WAV";
    return false;
  }

  recordedPcmBytes = 0;
  pendingFileFlushBytes = 0;
  return true;
}

bool finalizeRecordingFile() {
  if (!recordingFile) {
    lastAudioError = "Error SD";
    audioInitStep = "Cierra WAV";
    return false;
  }

  uint8_t wavHeader[WAV_HEADER_SIZE];
  memset(wavHeader, 0, sizeof(wavHeader));
  writeWavHeader(wavHeader, recordedPcmBytes);

  if (!recordingFile.seek(0)) {
    USBSerial.println("No se pudo volver al inicio del WAV");
    closeRecordingFile();
    lastAudioError = "Error SD";
    audioInitStep = "Seek WAV";
    return false;
  }

  if (recordingFile.write(wavHeader, sizeof(wavHeader)) != sizeof(wavHeader)) {
    USBSerial.println("No se pudo actualizar la cabecera WAV");
    closeRecordingFile();
    lastAudioError = "Error SD";
    audioInitStep = "Final WAV";
    return false;
  }

  recordingFile.flush();
  recordingFile.close();
  pendingFileFlushBytes = 0;
  USBSerial.print("WAV finalizado, bytes PCM: ");
  USBSerial.println(recordedPcmBytes);
  return true;
}

// =========================
// WIFI
// =========================

void writeUint16LE(uint8_t *dst, uint16_t value) {
  dst[0] = (uint8_t)(value & 0xFF);
  dst[1] = (uint8_t)((value >> 8) & 0xFF);
}

void writeUint32LE(uint8_t *dst, uint32_t value) {
  dst[0] = (uint8_t)(value & 0xFF);
  dst[1] = (uint8_t)((value >> 8) & 0xFF);
  dst[2] = (uint8_t)((value >> 16) & 0xFF);
  dst[3] = (uint8_t)((value >> 24) & 0xFF);
}

void writeWavHeader(uint8_t *buffer, size_t pcmBytes) {
  memcpy(buffer + 0, "RIFF", 4);
  writeUint32LE(buffer + 4, (uint32_t)(36 + pcmBytes));
  memcpy(buffer + 8, "WAVE", 4);
  memcpy(buffer + 12, "fmt ", 4);
  writeUint32LE(buffer + 16, 16);
  writeUint16LE(buffer + 20, 1);
  writeUint16LE(buffer + 22, audioChannelCount);
  writeUint32LE(buffer + 24, AUDIO_SAMPLE_RATE);
  writeUint32LE(buffer + 28, currentAudioBytesPerSecond());
  writeUint16LE(buffer + 32, audioChannelCount * (AUDIO_BITS_PER_SAMPLE / 8));
  writeUint16LE(buffer + 34, AUDIO_BITS_PER_SAMPLE);
  memcpy(buffer + 36, "data", 4);
  writeUint32LE(buffer + 40, (uint32_t)pcmBytes);
}

void resetAudioHardware(bool releaseBuffer) {
  audioReady = false;
  recordedPcmBytes = 0;
  audioInputCodec = AUDIO_INPUT_CODEC_NONE;
  audioPathLabel = "";
  audioInitStep = "";
  audioChannelCount = 1;
  audioSlotMode = I2S_SLOT_MODE_MONO;

  if (i2sStarted) {
    i2s.end();
    i2sStarted = false;
  }

  if (es7210Codec != nullptr) {
    es7210_stop(es7210Codec);
    es7210_delete(es7210Codec);
    es7210Codec = nullptr;
  }

  if (es8311Codec != nullptr) {
    es8311_delete(es8311Codec);
    es8311Codec = nullptr;
  }

  pinMode(AUDIO_ENABLE_PIN, OUTPUT);
  digitalWrite(AUDIO_ENABLE_PIN, LOW);

  closeRecordingFile();

}

void showAudioErrorAndAllowRetry(const String& reason = "Error audio") {
  appState = STATE_IDLE;
  setStatusMessage(reason + " · BOOT reintenta", RGB565_RED);
}


bool beginI2S(i2s_slot_mode_t slotMode) {
  setAudioInitStep((slotMode == I2S_SLOT_MODE_MONO) ? "I2S mono" : "I2S stereo");

  if (i2sStarted) {
    i2s.end();
    i2sStarted = false;
  }

  i2s.setPins(AUDIO_I2S_BCLK, AUDIO_I2S_WS, AUDIO_I2S_DOUT, AUDIO_I2S_DIN, AUDIO_I2S_MCLK);
  i2s.setTimeout(AUDIO_READ_TIMEOUT_MS);

  if (!i2s.begin(I2S_MODE_STD, AUDIO_SAMPLE_RATE, I2S_DATA_BIT_WIDTH_16BIT, slotMode, (slotMode == I2S_SLOT_MODE_MONO) ? I2S_STD_SLOT_LEFT : I2S_STD_SLOT_BOTH)) {
    USBSerial.println("No se pudo iniciar I2S");
    lastAudioError = (slotMode == I2S_SLOT_MODE_MONO) ? "Error I2S mono" : "Error I2S stereo";
    return false;
  }

  i2sStarted = true;
  audioSlotMode = slotMode;
  return true;
}

bool initEs8311Mic() {
  setAudioInitStep("Init ES8311");
  es8311Codec = es8311_create(AUDIO_I2C_PORT, es8311CodecAddress);
  if (es8311Codec == nullptr) {
    lastAudioError = "Error ES8311";
    USBSerial.println("No se pudo crear el codec ES8311");
    return false;
  }

  const es8311_clock_config_t clockConfig = {
    .mclk_inverted = false,
    .sclk_inverted = false,
    .mclk_from_mclk_pin = true,
    .mclk_frequency = (int)(AUDIO_SAMPLE_RATE * 256),
    .sample_frequency = (int)AUDIO_SAMPLE_RATE
  };

  esp_err_t err = es8311_init(es8311Codec, &clockConfig, ES8311_RESOLUTION_16, ES8311_RESOLUTION_16);
  if (err != ESP_OK) {
    lastAudioError = "Error ES8311";
    USBSerial.print("Error es8311_init: ");
    USBSerial.println(esp_err_to_name(err));
    es8311_delete(es8311Codec);
    es8311Codec = nullptr;
    return false;
  }

  err = es8311_sample_frequency_config(es8311Codec, clockConfig.mclk_frequency, clockConfig.sample_frequency);
  if (err != ESP_OK) {
    lastAudioError = "Error ES8311";
    USBSerial.print("Error es8311_sample_frequency_config: ");
    USBSerial.println(esp_err_to_name(err));
    es8311_delete(es8311Codec);
    es8311Codec = nullptr;
    return false;
  }

  err = es8311_microphone_config(es8311Codec, false);
  if (err != ESP_OK) {
    lastAudioError = "Error ES8311";
    USBSerial.print("Error es8311_microphone_config: ");
    USBSerial.println(esp_err_to_name(err));
    es8311_delete(es8311Codec);
    es8311Codec = nullptr;
    return false;
  }

  err = es8311_voice_volume_set(es8311Codec, currentSpeakerVolume(), nullptr);
  if (err != ESP_OK) {
    lastAudioError = "Error ES8311";
    USBSerial.print("Error es8311_voice_volume_set: ");
    USBSerial.println(esp_err_to_name(err));
    es8311_delete(es8311Codec);
    es8311Codec = nullptr;
    return false;
  }

  err = es8311_microphone_gain_set(es8311Codec, AUDIO_MIC_GAIN);
  if (err != ESP_OK) {
    lastAudioError = "Error ES8311";
    USBSerial.print("Error es8311_microphone_gain_set: ");
    USBSerial.println(esp_err_to_name(err));
    es8311_delete(es8311Codec);
    es8311Codec = nullptr;
    return false;
  }

  audioInputCodec = AUDIO_INPUT_CODEC_ES8311;
  return true;
}

bool ensureSpeakerReady() {
  pinMode(AUDIO_ENABLE_PIN, OUTPUT);
  digitalWrite(AUDIO_ENABLE_PIN, HIGH);
  delay(20);

  if (!i2sStarted) {
    audioChannelCount = 1;
    if (!beginI2S(I2S_SLOT_MODE_MONO)) {
      USBSerial.println("No se pudo iniciar I2S para speaker");
      return false;
    }
  }

  if (es8311Codec != nullptr) {
    es8311_voice_volume_set(es8311Codec, currentSpeakerVolume(), nullptr);
    return true;
  }

  const uint8_t es8311Candidates[] = {ES8311_ADDRESS_0, ES8311_ADDRESS_1};
  const int detectedEs8311 = findFirstI2CDevice(es8311Candidates, sizeof(es8311Candidates) / sizeof(es8311Candidates[0]));
  if (detectedEs8311 < 0) {
    USBSerial.println("No se detecto ES8311 para reproducir");
    return false;
  }

  es8311CodecAddress = (uint8_t)detectedEs8311;
  USBSerial.print("ES8311 para speaker en ");
  USBSerial.println(hexAddressString(es8311CodecAddress));
  return initEs8311Mic();
}

void applySpeakerVolume() {
  if (es8311Codec != nullptr) {
    es8311_voice_volume_set(es8311Codec, currentSpeakerVolume(), nullptr);
  }
}

void showVolumeStatus() {
  setStatusMessage("Volumen " + String(currentSpeakerVolume()) + "%", RGB565_CYAN);
}

void stepSpeakerVolume(int direction) {
  int nextVolume = speakerVolumePercent + (direction * AUDIO_VOLUME_STEP);
  if (nextVolume < AUDIO_VOLUME_MIN) {
    nextVolume = AUDIO_VOLUME_MIN;
  } else if (nextVolume > AUDIO_VOLUME_MAX) {
    nextVolume = AUDIO_VOLUME_MAX;
  }

  speakerVolumePercent = nextVolume;
  applySpeakerVolume();
  showVolumeStatus();
}

void cycleSpeakerVolume() {
  stepSpeakerVolume(1);
}

bool initEs7210Mic() {
  setAudioInitStep("Init ES7210");
  es7210Codec = es7210_create(AUDIO_I2C_PORT, es7210CodecAddress);
  if (es7210Codec == nullptr) {
    lastAudioError = "Error ES7210";
    USBSerial.println("No se pudo crear el codec ES7210");
    return false;
  }

  // The newer official BSP for this watch initializes microphone input through ES7210.
  esp_err_t err = es7210_init(es7210Codec, AUDIO_SAMPLE_RATE, AUDIO_ES7210_GAIN, (es7210_input_mics_t)(ES7210_INPUT_MIC1 | ES7210_INPUT_MIC2));
  if (err != ESP_OK) {
    lastAudioError = "Error ES7210";
    USBSerial.print("Error es7210_init: ");
    USBSerial.println(esp_err_to_name(err));
    es7210_delete(es7210Codec);
    es7210Codec = nullptr;
    return false;
  }

  audioInputCodec = AUDIO_INPUT_CODEC_ES7210;
  return true;
}

bool initAudioHardware() {
  if (audioReady) {
    return true;
  }

  // Si un intento anterior fallo a mitad, limpiamos antes de reintentar.
  resetAudioHardware(false);
  lastAudioError = "Init audio";
  setAudioInitStep("Audio init");

  setAudioInitStep("GPIO46 HIGH");
  pinMode(AUDIO_ENABLE_PIN, OUTPUT);
  digitalWrite(AUDIO_ENABLE_PIN, HIGH);
  delay(120);

  setAudioInitStep("I2C begin");
  if (!ensureMainI2CBus()) {
    USBSerial.println("No se pudo iniciar I2C");
    lastAudioError = "Error I2C";
    const String failureReason = lastAudioError;
    const String failureStep = audioInitStep;
    resetAudioHardware(false);
    lastAudioError = failureReason;
    audioInitStep = failureStep;
    return false;
  }

  setAudioInitStep("Busca codecs");
  const uint8_t es7210Candidates[] = {ES7210_ADDRESS_00, ES7210_ADDRESS_01, ES7210_ADDRESS_10, ES7210_ADDRESS_11};
  const uint8_t es8311Candidates[] = {ES8311_ADDRESS_0, ES8311_ADDRESS_1};
  const int detectedEs7210 = findFirstI2CDevice(es7210Candidates, sizeof(es7210Candidates) / sizeof(es7210Candidates[0]));
  const int detectedEs8311 = findFirstI2CDevice(es8311Candidates, sizeof(es8311Candidates) / sizeof(es8311Candidates[0]));

  if (detectedEs7210 >= 0) {
    es7210CodecAddress = (uint8_t)detectedEs7210;
    USBSerial.print("ES7210 detectado en I2C: ");
    USBSerial.println(hexAddressString(es7210CodecAddress));
  }
  if (detectedEs8311 >= 0) {
    es8311CodecAddress = (uint8_t)detectedEs8311;
    USBSerial.print("ES8311 detectado en I2C: ");
    USBSerial.println(hexAddressString(es8311CodecAddress));
  }

  if (detectedEs7210 < 0 && detectedEs8311 < 0) {
    USBSerial.println("No se detecto ningun codec de audio en I2C");
    lastAudioError = "Sin codec";
    const String failureReason = lastAudioError;
    const String failureStep = audioInitStep;
    resetAudioHardware(false);
    lastAudioError = failureReason;
    audioInitStep = failureStep;
    return false;
  }

  const AudioInitAttempt attempts[] = {
    {AUDIO_INPUT_CODEC_ES7210, I2S_SLOT_MODE_MONO, 1, "ES7210 mono"},
    {AUDIO_INPUT_CODEC_ES7210, I2S_SLOT_MODE_STEREO, 2, "ES7210 stereo"},
    {AUDIO_INPUT_CODEC_ES8311, I2S_SLOT_MODE_MONO, 1, "ES8311 mono"},
    {AUDIO_INPUT_CODEC_ES8311, I2S_SLOT_MODE_STEREO, 2, "ES8311 stereo"},
  };

  for (size_t i = 0; i < (sizeof(attempts) / sizeof(attempts[0])); i++) {
    const AudioInitAttempt &attempt = attempts[i];

    if (attempt.codec == AUDIO_INPUT_CODEC_ES7210 && detectedEs7210 < 0) {
      continue;
    }
    if (attempt.codec == AUDIO_INPUT_CODEC_ES8311 && detectedEs8311 < 0) {
      continue;
    }

    USBSerial.print("Probando audio: ");
    USBSerial.println(attempt.label);
    setAudioInitStep(String("Try ") + attempt.label);

    if (!beginI2S(attempt.slotMode)) {
      continue;
    }

    audioChannelCount = attempt.channelCount;

    bool codecOk = false;
    if (attempt.codec == AUDIO_INPUT_CODEC_ES7210) {
      codecOk = initEs7210Mic();
    } else if (attempt.codec == AUDIO_INPUT_CODEC_ES8311) {
      codecOk = initEs8311Mic();
    }

    if (codecOk) {
      audioReady = true;
      audioPathLabel = String(attempt.label);
      USBSerial.print("Audio listo con ");
      USBSerial.println(audioPathLabel);
      return true;
    }

    if (i2sStarted) {
      i2s.end();
      i2sStarted = false;
    }
  }

  if (lastAudioError.length() == 0) {
    lastAudioError = "Error codec";
  }

  const String failureReason = lastAudioError;
  const String failureStep = audioInitStep;
  resetAudioHardware(false);
  lastAudioError = failureReason;
  audioInitStep = failureStep;
  return false;
}

bool playWavFileFromSd(const char *filePath, bool updateUi, const String& statusMessage, bool *stoppedByUser) {
  if (stoppedByUser != nullptr) {
    *stoppedByUser = false;
  }

  if (!initSdCard()) {
    USBSerial.println("Reproduccion omitida: SD no disponible");
    return false;
  }

  File previewFile = SD_MMC.open(filePath, FILE_READ);
  if (!previewFile) {
    USBSerial.print("Reproduccion omitida: no se abre WAV ");
    USBSerial.println(filePath);
    return false;
  }

  const size_t previewSize = previewFile.size();
  if (previewSize <= WAV_HEADER_SIZE) {
    previewFile.close();
    USBSerial.println("Reproduccion omitida: WAV vacio");
    return false;
  }

  if (!ensureSpeakerReady()) {
    previewFile.close();
    USBSerial.println("Reproduccion omitida: speaker no listo");
    return false;
  }

  if (!previewFile.seek(WAV_HEADER_SIZE)) {
    previewFile.close();
    USBSerial.println("Reproduccion omitida: no se puede saltar cabecera WAV");
    return false;
  }

  if (updateUi && statusMessage.length() > 0) {
    setStatusMessage(statusMessage, RGB565_WHITE);
  }

  USBSerial.print("Reproduciendo WAV bytes: ");
  USBSerial.println(previewSize - WAV_HEADER_SIZE);

  bool bootPressedPrev = false;
  bool bootAdjusting = false;
  bool powerAdjusting = false;
  uint32_t bootPressedMs = 0;
  uint32_t lastBootStepMs = 0;
  uint32_t lastPowerStepMs = 0;
  size_t totalPlayed = 0;
  while (previewFile.available()) {
    updatePowerButton();
    const uint32_t now = millis();
    const bool bootPressed = (digitalRead(RECORD_BUTTON_PIN) == LOW);
    const bool powerPressed = powerButton.isPressed();

    if (bootPressed && !bootPressedPrev) {
      bootPressedMs = now;
      bootAdjusting = false;
      lastBootStepMs = 0;
    } else if (!bootPressed && bootPressedPrev) {
      bootAdjusting = false;
      bootPressedMs = 0;
      lastBootStepMs = 0;
    }

    if (bootPressed) {
      if (!bootAdjusting && (now - bootPressedMs) >= BUTTON_VOLUME_HOLD_START_MS) {
        bootAdjusting = true;
        lastBootStepMs = 0;
      }

      if (bootAdjusting && (lastBootStepMs == 0 || (now - lastBootStepMs) >= BUTTON_VOLUME_REPEAT_MS)) {
        stepSpeakerVolume(1);
        lastBootStepMs = now;
      }
    }

    if (powerButton.pressedEvent) {
      powerAdjusting = false;
      lastPowerStepMs = 0;
    }
    if (powerButton.releasedEvent) {
      const uint32_t powerHeldMs = now - powerButtonPressStartedMs;
      if (!powerAdjusting && powerHeldMs < BUTTON_VOLUME_HOLD_START_MS) {
        USBSerial.println("Reproduccion detenida por PWR");
        if (stoppedByUser != nullptr) {
          *stoppedByUser = true;
        }
        break;
      }
      powerAdjusting = false;
      lastPowerStepMs = 0;
    }

    if (powerPressed) {
      if (!powerAdjusting && (now - powerButtonPressStartedMs) >= BUTTON_VOLUME_HOLD_START_MS) {
        powerAdjusting = true;
        lastPowerStepMs = 0;
      }

      if (powerAdjusting && (lastPowerStepMs == 0 || (now - lastPowerStepMs) >= BUTTON_VOLUME_REPEAT_MS)) {
        stepSpeakerVolume(-1);
        lastPowerStepMs = now;
      }
    }

    bootPressedPrev = bootPressed;
    handleTouchScroll();

    const size_t bytesToRead = min((size_t)AUDIO_CHUNK_BYTES, (size_t)previewFile.available());
    const size_t bytesRead = previewFile.read(audioScratch, bytesToRead);
    if (bytesRead == 0) {
      break;
    }

    const size_t bytesWritten = i2s.write(audioScratch, bytesRead);
    if (bytesWritten == 0) {
      USBSerial.println("Preview interrumpida: i2s.write devolvio 0");
      break;
    }

    totalPlayed += bytesWritten;
    delay(1);
  }

  // Playback consumes PWR; the caller must not act on the same release again.
  powerButton.pressedEvent = powerButton.releasedEvent = false;
  previewFile.close();
  USBSerial.print("WAV reproducido, bytes: ");
  USBSerial.println(totalPlayed);
  return totalPlayed > 0;
}

bool playReminderToneFromSd() {
  if (!initSdCard()) {
    USBSerial.println("Tono recordatorio omitido: SD no disponible");
    return false;
  }

  const String toneCandidates[2] = {
    normalizedReminderToneName(reminderOverlay.tone),
    String(DEFAULT_REMINDER_TONE_NAME)
  };

  for (size_t i = 0; i < 2; ++i) {
    const String toneName = toneCandidates[i];
    if (toneName.length() == 0) {
      continue;
    }
    if (i == 1 && toneName == toneCandidates[0]) {
      continue;
    }

    const String tonePath = reminderTonePathForName(toneName);
    File probeFile = SD_MMC.open(tonePath.c_str(), FILE_READ);
    if (!probeFile) {
      USBSerial.print("Tono recordatorio no encontrado: ");
      USBSerial.println(tonePath);
      continue;
    }

    const size_t toneSize = probeFile.size();
    probeFile.close();
    if (toneSize <= WAV_HEADER_SIZE) {
      USBSerial.print("Tono recordatorio vacio o invalido: ");
      USBSerial.println(tonePath);
      continue;
    }

    USBSerial.print("Reproduciendo tono recordatorio: ");
    USBSerial.println(tonePath);
    bool stoppedByUser = false;
    const bool played = playWavFileFromSd(tonePath.c_str(), false, "", &stoppedByUser);
    if (stoppedByUser && reminderOverlay.visible) {
      dismissReminderOverlay(true);
    }
    if (played) {
      reminderOverlay.tone = toneName;
    }
    return played;
  }

  USBSerial.println("No hay tono recordatorio valido; ni solicitado ni tono1");
  return false;
}

void serviceReminderToneLoop() {
  if (!reminderOverlay.visible) {
    return;
  }

  const uint32_t now = millis();
  if (lastReminderTonePlayedMs != 0 && (now - lastReminderTonePlayedMs) < REMINDER_TONE_REPEAT_DELAY_MS) {
    return;
  }

  if (playReminderToneFromSd()) {
    lastReminderTonePlayedMs = millis();
  } else if (lastReminderTonePlayedMs == 0) {
    lastReminderTonePlayedMs = millis();
  }
}

bool playRecordedAudioPreview() {
  if (!PLAY_AUDIO_PREVIEW_BEFORE_UPLOAD) {
    return true;
  }

  return playWavFileFromSd(RECORDING_FILE_PATH, true, "Reproduciendo...", nullptr);
}

void resetRecordingBuffer() {
  recordedPcmBytes = 0;
  pendingFileFlushBytes = 0;
  recordingStartedMs = 0;
  lastRecordingProgressLogMs = 0;
}

void cancelRecordingAndDiscard() {
  if (appState != STATE_RECORDING) {
    return;
  }

  USBSerial.println("Grabacion cancelada por PWR");
  closeRecordingFile();

  if (sdCardReady) {
    SD_MMC.remove(RECORDING_FILE_PATH);
  }

  resetRecordingBuffer();
  appState = STATE_IDLE;
  shutdownAudioForIdle();
  setStatusMessage("Grabacion cancelada", RGB565_YELLOW);
}

void flushAudioInput() {
  for (int i = 0; i < 4; i++) {
    i2s.readBytes((char *)audioScratch, AUDIO_CHUNK_BYTES);
  }
}

void startRecording() {
  markUserInteraction();
  if (appState != STATE_IDLE) {
    return;
  }

  if (!initSdCard()) {
    showAudioErrorAndAllowRetry("Error SD\n" + audioInitStep);
    return;
  }

  if (!initAudioHardware()) {
    USBSerial.println("Inicializacion de audio fallida. Reintenta pulsando BOOT.");
    showAudioErrorAndAllowRetry(composeAudioErrorMessage());
    return;
  }

  if (!beginRecordingFile()) {
    showAudioErrorAndAllowRetry("Error SD\n" + audioInitStep);
    return;
  }

  resetRecordingBuffer();
  flushAudioInput();

  recordingStartedMs = millis();
  lastRecordingProgressLogMs = recordingStartedMs;
  appState = STATE_RECORDING;
  USBSerial.println("Grabacion iniciada");
  setStatusMessage("Grabando...", RGB565_RED);
}

void captureRecordingChunk() {
  if (appState != STATE_RECORDING || !recordingFile) {
    return;
  }

  const size_t bytesRead = i2s.readBytes((char *)audioScratch, AUDIO_CHUNK_BYTES);

  if (bytesRead > 0) {
    const size_t bytesWritten = recordingFile.write(audioScratch, bytesRead);
    if (bytesWritten != bytesRead) {
      USBSerial.println("Error escribiendo audio en la SD");
      closeRecordingFile();
      appState = STATE_IDLE;
      showAudioErrorAndAllowRetry("Error SD\nEscribe WAV");
      return;
    }

    recordedPcmBytes += bytesWritten;
    pendingFileFlushBytes += bytesWritten;

    if (pendingFileFlushBytes >= RECORDING_FLUSH_INTERVAL_BYTES) {
      recordingFile.flush();
      pendingFileFlushBytes = 0;
    }

    const uint32_t now = millis();
    if ((now - lastRecordingProgressLogMs) >= RECORDING_PROGRESS_LOG_MS) {
      USBSerial.print("Grabando PCM bytes: ");
      USBSerial.print(recordedPcmBytes);
      USBSerial.print(" (~");
      USBSerial.print(pcmBytesToMilliseconds(recordedPcmBytes));
      USBSerial.println(" ms)");
      lastRecordingProgressLogMs = now;
    }
  }
}

UploadResult uploadRecordedAudio() {
  UploadResult result = {false, "Error HTTP", "", "", "", false, 0};

  if (!ensureWiFiConnected()) {
    result.message = "WiFi no conectada";
    return result;
  }

  if (!sdCardReady) {
    result.message = "SD no lista";
    return result;
  }

  if (recordedPcmBytes == 0) {
    result.message = "Audio vacio";
    return result;
  }

  HTTPClient http;
  WiFiClientSecure secureClient;
  secureClient.setInsecure();
  USBSerial.print("URL: ");
  USBSerial.println(SERVER_URL);

  if (!http.begin(secureClient, String(SERVER_URL))) {
    result.message = "Error URL";
    return result;
  }

  const char *responseHeaderKeys[] = {
    "Content-Type",
    "X-Reply-Text",
    "X-Reply-Text-Encoding",
    "X-User-Text",
    "X-User-Text-Encoding",
    "X-Reply-Audio-Format",
    "X-Reply-Sample-Rate"
  };
  http.collectHeaders(responseHeaderKeys, sizeof(responseHeaderKeys) / sizeof(responseHeaderKeys[0]));

  http.setTimeout(90000);
  http.setFollowRedirects(HTTPC_STRICT_FOLLOW_REDIRECTS);
  http.addHeader("Content-Type", "audio/wav");
  http.addHeader("Accept", "audio/wav, application/json");
  http.addHeader("X-Audio-Sample-Rate", String(AUDIO_SAMPLE_RATE));
  http.addHeader("X-Audio-Channels", String(audioChannelCount));
  http.addHeader("X-Audio-Bits", String(AUDIO_BITS_PER_SAMPLE));
  http.addHeader("X-Device-Id", DEVICE_ID);

  File uploadFile = SD_MMC.open(RECORDING_FILE_PATH, FILE_READ);
  if (!uploadFile) {
    http.end();
    result.message = "No abre WAV";
    return result;
  }

  const size_t wavBytes = uploadFile.size();
  USBSerial.print("Enviando WAV bytes: ");
  USBSerial.println(wavBytes);

  uploadFile.seek(0);
  const int httpCode = http.sendRequest("POST", &uploadFile, wavBytes);
  uploadFile.close();
  result.httpCode = httpCode;
  USBSerial.print("HTTP code: ");
  USBSerial.println(httpCode);

  if (httpCode <= 0) {
    const String httpErrorText = http.errorToString(httpCode);
    USBSerial.print("HTTP error: ");
    USBSerial.println(httpErrorText);
    USBSerial.print("WiFi status: ");
    USBSerial.println(WiFi.status());
    http.end();
    result.message = trimmedServerMessage(httpErrorText, 48);
    return result;
  }

  const String contentType = http.header("Content-Type");
  const String encodedReply = http.header("X-Reply-Text");
  const String replyEncoding = http.header("X-Reply-Text-Encoding");
  const String encodedUserText = http.header("X-User-Text");
  const String userTextEncoding = http.header("X-User-Text-Encoding");

  USBSerial.print("Content-Type respuesta: ");
  USBSerial.println(contentType);
  if (encodedReply.length() > 0) {
    USBSerial.print("X-Reply-Text: ");
    USBSerial.println(encodedReply);
  }

  if (contentType.startsWith("audio/")) {
    const String decodedReply = (replyEncoding == "url") ? urlDecode(encodedReply) : encodedReply;
    const String decodedUserText = (userTextEncoding == "url") ? urlDecode(encodedUserText) : encodedUserText;
    size_t savedAudioBytes = 0;

    if (!saveHttpResponseBodyToFile(http, RESPONSE_AUDIO_FILE_PATH, &savedAudioBytes)) {
      http.end();
      result.message = "No guarda audio";
      return result;
    }

    if (savedAudioBytes <= WAV_HEADER_SIZE) {
      SD_MMC.remove(RESPONSE_AUDIO_FILE_PATH);
      http.end();
      result.message = "Audio resp vacio";
      return result;
    }

    result.success = true;
    result.message = "Audio enviado";
    result.userText = decodedUserText;
    result.reply = decodedReply;
    result.audioPath = RESPONSE_AUDIO_FILE_PATH;
    result.hasAudio = true;
    http.end();
    return result;
  }

  const String response = http.getString();
  USBSerial.println("Respuesta servidor:");
  USBSerial.println(response);
  if (httpCode < 200 || httpCode >= 300) {
    result.message = "HTTP " + String(httpCode);

    if (response.length() > 0) {
      DynamicJsonDocument errorDoc(2048);
      const DeserializationError errorJsonErr = deserializeJson(errorDoc, response);
      if (!errorJsonErr) {
        const char *reply = errorDoc["reply"];
        if (reply != nullptr && reply[0] != '\0') {
          result.message = String(reply);
        }
      } else {
        result.message = trimmedServerMessage(response);
      }
    }

    http.end();
    return result;
  }

  result.success = true;
  result.message = "Audio enviado";

  if (response.length() == 0) {
    result.success = false;
    result.message = "Sin respuesta";
    http.end();
    return result;
  }

  DynamicJsonDocument responseDoc(2048);
  const DeserializationError jsonErr = deserializeJson(responseDoc, response);
  if (jsonErr) {
    USBSerial.print("JSON no parseado: ");
    USBSerial.println(jsonErr.c_str());
    result.success = false;
    result.message = "JSON invalido";
    http.end();
    return result;
  }

  const char *reply = responseDoc["reply"];
  const char *userText = responseDoc["user_text"];
  if (reply != nullptr && reply[0] != '\0') {
    result.reply = String(reply);
  } else {
    result.success = false;
    result.message = "Sin reply";
  }
  if (userText != nullptr && userText[0] != '\0') {
    result.userText = String(userText);
  }

  http.end();
  return result;
}

void uploadAudioTask(void *param) {
  (void)param;
  uploadTaskResult = uploadRecordedAudio();
  uploadTaskRunning = false;
  uploadTaskResultReady = true;
  uploadTaskHandle = nullptr;
  vTaskDelete(nullptr);
}

void startUploadTask() {
  if (uploadTaskRunning || uploadTaskHandle != nullptr) {
    return;
  }

  uploadTaskResult.success = false;
  uploadTaskResult.message = "Error HTTP";
  uploadTaskResult.userText = "";
  uploadTaskResult.reply = "";
  uploadTaskResult.audioPath = "";
  uploadTaskResult.hasAudio = false;
  uploadTaskResult.httpCode = 0;
  uploadTaskResultReady = false;
  uploadTaskRunning = true;

  BaseType_t created = xTaskCreate(
    uploadAudioTask,
    "uploadAudioTask",
    16384,
    nullptr,
    1,
    &uploadTaskHandle
  );

  if (created != pdPASS) {
    uploadTaskRunning = false;
    uploadTaskHandle = nullptr;
    uploadTaskResult.success = false;
    uploadTaskResult.message = "Error tarea HTTP";
    uploadTaskResult.userText = "";
    uploadTaskResult.reply = "";
    uploadTaskResult.audioPath = "";
    uploadTaskResult.hasAudio = false;
    uploadTaskResult.httpCode = 0;
    uploadTaskResultReady = true;
    USBSerial.println("No se pudo crear la tarea de upload");
  } else {
    USBSerial.println("Tarea de upload iniciada");
  }
}

void processCompletedUpload() {
  if (appState != STATE_UPLOADING || !uploadTaskResultReady) {
    return;
  }

  uploadTaskResultReady = false;
  UploadResult result = uploadTaskResult;

  if (!result.success) {
    setStatusMessage(result.message, RGB565_RED);
    appState = STATE_IDLE;
    shutdownAudioForIdle();
    return;
  }

  setStatusMessage("Audio enviado", RGB565_GREEN);
  delay(300);

  if (result.userText.length() > 0) {
    addChatMessage(result.userText, true);
  }

  if (result.reply.length() > 0) {
    addChatMessage(result.reply, false);
  } else if (!result.hasAudio) {
    setStatusMessage("Sin respuesta", RGB565_RED);
    appState = STATE_IDLE;
    shutdownAudioForIdle();
    return;
  }

  if (result.hasAudio && result.audioPath.length() > 0) {
    setStatusMessage("Reproduciendo respuesta...", RGB565_CYAN);
    bool stoppedByUser = false;
    if (!playWavFileFromSd(result.audioPath.c_str(), false, "", &stoppedByUser)) {
      if (!stoppedByUser) {
        USBSerial.println("No se pudo reproducir la respuesta TTS");
      }
    }
    if (stoppedByUser) {
      setStatusMessage("Audio detenido", RGB565_YELLOW);
      delay(200);
    }
  }

  markUserInteraction();
  appState = STATE_IDLE;
  shutdownAudioForIdle();
  showIdlePrompt();
}

void stopRecordingAndUpload() {
  markUserInteraction();
  if (appState != STATE_RECORDING && appState != STATE_UPLOADING) {
    return;
  }

  appState = STATE_UPLOADING;
  USBSerial.print("Grabacion finalizada, bytes PCM: ");
  USBSerial.println(recordedPcmBytes);
  USBSerial.print("Duracion PCM estimada (ms): ");
  USBSerial.println(pcmBytesToMilliseconds(recordedPcmBytes));

  if (recordedPcmBytes < minimumUploadPcmBytes()) {
    USBSerial.println("Audio demasiado corto, no se enviara");
    closeRecordingFile();
    if (sdCardReady) {
      SD_MMC.remove(RECORDING_FILE_PATH);
    }
    setStatusMessage("Audio corto " + String(pcmBytesToMilliseconds(recordedPcmBytes)) + " ms", RGB565_RED);
    appState = STATE_IDLE;
    shutdownAudioForIdle();
    return;
  }

  if (!finalizeRecordingFile()) {
    setStatusMessage("Error SD " + audioInitStep, RGB565_RED);
    appState = STATE_IDLE;
    shutdownAudioForIdle();
    return;
  }

  if (PLAY_AUDIO_PREVIEW_BEFORE_UPLOAD) {
    playRecordedAudioPreview();
  }

  setStatusMessage("Enviando audio...", RGB565_WHITE);
  startUploadTask();
}

void handleButtonRelease(uint32_t pressDurationMs) {
  if (appState == STATE_RECORDING) {
    if ((millis() - recordingStartedMs) < MIN_RECORDING_STOP_MS) {
      USBSerial.println("Ignorando BOOT: grabacion demasiado corta para detener");
      return;
    }
    stopRecordingAndUpload();
    return;
  }

  if (appState != STATE_IDLE) {
    return;
  }

  startRecording();
}

void handleHeldVolumeButtons() {
  if (appState == STATE_RECORDING) {
    return;
  }

  const uint32_t now = millis();

  if (recordButton.isPressed()) {
    if (!bootVolumeAdjustActive && (now - buttonPressStartedMs) >= BUTTON_VOLUME_HOLD_START_MS) {
      bootVolumeAdjustActive = true;
      lastBootVolumeStepMs = 0;
    }

    if (bootVolumeAdjustActive && (lastBootVolumeStepMs == 0 || (now - lastBootVolumeStepMs) >= BUTTON_VOLUME_REPEAT_MS)) {
      stepSpeakerVolume(1);
      lastBootVolumeStepMs = now;
    }
  }

  if (powerButton.isPressed()) {
    if (!powerVolumeAdjustActive && (now - powerButtonPressStartedMs) >= BUTTON_VOLUME_HOLD_START_MS) {
      powerVolumeAdjustActive = true;
      lastPowerVolumeStepMs = 0;
    }

    if (powerVolumeAdjustActive && (lastPowerVolumeStepMs == 0 || (now - lastPowerVolumeStepMs) >= BUTTON_VOLUME_REPEAT_MS)) {
      stepSpeakerVolume(-1);
      lastPowerVolumeStepMs = now;
    }
  }
}

// =========================
// SETUP / LOOP

