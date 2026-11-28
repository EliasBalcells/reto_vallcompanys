#include "watch_app.h"
#include "watch_logo.h"

// Home screen is shown at boot and after a while without chat activity.
static const uint32_t HOME_IDLE_MS = 90000;
static bool chatRecentlyActive = false;
static uint32_t lastChatActivityMs = 0;
static int lastRecordingSecondShown = -1;
static int lastThinkingPhaseShown = -1;

static void markChatActivity() {
  chatRecentlyActive = true;
  lastChatActivityMs = millis();
}

static bool homeScreenWanted() {
  return chatHistoryCount == 0 || !chatRecentlyActive;
}

// Palette from the Vall Companys brand (logo and website): corporate blue
// #00406E, light blue #93B3D4 and bright blue #1B78E2, on a near-black navy
// ground. Flat fills only; surfaces are told apart by a step in tone.
uint16_t uiColorBackground() {
  return gfx->color565(6, 18, 28);
}

uint16_t uiColorHeader() {
  return gfx->color565(6, 18, 28);
}

uint16_t uiColorPanel() {
  return gfx->color565(11, 34, 52);
}

uint16_t uiColorUserBubble() {
  return gfx->color565(147, 179, 212);
}

uint16_t uiColorReplyBubble() {
  return gfx->color565(14, 42, 64);
}

uint16_t uiColorBubbleShadow() {
  return gfx->color565(6, 18, 28);
}

uint16_t uiColorAccentBlue() {
  return gfx->color565(27, 120, 226);
}

uint16_t uiColorAccentPink() {
  return gfx->color565(27, 120, 226);
}

uint16_t uiColorMutedText() {
  return gfx->color565(147, 179, 212);
}

uint16_t uiColorInk() {
  return gfx->color565(255, 255, 255);
}

// Text on the light-blue surfaces (user bubble, secondary tile).
uint16_t uiColorOnInk() {
  return gfx->color565(6, 18, 28);
}

uint16_t uiColorBrand() {
  return gfx->color565(0, 64, 110);
}

void drawChatBackdrop() {
  // Keep the conversation background flat.  The display renders many thin
  // horizontal primitives with visible banding, especially around bubbles.
  gfx->fillRect(
    0,
    CHAT_AREA_TOP,
    gfx->width(),
    gfx->height() - CHAT_AREA_TOP - CHAT_AREA_BOTTOM_MARGIN,
    uiColorBackground()
  );
}

int currentSpeakerVolume() {
  return speakerVolumePercent;
}

String singleLineStatus(const String& text) {
  String value = sanitizeDisplayText(text, false);
  value.replace("\r", " ");
  value.replace("\n", " / ");
  value.trim();
  return trimmedServerMessage(value, 40);
}

void configureSpainTime() {
  if (timeSyncConfigured) {
    return;
  }

  configTzTime(SPAIN_TZ, "pool.ntp.org", "time.google.com", "time.windows.com");
  timeSyncConfigured = true;
  lastRenderedClockMinute = -1;
  USBSerial.println("Hora NTP configurada (Espana)");
}

String currentSpainTimeText() {
  const time_t now = time(nullptr);
  if (now < 1700000000) {
    return "--:--";
  }

  struct tm timeInfo;
  localtime_r(&now, &timeInfo);

  char buffer[6];
  snprintf(buffer, sizeof(buffer), "%02d:%02d", timeInfo.tm_hour, timeInfo.tm_min);
  return String(buffer);
}

enum UiGlyphDecoration {
  UI_GLYPH_NONE,
  UI_GLYPH_ACUTE,
  UI_GLYPH_GRAVE,
  UI_GLYPH_CIRCUMFLEX,
  UI_GLYPH_DIAERESIS,
  UI_GLYPH_TILDE,
  UI_GLYPH_CEDILLA,
};

// The built-in Arduino_GFX font is reliable on this display, but only contains
// ASCII. Keep using it and compose the few Spanish/Catalan marks it lacks.
static int uiNativeTextSize = 1;
static uint16_t uiNativeTextColor = RGB565_WHITE;

bool resolveLatin1Letter(uint8_t value, char& base, UiGlyphDecoration& decoration) {
  decoration = UI_GLYPH_NONE;

  switch (value) {
    case 0x80: base = 'A'; decoration = UI_GLYPH_GRAVE; return true;      // A grave
    case 0x81: base = 'A'; decoration = UI_GLYPH_ACUTE; return true;     // A acute
    case 0x82: base = 'A'; decoration = UI_GLYPH_CIRCUMFLEX; return true;
    case 0x83: base = 'A'; decoration = UI_GLYPH_TILDE; return true;
    case 0x84: base = 'A'; decoration = UI_GLYPH_DIAERESIS; return true;
    case 0x87: base = 'C'; decoration = UI_GLYPH_CEDILLA; return true;
    case 0x88: base = 'E'; decoration = UI_GLYPH_GRAVE; return true;
    case 0x89: base = 'E'; decoration = UI_GLYPH_ACUTE; return true;
    case 0x8A: base = 'E'; decoration = UI_GLYPH_CIRCUMFLEX; return true;
    case 0x8B: base = 'E'; decoration = UI_GLYPH_DIAERESIS; return true;
    case 0x8C: base = 'I'; decoration = UI_GLYPH_GRAVE; return true;
    case 0x8D: base = 'I'; decoration = UI_GLYPH_ACUTE; return true;
    case 0x8E: base = 'I'; decoration = UI_GLYPH_CIRCUMFLEX; return true;
    case 0x8F: base = 'I'; decoration = UI_GLYPH_DIAERESIS; return true;
    case 0x91: base = 'N'; decoration = UI_GLYPH_TILDE; return true;
    case 0x92: base = 'O'; decoration = UI_GLYPH_GRAVE; return true;
    case 0x93: base = 'O'; decoration = UI_GLYPH_ACUTE; return true;
    case 0x94: base = 'O'; decoration = UI_GLYPH_CIRCUMFLEX; return true;
    case 0x95: base = 'O'; decoration = UI_GLYPH_TILDE; return true;
    case 0x96: base = 'O'; decoration = UI_GLYPH_DIAERESIS; return true;
    case 0x99: base = 'U'; decoration = UI_GLYPH_GRAVE; return true;
    case 0x9A: base = 'U'; decoration = UI_GLYPH_ACUTE; return true;
    case 0x9B: base = 'U'; decoration = UI_GLYPH_CIRCUMFLEX; return true;
    case 0x9C: base = 'U'; decoration = UI_GLYPH_DIAERESIS; return true;
    case 0xA0: base = 'a'; decoration = UI_GLYPH_GRAVE; return true;
    case 0xA1: base = 'a'; decoration = UI_GLYPH_ACUTE; return true;
    case 0xA2: base = 'a'; decoration = UI_GLYPH_CIRCUMFLEX; return true;
    case 0xA3: base = 'a'; decoration = UI_GLYPH_TILDE; return true;
    case 0xA4: base = 'a'; decoration = UI_GLYPH_DIAERESIS; return true;
    case 0xA7: base = 'c'; decoration = UI_GLYPH_CEDILLA; return true;
    case 0xA8: base = 'e'; decoration = UI_GLYPH_GRAVE; return true;
    case 0xA9: base = 'e'; decoration = UI_GLYPH_ACUTE; return true;
    case 0xAA: base = 'e'; decoration = UI_GLYPH_CIRCUMFLEX; return true;
    case 0xAB: base = 'e'; decoration = UI_GLYPH_DIAERESIS; return true;
    case 0xAC: base = 'i'; decoration = UI_GLYPH_GRAVE; return true;
    case 0xAD: base = 'i'; decoration = UI_GLYPH_ACUTE; return true;
    case 0xAE: base = 'i'; decoration = UI_GLYPH_CIRCUMFLEX; return true;
    case 0xAF: base = 'i'; decoration = UI_GLYPH_DIAERESIS; return true;
    case 0xB1: base = 'n'; decoration = UI_GLYPH_TILDE; return true;
    case 0xB2: base = 'o'; decoration = UI_GLYPH_GRAVE; return true;
    case 0xB3: base = 'o'; decoration = UI_GLYPH_ACUTE; return true;
    case 0xB4: base = 'o'; decoration = UI_GLYPH_CIRCUMFLEX; return true;
    case 0xB5: base = 'o'; decoration = UI_GLYPH_TILDE; return true;
    case 0xB6: base = 'o'; decoration = UI_GLYPH_DIAERESIS; return true;
    case 0xB9: base = 'u'; decoration = UI_GLYPH_GRAVE; return true;
    case 0xBA: base = 'u'; decoration = UI_GLYPH_ACUTE; return true;
    case 0xBB: base = 'u'; decoration = UI_GLYPH_CIRCUMFLEX; return true;
    case 0xBC: base = 'u'; decoration = UI_GLYPH_DIAERESIS; return true;
    default: return false;
  }
}

String sanitizeDisplayText(const String& input, bool keepLineBreaks) {
  String output = "";
  output.reserve(input.length());

  for (size_t i = 0; i < input.length(); i++) {
    const uint8_t c = (uint8_t)input[i];

    if (c == '\r') {
      continue;
    }

    if (c == '\n') {
      output += keepLineBreaks ? '\n' : ' ';
      continue;
    }

    if (c == '\t') {
      output += ' ';
      continue;
    }

    if (c < 0x80) {
      if (isprint(c) || c == ' ') {
        output += (char)c;
      }
      continue;
    }

    if (c == 0xC3 && (i + 1) < input.length()) {
      char base = '\0';
      UiGlyphDecoration decoration = UI_GLYPH_NONE;
      if (resolveLatin1Letter((uint8_t)input[i + 1], base, decoration)) {
        output += (char)c;
        output += input[i + 1];
        i++;
        continue;
      }
    }

    if (c == 0xC2 && (i + 1) < input.length()) {
      const uint8_t next = (uint8_t)input[i + 1];
      if (next == 0xBF || next == 0xA1 || next == 0xB7) {
        output += (char)c;
        output += input[i + 1];
        i++;
        continue;
      }
      if (next == 0xAC) {
        output += ' ';
        i++;
        continue;
      }
    }

    if (c == 0xE2 && (i + 2) < input.length()) {
      const uint8_t next1 = (uint8_t)input[i + 1];
      const uint8_t next2 = (uint8_t)input[i + 2];
      if (next1 == 0x80) {
        switch (next2) {
          case 0x93:
          case 0x94:
          case 0xA2:
            output += '-';
            i += 2;
            continue;
          case 0x98:
          case 0x99:
            output += '\'';
            i += 2;
            continue;
          case 0x9C:
          case 0x9D:
            output += '"';
            i += 2;
            continue;
          case 0xA6:
            output += "...";
            i += 2;
            continue;
          default:
            break;
        }
      }
    }

    output += '?';
  }

  output.replace("  ", " ");
  return output;
}

String asciiTextForNativeFont(const String& input) {
  String output = "";
  output.reserve(input.length());

  for (size_t i = 0; i < input.length(); i++) {
    const uint8_t c = (uint8_t)input[i];
    if (c < 0x80) {
      output += (char)c;
      continue;
    }

    if (c == 0xC3 && (i + 1) < input.length()) {
      char base = '\0';
      UiGlyphDecoration decoration = UI_GLYPH_NONE;
      if (resolveLatin1Letter((uint8_t)input[i + 1], base, decoration)) {
        output += base;
      } else {
        output += '?';
      }
      i++;
      continue;
    }

    if (c == 0xC2 && (i + 1) < input.length()) {
      const uint8_t next = (uint8_t)input[++i];
      output += (next == 0xB7) ? '.' : ((next == 0xBF) ? '?' : ((next == 0xA1) ? '!' : '?'));
      continue;
    }

    if (c == 0xE2 && (i + 2) < input.length()) {
      const uint8_t next1 = (uint8_t)input[++i];
      const uint8_t next2 = (uint8_t)input[++i];
      if (next1 == 0x80 && next2 == 0xA6) {
        output += "...";
      } else if (next1 == 0x80 && (next2 == 0x93 || next2 == 0x94 || next2 == 0xA2)) {
        output += '-';
      } else if (next1 == 0x80 && (next2 == 0x98 || next2 == 0x99)) {
        output += '\'';
      } else {
        output += '?';
      }
      continue;
    }

    output += '?';
  }

  return output;
}

void drawUiTextPixel(int x, int y) {
  gfx->fillRect(x, y, uiNativeTextSize, uiNativeTextSize, uiNativeTextColor);
}

void drawUiGlyphDecoration(int x, int y, UiGlyphDecoration decoration) {
  const int scale = uiNativeTextSize;

  switch (decoration) {
    case UI_GLYPH_ACUTE:
      drawUiTextPixel(x + (4 * scale), y);
      drawUiTextPixel(x + (3 * scale), y + scale);
      break;
    case UI_GLYPH_GRAVE:
      drawUiTextPixel(x + (2 * scale), y);
      drawUiTextPixel(x + (3 * scale), y + scale);
      break;
    case UI_GLYPH_CIRCUMFLEX:
      drawUiTextPixel(x + (2 * scale), y);
      drawUiTextPixel(x + scale, y + scale);
      drawUiTextPixel(x + (3 * scale), y + scale);
      break;
    case UI_GLYPH_DIAERESIS:
      drawUiTextPixel(x + scale, y);
      drawUiTextPixel(x + (4 * scale), y);
      break;
    case UI_GLYPH_TILDE:
      drawUiTextPixel(x + scale, y + scale);
      drawUiTextPixel(x + (2 * scale), y);
      drawUiTextPixel(x + (3 * scale), y);
      drawUiTextPixel(x + (4 * scale), y + scale);
      break;
    case UI_GLYPH_CEDILLA:
      drawUiTextPixel(x + (2 * scale), y + (7 * scale));
      drawUiTextPixel(x + (3 * scale), y + (8 * scale));
      break;
    case UI_GLYPH_NONE:
      break;
  }
}

void writeUiBitmapGlyph(const uint8_t rows[7]) {
  const int x = gfx->getCursorX();
  const int y = gfx->getCursorY();
  const int scale = uiNativeTextSize;

  // A space advances by the exact width of the native fixed-width font.
  gfx->write((uint8_t)' ');
  for (int row = 0; row < 7; row++) {
    for (int column = 0; column < 5; column++) {
      if ((rows[row] & (1 << (4 - column))) != 0) {
        drawUiTextPixel(x + (column * scale), y + (row * scale));
      }
    }
  }
}

void printUiText(const String& text) {
  const String safeText = sanitizeDisplayText(text, true);

  for (size_t i = 0; i < safeText.length(); i++) {
    const uint8_t value = (uint8_t)safeText[i];
    if (value < 0x80) {
      gfx->write(value);
      continue;
    }

    if (value == 0xC3 && (i + 1) < safeText.length()) {
      char base = '\0';
      UiGlyphDecoration decoration = UI_GLYPH_NONE;
      if (resolveLatin1Letter((uint8_t)safeText[i + 1], base, decoration)) {
        const int x = gfx->getCursorX();
        const int y = gfx->getCursorY();
        gfx->write((uint8_t)base);
        drawUiGlyphDecoration(x, y, decoration);
        i++;
        continue;
      }
    }

    if (value == 0xC2 && (i + 1) < safeText.length()) {
      const uint8_t next = (uint8_t)safeText[i + 1];
      if (next == 0xBF) {
        // 180-degree rotation of the native 5x7 '?' glyph, used for Spanish '\xC2\xBF'.
        const uint8_t invertedQuestion[7] = {0x04, 0x00, 0x04, 0x0C, 0x10, 0x11, 0x0E};
        writeUiBitmapGlyph(invertedQuestion);
        i++;
        continue;
      }
      if (next == 0xA1) {
        const uint8_t invertedExclamation[7] = {0x04, 0x00, 0x04, 0x04, 0x04, 0x04, 0x04};
        writeUiBitmapGlyph(invertedExclamation);
        i++;
        continue;
      }
      if (next == 0xB7) {
        const uint8_t middleDot[7] = {0x00, 0x00, 0x00, 0x04, 0x00, 0x00, 0x00};
        writeUiBitmapGlyph(middleDot);
        i++;
        continue;
      }
    }

    gfx->write((uint8_t)'?');
  }
}

String formatReminderScheduleText(const String& rawValue) {
  String value = rawValue;
  value.trim();
  if (value.length() == 0) {
    return "";
  }

  if (value.length() >= 16 && value.charAt(4) == '-' && value.charAt(7) == '-') {
    const String year = value.substring(0, 4);
    const String month = value.substring(5, 7);
    const String day = value.substring(8, 10);

    int timeStart = value.indexOf('T');
    if (timeStart < 0) {
      timeStart = value.indexOf(' ');
    }

    if (timeStart >= 0 && (timeStart + 6) <= value.length()) {
      const String hour = value.substring(timeStart + 1, timeStart + 3);
      const String minute = value.substring(timeStart + 4, timeStart + 6);
      return day + "-" + month + "-" + year + " " + hour + ":" + minute;
    }

    return day + "-" + month + "-" + year;
  }

  return sanitizeDisplayText(value, false);
}

int utf8VisibleLength(const String& value) {
  int length = 0;
  for (size_t i = 0; i < value.length(); i++) {
    const uint8_t c = (uint8_t)value[i];
    if ((c & 0xC0) != 0x80) {
      length++;
    }
  }
  return length;
}

int utf8SafePrefixLength(const String& value, int maxChars) {
  if (maxChars <= 0) {
    return 0;
  }

  int visibleChars = 0;
  int index = 0;
  while (index < (int)value.length() && visibleChars < maxChars) {
    const uint8_t c = (uint8_t)value[index];
    int step = 1;
    if ((c & 0xE0) == 0xC0) {
      step = 2;
    } else if ((c & 0xF0) == 0xE0) {
      step = 3;
    } else if ((c & 0xF8) == 0xF0) {
      step = 4;
    }

    if ((index + step) > (int)value.length()) {
      break;
    }

    index += step;
    visibleChars++;
  }

  return index;
}

void drawBatteryIndicator() {
  if (gfx == nullptr) {
    return;
  }

  useDefaultTextStyle();

  useDefaultTextStyle();
  const int x = (gfx->width() - BATTERY_WIDGET_WIDTH) / 2;
  const int y = BATTERY_WIDGET_MARGIN;

  const uint16_t widgetColor = uiColorPanel();
  gfx->fillRoundRect(x, y, BATTERY_WIDGET_WIDTH, BATTERY_WIDGET_HEIGHT, 12, widgetColor);
  gfx->drawRoundRect(x, y, BATTERY_WIDGET_WIDTH, BATTERY_WIDGET_HEIGHT, 12, widgetColor);

  // No internal battery (powered over USB): say so instead of an unexplained "--%".
  String batteryLabel = batteryUsbPresent ? "USB" : "--%";
  if (batteryPercent >= 0) {
    batteryLabel = String(batteryPercent) + "%";
  }
  if (batteryCharging) {
    batteryLabel += "+";
  }

  uint16_t color = RGB565_WHITE;
  if (batteryPercent >= 0) {
    if (batteryPercent <= 20) {
      color = RGB565_RED;
    } else if (batteryPercent <= 50) {
      color = RGB565_YELLOW;
    } else {
      color = RGB565_GREEN;
    }
  } else if (batteryUsbPresent) {
    color = uiColorMutedText();
  }

  const uint16_t outlineColor = uiColorMutedText();
  const int iconX = x + 4;
  const int iconY = y + 5;
  const int iconW = 32;
  const int iconH = 14;
  const int capW = 4;
  const int capH = 8;
  const int innerPadding = 2;

  gfx->drawRoundRect(iconX, iconY, iconW, iconH, 3, outlineColor);
  gfx->fillRoundRect(iconX + iconW, iconY + ((iconH - capH) / 2), capW, capH, 2, outlineColor);

  int fillLevel = 0;
  if (batteryPercent >= 0) {
    fillLevel = map(constrain(batteryPercent, 0, 100), 0, 100, 0, iconW - (innerPadding * 2));
  } else if (batteryUsbPresent) {
    fillLevel = (iconW - (innerPadding * 2)) / 3;
  }

  if (fillLevel > 0) {
    gfx->fillRoundRect(iconX + innerPadding, iconY + innerPadding, fillLevel, iconH - (innerPadding * 2), 2, color);
  }

  if (batteryCharging) {
    gfx->setTextSize(1);
    gfx->setTextColor(uiColorAccentBlue());
    gfx->setCursor(iconX + 11, iconY + 10);
    gfx->print("+");
  }

  gfx->setTextSize(2);
  gfx->setTextColor(color);

  int16_t x1, y1;
  uint16_t w, h;
  gfx->getTextBounds(batteryLabel, 0, 0, &x1, &y1, &w, &h);

  const int textX = iconX + iconW + capW + 8;
  const int textY = y + 5;  // text is 14 px tall: centered in the 24 px pill

  gfx->setCursor(textX, textY);
  gfx->print(batteryLabel);
}

void drawCenteredLine(const String& text, int centerY, uint16_t color, int textSize) {
  gfx->setFont((const GFXfont *)nullptr);
  gfx->setTextSize(textSize);
  gfx->setTextColor(color);
  gfx->setTextWrap(false);
  uiNativeTextSize = textSize;
  uiNativeTextColor = color;

  int16_t x1, y1;
  uint16_t w, h;
  const String measurementText = asciiTextForNativeFont(text);
  gfx->getTextBounds(measurementText, 0, 0, &x1, &y1, &w, &h);

  int x = (gfx->width() - w) / 2;
  if (x < 28) {
    x = 28;
  }

  gfx->setCursor(x, centerY);
  printUiText(text);
}



void useDefaultTextStyle() {
  gfx->setFont((const GFXfont *)nullptr);
  gfx->setTextSize(1);
  gfx->setTextWrap(false);
  gfx->setTextColor(RGB565_WHITE);
  uiNativeTextSize = 1;
  uiNativeTextColor = RGB565_WHITE;
}

void useUiTextStyle(uint16_t color, int32_t bgColor) {
  gfx->setFont((const GFXfont *)nullptr);
  gfx->setTextSize(2);
  gfx->setTextWrap(false);
  if (bgColor >= 0) {
    gfx->setTextColor(color, (uint16_t)bgColor);
  } else {
    gfx->setTextColor(color);
  }
  uiNativeTextSize = 2;
  uiNativeTextColor = color;
}

void useChatTextStyle(uint16_t color, int32_t bgColor) {
  useUiTextStyle(color, bgColor);
  gfx->setTextSize(CHAT_TEXT_SIZE);
  uiNativeTextSize = CHAT_TEXT_SIZE;
}

void useSizedTextStyle(uint16_t color, int32_t bgColor, int size) {
  useUiTextStyle(color, bgColor);
  gfx->setTextSize(size);
  uiNativeTextSize = size;
}

int splitTextIntoLines(const String& msg, String lines[], int maxLines, int maxCharsPerLine) {
  int lineCount = 0;
  String current = "";
  String word = "";

  for (size_t i = 0; i < msg.length();) {
    const uint8_t c = (uint8_t)msg[i];

    if (c == ' ' || c == '\n') {
      while (utf8VisibleLength(word) > maxCharsPerLine && lineCount < maxLines) {
        if (current.length() > 0) {
          lines[lineCount++] = current;
          current = "";
          if (lineCount >= maxLines) {
            return lineCount;
          }
        }
        const int prefixLength = utf8SafePrefixLength(word, maxCharsPerLine);
        lines[lineCount++] = word.substring(0, prefixLength);
        word.remove(0, prefixLength);
      }

      if (current.length() == 0) {
        current = word;
      } else if ((utf8VisibleLength(current) + 1 + utf8VisibleLength(word)) <= maxCharsPerLine) {
        current += " " + word;
      } else {
        if (lineCount < maxLines) {
          lines[lineCount++] = current;
        }
        current = word;
      }
      word = "";

      if (c == '\n') {
        if (current.length() > 0 && lineCount < maxLines) {
          lines[lineCount++] = current;
          current = "";
        }
      }
      i++;
    } else {
      int characterLength = 1;
      if ((c & 0xE0) == 0xC0) {
        characterLength = 2;
      } else if ((c & 0xF0) == 0xE0) {
        characterLength = 3;
      } else if ((c & 0xF8) == 0xF0) {
        characterLength = 4;
      }

      if ((i + characterLength) > msg.length()) {
        characterLength = 1;
      }
      word += msg.substring(i, i + characterLength);
      i += characterLength;
    }
  }

  if (word.length() > 0) {
    while (word.length() > maxCharsPerLine && lineCount < maxLines) {
      if (current.length() > 0) {
        lines[lineCount++] = current;
        current = "";
        if (lineCount >= maxLines) {
          return lineCount;
        }
      }
      lines[lineCount++] = word.substring(0, maxCharsPerLine);
      word.remove(0, maxCharsPerLine);
    }

    if (current.length() == 0) {
      current = word;
    } else if ((int)(current.length() + 1 + word.length()) <= maxCharsPerLine) {
      current += " " + word;
    } else {
      if (lineCount < maxLines) {
        lines[lineCount++] = current;
      }
      current = word;
    }
  }

  if (current.length() > 0 && lineCount < maxLines) {
    lines[lineCount++] = current;
  }

  return lineCount;
}

static uint16_t splashBlue() {
  return gfx->color565(LOGO_BACKGROUND_RGB[0], LOGO_BACKGROUND_RGB[1], LOGO_BACKGROUND_RGB[2]);
}

// The logo is stored as 4 levels between the brand blue and white. The AMOLED
// only takes drawing windows aligned to even coordinates, so it is sent in
// blocks of 6 rows (never single rows) starting at an even x and y.
static const int LOGO_CHUNK_ROWS = 6;
static_assert((LOGO_HEIGHT % LOGO_CHUNK_ROWS) == 0, "logo height must be a multiple of 6");
static_assert((LOGO_WIDTH % 2) == 0, "logo width must be even");

static void drawLogo(int x, int y) {
  uint16_t palette[4];
  for (int level = 0; level < 4; level++) {
    palette[level] = gfx->color565(
      LOGO_BACKGROUND_RGB[0] + (((255 - LOGO_BACKGROUND_RGB[0]) * level) / 3),
      LOGO_BACKGROUND_RGB[1] + (((255 - LOGO_BACKGROUND_RGB[1]) * level) / 3),
      LOGO_BACKGROUND_RGB[2] + (((255 - LOGO_BACKGROUND_RGB[2]) * level) / 3)
    );
  }

  const int evenX = x & ~1;
  const int evenY = y & ~1;
  const uint8_t *cursor = LOGO_RLE;  // run-length coded: level (2 bits) + length - 1 (6 bits)
  uint16_t chunk[LOGO_WIDTH * LOGO_CHUNK_ROWS];
  for (int top = 0; top < LOGO_HEIGHT; top += LOGO_CHUNK_ROWS) {
    for (int row = 0; row < LOGO_CHUNK_ROWS; row++) {
      int column = 0;
      while (column < LOGO_WIDTH) {
        const uint8_t code = pgm_read_byte(cursor++);
        const uint16_t color = palette[code >> 6];
        int run = (code & 0x3F) + 1;
        while (run-- > 0 && column < LOGO_WIDTH) {
          chunk[(row * LOGO_WIDTH) + column] = color;
          column++;
        }
      }
    }
    gfx->draw16bitRGBBitmap(evenX, evenY + top, chunk, LOGO_WIDTH, LOGO_CHUNK_ROWS);
  }
}

static const int SPLASH_LOGO_Y = 36;  // even: see drawLogo
static const int SPLASH_BAR_Y = 392;

static void drawSplashBar(int percent, uint16_t color) {
  const int x = (gfx->width() - LOGO_WIDTH) / 2;
  gfx->fillRect(x, SPLASH_BAR_Y, LOGO_WIDTH, 10, gfx->color565(0, 38, 70));
  gfx->fillRect(x, SPLASH_BAR_Y, (LOGO_WIDTH * percent) / 100, 10, color);
}

// Brand splash: the company logo, a progress bar under it and the status.
static void drawSplashScreen(const String& status, uint16_t statusColor, int percent, uint16_t barColor) {
  gfx->fillScreen(splashBlue());
  drawLogo((gfx->width() - LOGO_WIDTH) / 2, SPLASH_LOGO_Y);
  drawSplashBar(percent, barColor);

  useSizedTextStyle(statusColor, splashBlue(), 2);
  gfx->setCursor((gfx->width() - (utf8VisibleLength(status) * 12)) / 2, SPLASH_BAR_Y + 26);
  printUiText(status);
}

void showMessage(const String& msg, uint16_t color, int textSize) {
  if (msg == "Iniciando") {
    drawSplashScreen("Iniciando", RGB565_WHITE, 0, RGB565_WHITE);
    for (int percent = 5; percent <= 100; percent += 5) {
      drawSplashBar(percent, RGB565_WHITE);
      delay(60);  // ~1.2 s so the logo can be seen; the firmware adds 1 s more
    }
    return;
  }
  if (msg == "Conectando WiFi") {
    drawSplashScreen("Conectando WiFi", RGB565_WHITE, 55, RGB565_WHITE);
    return;
  }
  if (msg == "WiFi OK") {
    drawSplashScreen("WiFi OK", RGB565_WHITE, 100, RGB565_WHITE);
    return;
  }
  if (msg == "Error WiFi") {
    drawSplashScreen("Error WiFi", RGB565_YELLOW, 55, RGB565_YELLOW);
    return;
  }

  gfx->fillScreen(RGB565_BLACK);

  const int maxLines = 6;
  String lines[maxLines];
  const int maxCharsPerLine = (textSize >= 3) ? 12 : 18;
  const String safeMessage = sanitizeDisplayText(msg, true);
  const int lineCount = splitTextIntoLines(safeMessage, lines, maxLines, maxCharsPerLine);
  const int lineHeight = 22 * textSize;
  const int totalHeight = lineCount * lineHeight;
  int startY = (gfx->height() - totalHeight) / 2;

  if (startY < 50) {
    startY = 50;
  }

  for (int i = 0; i < lineCount; i++) {
    const int y = startY + i * lineHeight;
    drawCenteredLine(lines[i], y, color, textSize);
  }

  drawBatteryIndicator();
}

void addChatMessage(const String& text, bool fromUser) {
  String message = sanitizeDisplayText(text, true);
  message.trim();
  if (message.length() == 0) {
    return;
  }

  if (chatHistoryCount >= CHAT_HISTORY_MAX) {
    for (int i = 1; i < CHAT_HISTORY_MAX; i++) {
      chatHistory[i - 1] = chatHistory[i];
    }
    chatHistoryCount = CHAT_HISTORY_MAX - 1;
  }

  chatHistory[chatHistoryCount].text = message;
  chatHistory[chatHistoryCount].fromUser = fromUser;
  chatHistoryCount++;
  chatScrollOffset = 0;
  markChatActivity();
  saveChatHistory();
}

String encodeChatText(const String& value) {
  String encoded = "";
  encoded.reserve(value.length() + 8);

  for (size_t i = 0; i < value.length(); i++) {
    const char c = value[i];
    if (c == '\\') {
      encoded += "\\\\";
    } else if (c == '\n') {
      encoded += "\\n";
    } else if (c == '\r') {
      encoded += "\\r";
    } else if (c == '\t') {
      encoded += "\\t";
    } else {
      encoded += c;
    }
  }

  return encoded;
}

String decodeChatText(const String& value) {
  String decoded = "";
  decoded.reserve(value.length());

  for (size_t i = 0; i < value.length(); i++) {
    const char c = value[i];
    if (c == '\\' && (i + 1) < value.length()) {
      const char next = value[i + 1];
      if (next == 'n') {
        decoded += '\n';
        i++;
        continue;
      }
      if (next == 'r') {
        decoded += '\r';
        i++;
        continue;
      }
      if (next == 't') {
        decoded += '\t';
        i++;
        continue;
      }
      if (next == '\\') {
        decoded += '\\';
        i++;
        continue;
      }
    }
    decoded += c;
  }

  return decoded;
}

void saveChatHistory() {
  String serialized = "";

  for (int i = 0; i < chatHistoryCount; i++) {
    serialized += (chatHistory[i].fromUser ? 'U' : 'A');
    serialized += '\t';
    serialized += encodeChatText(chatHistory[i].text);
    serialized += '\n';
  }

  preferences.begin(CHAT_PREF_NAMESPACE, false);
  preferences.putString(CHAT_PREF_KEY, serialized);
  preferences.end();
}

void loadChatHistory() {
  chatHistoryCount = 0;
  chatScrollOffset = 0;

  preferences.begin(CHAT_PREF_NAMESPACE, true);
  String serialized = preferences.getString(CHAT_PREF_KEY, "");
  preferences.end();

  if (serialized.length() == 0) {
    return;
  }

  int start = 0;
  while (start < serialized.length() && chatHistoryCount < CHAT_HISTORY_MAX) {
    int end = serialized.indexOf('\n', start);
    if (end < 0) {
      end = serialized.length();
    }

    String line = serialized.substring(start, end);
    if (line.length() >= 3 && line[1] == '\t') {
      chatHistory[chatHistoryCount].fromUser = (line[0] == 'U');
      chatHistory[chatHistoryCount].text = decodeChatText(line.substring(2));
      chatHistoryCount++;
    }

    start = end + 1;
  }
}

void clearChatHistory() {
  chatHistoryCount = 0;
  chatScrollOffset = 0;

  preferences.begin(CHAT_PREF_NAMESPACE, false);
  preferences.remove(CHAT_PREF_KEY);
  preferences.end();

  USBSerial.println("Historial de chat eliminado");
  setStatusMessage("Historial eliminado", RGB565_GREEN);
}

int chatMaxCharsPerLine() {
  const int characterWidth = 6 * CHAT_TEXT_SIZE;
  const int maxBubbleWidth = (gfx->width() * 82) / 100;
  const int contentWidth = max(1, maxBubbleWidth - (CHAT_BUBBLE_TEXT_PADDING_X * 2));
  const int widthLimitedCharacters = max(1, contentWidth / characterWidth);
  return min(CHAT_BUBBLE_MAX_CHARS, widthLimitedCharacters);
}

int chatBubbleHeightForMessage(int messageIndex) {
  if (messageIndex < 0 || messageIndex >= chatHistoryCount) {
    return 0;
  }

  String lines[CHAT_SPLIT_MAX_LINES];
  const int lineCount = splitTextIntoLines(chatHistory[messageIndex].text, lines, CHAT_SPLIT_MAX_LINES, chatMaxCharsPerLine());
  if (lineCount <= 0) {
    return 0;
  }

  return (lineCount * CHAT_LINE_HEIGHT) + CHAT_BUBBLE_PADDING_Y;
}

int chatBubbleWidthForLines(const String lines[], int lineCount) {
  int longestLine = 0;
  for (int index = 0; index < lineCount; index++) {
    longestLine = max(longestLine, utf8VisibleLength(lines[index]));
  }

  const int contentWidth = longestLine * 6 * CHAT_TEXT_SIZE;
  const int maxBubbleWidth = (gfx->width() * 82) / 100;
  const int minBubbleWidth = min(150, maxBubbleWidth);
  const int paddedWidth = contentWidth + (CHAT_BUBBLE_TEXT_PADDING_X * 2);
  return constrain(paddedWidth, minBubbleWidth, maxBubbleWidth);
}

void fillChatBubbleClipped(
  int bubbleX,
  int bubbleY,
  int bubbleWidth,
  int bubbleBottom,
  int visibleTop,
  int visibleBottom,
  int cornerRadius,
  uint16_t color
) {
  const bool topVisible = (bubbleY >= visibleTop);
  const bool bottomVisible = (bubbleBottom <= visibleBottom);
  const int visibleHeight = visibleBottom - visibleTop;

  if (visibleHeight <= cornerRadius * 2) {
    const int visibleRadius = min(cornerRadius, visibleHeight / 2);
    gfx->fillRoundRect(bubbleX, visibleTop, bubbleWidth, visibleHeight, visibleRadius, color);
    return;
  }

  if (topVisible && bottomVisible) {
    gfx->fillRoundRect(bubbleX, bubbleY, bubbleWidth, bubbleBottom - bubbleY, cornerRadius, color);
    return;
  }

  if (!topVisible && !bottomVisible) {
    gfx->fillRect(bubbleX, visibleTop, bubbleWidth, visibleBottom - visibleTop, color);
    return;
  }

  if (bottomVisible) {
    const int roundedBottomTop = bubbleBottom - (cornerRadius * 2);
    const int bodyBottom = bubbleBottom - cornerRadius;
    if (bodyBottom > visibleTop) {
      gfx->fillRect(bubbleX, visibleTop, bubbleWidth, bodyBottom - visibleTop, color);
    }
    gfx->fillRoundRect(bubbleX, roundedBottomTop, bubbleWidth, cornerRadius * 2, cornerRadius, color);
    return;
  }

  const int bodyTop = bubbleY + cornerRadius;
  gfx->fillRoundRect(bubbleX, bubbleY, bubbleWidth, cornerRadius * 2, cornerRadius, color);
  if (visibleBottom > bodyTop) {
    gfx->fillRect(bubbleX, bodyTop, bubbleWidth, visibleBottom - bodyTop, color);
  }
}

int totalChatContentHeight() {
  int totalHeight = 0;
  for (int index = 0; index < chatHistoryCount; index++) {
    const int bubbleHeight = chatBubbleHeightForMessage(index);
    if (bubbleHeight <= 0) {
      continue;
    }

    if (totalHeight > 0) {
      totalHeight += 12;
    }
    totalHeight += bubbleHeight;
  }
  return totalHeight;
}

void clampChatScrollOffset() {
  const int visibleHeight = (gfx->height() - CHAT_AREA_BOTTOM_MARGIN) - CHAT_AREA_TOP;
  const int maxOffset = max(0, totalChatContentHeight() - visibleHeight);
  if (chatScrollOffset < 0) {
    chatScrollOffset = 0;
  } else if (chatScrollOffset > maxOffset) {
    chatScrollOffset = maxOffset;
  }
}

void scrollChatHistoryPage() {
  scrollChatBy(CHAT_SCROLL_STEP_PX);
}

void scrollChatBy(int delta) {
  if (chatHistoryCount <= 0) {
    setStatusMessage("No hay historial", RGB565_YELLOW);
    return;
  }

  // Swiping up past the newest message leaves the chat for the menu, but only
  // on the second swipe (so browsing the history never exits by accident).
  // The history is kept: any swipe from the menu opens it again.
  static uint32_t lastExitHintMs = 0;
  if (!homeScreenWanted() && delta < 0 && chatScrollOffset == 0) {
    if (lastExitHintMs != 0 && (millis() - lastExitHintMs) < 4000) {
      lastExitHintMs = 0;
      chatRecentlyActive = false;
      showIdlePrompt();
    } else {
      lastExitHintMs = millis();
      markChatActivity();
      setStatusMessage("Arriba otra vez: men\xC3\xBA", RGB565_WHITE);
    }
    return;
  }
  lastExitHintMs = 0;
  markChatActivity();

  const int previousOffset = chatScrollOffset;
  chatScrollOffset += delta;
  clampChatScrollOffset();

  if (chatScrollOffset == previousOffset) {
    if (chatScrollOffset == 0) {
      setStatusMessage("Chat actual", RGB565_GREEN);
    } else {
      setStatusMessage("Fin historial", RGB565_YELLOW);
    }
    return;
  }

  if (chatScrollOffset == 0) {
    setStatusMessage("Chat actual", RGB565_GREEN);
  } else if (delta > 0) {
    setStatusMessage("Historial anterior", RGB565_CYAN);
  } else {
    setStatusMessage("Historial reciente", RGB565_CYAN);
  }
}

void drawStatusBar() {
  String status = singleLineStatus(statusText);
  uint16_t textColor = statusColor;
  if (status.length() == 0) {
    status = currentSpainTimeText();
    textColor = uiColorMutedText();
  } else if (textColor != RGB565_RED) {
    // Other callers pass yellow/green/cyan: map them to the brand blues (red = error).
    textColor = (textColor == RGB565_WHITE) ? uiColorInk() : uiColorMutedText();
  }
  const int barHeight = 30;
  const int y = gfx->height() - barHeight - 12;

  useUiTextStyle(textColor, uiColorHeader());

  int16_t x1, y1;
  uint16_t w, h;
  const String displayStatus = sanitizeDisplayText(status, false);
  gfx->getTextBounds(asciiTextForNativeFont(displayStatus), 0, 0, &x1, &y1, &w, &h);
  const int textX = (gfx->width() - w) / 2;
  const int textY = y + 19;

  gfx->setCursor(textX, textY);
  printUiText(displayStatus);
}

void drawReminderOverlay() {
  if (!reminderOverlay.visible || gfx == nullptr) {
    return;
  }

  // The alarm owns the whole screen: one flat colour, readable at arm's length.
  const int margin = 24;
  const uint16_t field = uiColorAccentBlue();
  const uint16_t ink = uiColorInk();
  const uint16_t footerFill = uiColorBackground();
  const int footerHeight = 78;
  const int maxTextLines = 5;
  const int maxCharsPerLine = 20;

  gfx->fillScreen(field);

  // "DD-MM-YYYY HH:MM" -> big time + small date.
  const String formatted = formatReminderScheduleText(reminderOverlay.scheduledAt);
  String datePart = formatted;
  String timePart = "";
  const int lastSpace = formatted.lastIndexOf(' ');
  if (lastSpace > 0 && (formatted.length() - lastSpace - 1) == 5) {
    datePart = formatted.substring(0, lastSpace);
    timePart = formatted.substring(lastSpace + 1);
  }

  useSizedTextStyle(ink, field, 2);
  gfx->setCursor(40, 40);
  printUiText("Recordatorio");

  int y = 64;
  if (timePart.length() > 0) {
    useSizedTextStyle(ink, field, 10);
    gfx->setCursor(margin, y);
    printUiText(timePart);
    y += 86;
  }
  if (datePart.length() > 0) {
    useSizedTextStyle(ink, field, 2);
    gfx->setCursor(margin, y);
    printUiText(singleLineStatus(datePart));
    y += 56;
  }

  String lines[maxTextLines];
  const int lineCount = splitTextIntoLines(reminderOverlay.text, lines, maxTextLines, maxCharsPerLine);
  useSizedTextStyle(ink, field, 3);
  for (int i = 0; i < lineCount; i++) {
    gfx->setCursor(margin, y + (i * CHAT_LINE_HEIGHT));
    printUiText(lines[i]);
  }

  const int footerY = gfx->height() - footerHeight;
  gfx->fillRect(0, footerY, gfx->width(), footerHeight, footerFill);
  useSizedTextStyle(ink, footerFill, 3);
  const String closeLabel = "PWR  cerrar";
  gfx->setCursor((gfx->width() - (utf8VisibleLength(closeLabel) * 18)) / 2, footerY + 28);
  printUiText(closeLabel);
}

static void drawRecordingTimer(int seconds) {
  const int rest = seconds % 60;
  const String text = String(seconds / 60) + ":" + (rest < 10 ? "0" : "") + String(rest);
  useSizedTextStyle(uiColorAccentBlue(), uiColorBackground(), 8);
  gfx->setCursor(24, 150);
  printUiText(text);
}

// Live voice level: 15 bars, newest on the right, fed from the audio chunk the
// firmware just read (read-only: watch_audio.cpp is not touched). All sizes and
// positions are even, as the AMOLED requires.
static const int VOICE_BARS = 15;
static const int VOICE_X = 26;
static const int VOICE_Y = 240;
static const int VOICE_W = 16;
static const int VOICE_STEP = 24;
static const int VOICE_H = 120;
static const int VOICE_MAX_PX = 112;
static uint8_t voiceLevels[VOICE_BARS];
static uint16_t voiceRunningPeak = 0;
static uint32_t lastVoiceBarMs = 0;
static size_t lastVoicePcmBytes = 0;
static bool recordingMarkOn = true;

static void drawVoiceBar(int index) {
  const int height = 8 + voiceLevels[index];
  const int x = VOICE_X + (index * VOICE_STEP);
  gfx->fillRect(x, VOICE_Y, VOICE_W, VOICE_H - height, uiColorBackground());
  gfx->fillRect(x, VOICE_Y + VOICE_H - height, VOICE_W, height, uiColorAccentBlue());
}

static void drawVoiceBars() {
  for (int i = 0; i < VOICE_BARS; i++) {
    drawVoiceBar(i);
  }
}

static void resetVoiceBars() {
  for (int i = 0; i < VOICE_BARS; i++) {
    voiceLevels[i] = 0;
  }
  voiceRunningPeak = 0;
  lastVoiceBarMs = millis();
  lastVoicePcmBytes = recordedPcmBytes;
  recordingMarkOn = true;
}

// Loudest sample of the chunk the audio code read last (16-bit little endian).
static uint16_t lastChunkPeak() {
  uint16_t peak = 0;
  const size_t samples = AUDIO_CHUNK_BYTES / 2;
  for (size_t i = 0; i < samples; i++) {
    const int16_t sample = (int16_t)(audioScratch[2 * i] | (audioScratch[(2 * i) + 1] << 8));
    const uint16_t magnitude = (uint16_t)(sample < 0 ? -(int32_t)sample : sample);
    if (magnitude > peak) {
      peak = magnitude;
    }
  }
  return peak;
}

static void updateVoiceBars() {
  // A chunk is only 8 ms: gather ~100 ms of peaks per bar so they do not jitter.
  if (recordedPcmBytes != lastVoicePcmBytes) {
    lastVoicePcmBytes = recordedPcmBytes;
    const uint16_t peak = lastChunkPeak();
    if (peak > voiceRunningPeak) {
      voiceRunningPeak = peak;
    }
  }
  if ((millis() - lastVoiceBarMs) < 100) {
    return;
  }
  lastVoiceBarMs = millis();

  float level = sqrtf((float)voiceRunningPeak / 16384.0f);
  if (level > 1.0f) {
    level = 1.0f;
  }
  for (int i = 0; i < VOICE_BARS - 1; i++) {
    voiceLevels[i] = voiceLevels[i + 1];
  }
  voiceLevels[VOICE_BARS - 1] = (uint8_t)(((int)(level * VOICE_MAX_PX)) & ~1);
  voiceRunningPeak = 0;
  drawVoiceBars();
}

static void blinkRecordingMark() {
  const bool on = ((millis() / 500) % 2) == 0;
  if (on != recordingMarkOn) {
    recordingMarkOn = on;
    gfx->fillRect(24, 76, 20, 20, on ? uiColorAccentBlue() : uiColorBackground());
  }
}

// "Pensando": the word and a 5-bar wave, centered as a block on the screen. All
// positions and sizes are even (the AMOLED only takes aligned drawing windows).
static const int THINK_TITLE_Y = 180;
static const int THINK_BARS = 5;
static const int THINK_BAR_W = 20;
static const int THINK_BAR_STEP = 36;
static const int THINK_BARS_Y = 242;
static const int THINK_BARS_H = 80;
static const int THINK_MIN_PX = 16;
static const uint32_t THINK_FRAME_MS = 90;

static void drawThinkingTitle() {
  const String title = "Pensando";
  useSizedTextStyle(uiColorInk(), uiColorBackground(), 4);
  gfx->setCursor(((gfx->width() - (utf8VisibleLength(title) * 24)) / 2) & ~1, THINK_TITLE_Y);
  printUiText(title);
}

// Each bar follows the same sine with a delay, so the wave travels left to right.
static void drawThinkingWave(uint32_t nowMs) {
  const int blockWidth = ((THINK_BARS - 1) * THINK_BAR_STEP) + THINK_BAR_W;
  const int firstX = ((gfx->width() - blockWidth) / 2) & ~1;
  const float time = (float)nowMs / 1000.0f;
  for (int i = 0; i < THINK_BARS; i++) {
    const float wave = 0.5f + (0.5f * sinf((time * 7.5f) - (i * 0.9f)));
    const int height = THINK_MIN_PX + (2 * (int)((THINK_BARS_H - THINK_MIN_PX) * wave / 2.0f));
    const int x = firstX + (i * THINK_BAR_STEP);
    gfx->fillRect(x, THINK_BARS_Y, THINK_BAR_W, THINK_BARS_H - height, uiColorBackground());
    gfx->fillRect(x, THINK_BARS_Y + THINK_BARS_H - height, THINK_BAR_W, height, uiColorAccentBlue());
  }
}

// Cheap per-loop animations: only the small changed area is redrawn.
static void updateActivityAnimation() {
  if (appState == STATE_RECORDING) {
    const int seconds = (int)((millis() - recordingStartedMs) / 1000);
    if (seconds != lastRecordingSecondShown) {
      lastRecordingSecondShown = seconds;
      drawRecordingTimer(seconds);
    }
    blinkRecordingMark();
    updateVoiceBars();
    return;
  }
  lastRecordingSecondShown = -1;

  if (appState == STATE_UPLOADING) {
    const int frame = (int)(millis() / THINK_FRAME_MS);
    if (frame != lastThinkingPhaseShown) {
      lastThinkingPhaseShown = frame;
      drawThinkingWave(millis());
    }
    return;
  }
  lastThinkingPhaseShown = -1;

  if (chatRecentlyActive && chatHistoryCount > 0 && (millis() - lastChatActivityMs) >= HOME_IDLE_MS) {
    chatRecentlyActive = false;
    renderChatScreen();
  }
}

void updateIdleClockDisplay() {
  if (!screenLocked && !reminderOverlay.visible && uiMode == UI_MODE_CHAT) {
    updateActivityAnimation();
  }

  if (screenLocked || appState != STATE_IDLE || statusText.length() > 0) {
    return;
  }

  const time_t now = time(nullptr);
  if (now < 1700000000) {
    return;
  }

  struct tm timeInfo;
  localtime_r(&now, &timeInfo);
  if (timeInfo.tm_min == lastRenderedClockMinute) {
    return;
  }

  lastRenderedClockMinute = timeInfo.tm_min;
  renderChatScreen();
}

void drawChatMessages() {
  const int viewportTop = CHAT_AREA_TOP;
  const int viewportBottom = gfx->height() - CHAT_AREA_BOTTOM_MARGIN;
  const int maxCharsPerLine = chatMaxCharsPerLine();
  int cursorBottom = viewportBottom + chatScrollOffset;

  for (int index = chatHistoryCount - 1; index >= 0; index--) {
    String lines[CHAT_SPLIT_MAX_LINES];
    const int lineCount = splitTextIntoLines(chatHistory[index].text, lines, CHAT_SPLIT_MAX_LINES, maxCharsPerLine);
    if (lineCount <= 0) {
      continue;
    }

    const int bubbleWidth = chatBubbleWidthForLines(lines, lineCount);
    const bool fromUser = chatHistory[index].fromUser;
    const int bubbleX = fromUser
      ? gfx->width() - CHAT_BUBBLE_SIDE_MARGIN - bubbleWidth
      : CHAT_BUBBLE_SIDE_MARGIN;
    const int bubbleHeight = (lineCount * CHAT_LINE_HEIGHT) + CHAT_BUBBLE_PADDING_Y;
    const int bubbleY = cursorBottom - bubbleHeight;
    const int bubbleBottom = cursorBottom;

    if (bubbleBottom < viewportTop) {
      break;
    }

    if (bubbleY > viewportBottom) {
      cursorBottom = bubbleY - 12;
      continue;
    }

    const int visibleTop = max(bubbleY, viewportTop);
    const int visibleBottom = min(bubbleBottom, viewportBottom);

    const uint16_t bubbleColor = fromUser ? uiColorUserBubble() : uiColorReplyBubble();
    // A 2 px radius avoids the visibly stepped rings that large rounded
    // rectangles produce on this display, while keeping the bubble softened.
    const int cornerRadius = 2;

    fillChatBubbleClipped(
      bubbleX,
      bubbleY,
      bubbleWidth,
      bubbleBottom,
      visibleTop,
      visibleBottom,
      cornerRadius,
      bubbleColor
    );
    useChatTextStyle(fromUser ? uiColorOnInk() : uiColorInk(), bubbleColor);

    for (int lineIndex = 0; lineIndex < lineCount; lineIndex++) {
      const int textX = bubbleX + CHAT_BUBBLE_TEXT_PADDING_X;
      const int textY = bubbleY + 20 + (lineIndex * CHAT_LINE_HEIGHT);
      const int textBottom = textY + (8 * CHAT_TEXT_SIZE);
      if (textY >= viewportTop && textBottom <= viewportBottom) {
        gfx->setCursor(textX, textY);
        printUiText(lines[lineIndex]);
      }
    }

    cursorBottom = bubbleY - 12;
  }
}

// Full-screen state while the watch records or thinks: the state is the
// biggest text on screen, and the physical buttons that apply are listed.
void drawActivityScreen(const String& title, const String& hintPrimary, const String& hintSecondary, bool showMark) {
  const int margin = 24;
  gfx->fillScreen(uiColorBackground());

  int titleX = margin;
  if (showMark) {
    gfx->fillRect(margin, 76, 20, 20, uiColorAccentBlue());
    titleX = margin + 32;
  }
  useSizedTextStyle(uiColorInk(), uiColorBackground(), 3);
  gfx->setCursor(titleX, 74);
  printUiText(title);

  if (hintPrimary.length() > 0) {
    useSizedTextStyle(uiColorInk(), uiColorBackground(), 2);
    gfx->setCursor(36, gfx->height() - 100);
    printUiText(hintPrimary);
  }
  if (hintSecondary.length() > 0) {
    useSizedTextStyle(uiColorMutedText(), uiColorBackground(), 2);
    gfx->setCursor(36, gfx->height() - 70);
    printUiText(hintSecondary);
  }
}

static const char *const HOME_WEEKDAYS[7] = {"Dom", "Lun", "Mar", "Mie", "Jue", "Vie", "Sab"};
static const char *const HOME_MONTHS[12] = {"ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"};

// Home: big clock and the two things the assistant does, as voice prompts.
void drawHomeScreen() {
  const int margin = 24;
  const int tileWidth = gfx->width() - (margin * 2);
  gfx->fillScreen(uiColorBackground());

  const time_t now = time(nullptr);
  if (now >= 1700000000) {
    struct tm timeInfo;
    localtime_r(&now, &timeInfo);
    const String dateText = String(HOME_WEEKDAYS[timeInfo.tm_wday]) + " " + String(timeInfo.tm_mday) + " " + HOME_MONTHS[timeInfo.tm_mon];
    useSizedTextStyle(uiColorMutedText(), uiColorBackground(), 2);
    gfx->setCursor(40, 38);
    printUiText(dateText);
  }

  useSizedTextStyle(uiColorInk(), uiColorBackground(), 11);
  gfx->setCursor(margin, 74);
  printUiText(currentSpainTimeText());

  gfx->fillRoundRect(margin, 196, tileWidth, 112, 4, uiColorBrand());
  useSizedTextStyle(uiColorInk(), uiColorBrand(), 4);
  gfx->setCursor(margin + 22, 214);
  printUiText("Pedir pienso");
  useSizedTextStyle(uiColorInk(), uiColorBrand(), 2);
  gfx->setCursor(margin + 22, 266);
  printUiText("Di: pedir pienso");

  gfx->fillRoundRect(margin, 324, tileWidth, 96, 4, uiColorUserBubble());
  useSizedTextStyle(uiColorOnInk(), uiColorUserBubble(), 4);
  gfx->setCursor(margin + 22, 338);
  printUiText("Recordatorio");
  useSizedTextStyle(uiColorOnInk(), uiColorUserBubble(), 2);
  gfx->setCursor(margin + 22, 382);
  printUiText("Di: av\xC3\xADsame ma\xC3\xB1" "ana");
}

void drawHomeFooter() {
  const int margin = 40;
  const String hint = "BOOT \xC2\xB7 habla";
  const int y = gfx->height() - 50;
  useSizedTextStyle(uiColorMutedText(), uiColorBackground(), 2);
  gfx->setCursor(margin, y);
  printUiText("Vall Companys");
  gfx->setCursor(gfx->width() - margin - (utf8VisibleLength(hint) * 12), y);
  printUiText(hint);
}

void renderChatScreen() {
  if (screenLocked || uiMode != UI_MODE_CHAT) {
    return;
  }

  if (appState == STATE_RECORDING) {
    drawActivityScreen("Grabando", "BOOT  enviar", "PWR   cancelar", true);
    lastRecordingSecondShown = (int)((millis() - recordingStartedMs) / 1000);
    drawRecordingTimer(lastRecordingSecondShown);
    resetVoiceBars();
    drawVoiceBars();
    drawBatteryIndicator();
  } else if (appState == STATE_UPLOADING) {
    gfx->fillScreen(uiColorBackground());
    drawThinkingTitle();
    lastThinkingPhaseShown = (int)(millis() / THINK_FRAME_MS);
    drawThinkingWave(millis());
    drawBatteryIndicator();
  } else if (homeScreenWanted()) {
    drawHomeScreen();
    drawBatteryIndicator();
    if (statusText.length() > 0) {
      drawStatusBar();
    } else {
      drawHomeFooter();
    }
  } else {
    gfx->fillScreen(uiColorBackground());
    drawChatBackdrop();
    drawChatMessages();
    gfx->fillRect(0, 0, gfx->width(), CHAT_AREA_TOP, uiColorHeader());
    gfx->fillRect(0, gfx->height() - CHAT_AREA_BOTTOM_MARGIN, gfx->width(), CHAT_AREA_BOTTOM_MARGIN, uiColorHeader());
    drawBatteryIndicator();
    drawStatusBar();
  }
  drawReminderOverlay();
}

void setStatusMessage(const String& text, uint16_t color) {
  statusText = sanitizeDisplayText(text, false);
  statusColor = color;
  if (uiMode == UI_MODE_CHAT) {
    renderChatScreen();
  }
}

void showIdlePrompt() {
  statusText = "";
  statusColor = RGB565_CYAN;
  lastRenderedClockMinute = -1;
  renderChatScreen();
  return;
}

String maskedPassword(const String& value) {
  String masked = "";
  masked.reserve(value.length());
  for (size_t i = 0; i < value.length(); i++) {
    masked += '*';
  }
  return masked;
}

void loadWiFiCredentials() {
  // Without a PC reading the USB port, a blocking log write stalls the main
  // loop and short button presses are lost. Runs on every boot path.
  USBSerial.setTxTimeoutMs(0);

  const String firmwareSignature = ESP.getSketchMD5();

  preferences.begin(WIFI_PREF_NAMESPACE, false);
  const String savedFirmwareSignature = preferences.getString(WIFI_PREF_FIRMWARE_KEY, "");
  if (firmwareSignature.length() > 0 && firmwareSignature != savedFirmwareSignature) {
    // A newly uploaded sketch must use the Wi-Fi values compiled into it.
    preferences.putString(WIFI_PREF_SSID_KEY, DEFAULT_WIFI_SSID);
    preferences.putString(WIFI_PREF_PASS_KEY, DEFAULT_WIFI_PASS);
    preferences.putString(WIFI_PREF_FIRMWARE_KEY, firmwareSignature);
    USBSerial.println("Firmware nuevo: WiFi actualizada desde el sketch");
  }

  configuredWifiSsid = preferences.getString(WIFI_PREF_SSID_KEY, "");
  configuredWifiPass = preferences.getString(WIFI_PREF_PASS_KEY, "");
  preferences.end();

  configuredWifiSsid.trim();

  if (configuredWifiSsid.length() == 0) {
    configuredWifiSsid = DEFAULT_WIFI_SSID;
    configuredWifiPass = DEFAULT_WIFI_PASS;
  }
}

void saveWiFiCredentials(const String& ssid, const String& password) {
  configuredWifiSsid = ssid;
  configuredWifiPass = password;
  preferences.begin(WIFI_PREF_NAMESPACE, false);
  preferences.putString(WIFI_PREF_SSID_KEY, configuredWifiSsid);
  preferences.putString(WIFI_PREF_PASS_KEY, configuredWifiPass);
  preferences.end();
}

void scanWiFiNetworks() {
  wifiNetworkCount = 0;
  WiFi.mode(WIFI_STA);
  WiFi.disconnect(false, false);
  delay(60);

  wifiStatusMessage = "Escaneando WiFi...";
  const int found = WiFi.scanNetworks(false, true);
  USBSerial.print("WiFi scan found: ");
  USBSerial.println(found);

  for (int i = 0; i < found && wifiNetworkCount < WIFI_SCAN_MAX_RESULTS; i++) {
    const String ssid = WiFi.SSID(i);
    if (ssid.length() == 0) {
      continue;
    }

    bool duplicate = false;
    for (int j = 0; j < wifiNetworkCount; j++) {
      if (wifiNetworkSsids[j] == ssid) {
        duplicate = true;
        break;
      }
    }
    if (duplicate) {
      continue;
    }

    wifiNetworkSsids[wifiNetworkCount] = ssid;
    wifiNetworkRssi[wifiNetworkCount] = WiFi.RSSI(i);
    wifiNetworkCount++;
  }
  WiFi.scanDelete();

  wifiSelectedNetworkIndex = -1;
  for (int i = 0; i < wifiNetworkCount; i++) {
    if (wifiNetworkSsids[i] == configuredWifiSsid) {
      wifiSelectedNetworkIndex = i;
      break;
    }
  }
  wifiStatusMessage = (wifiNetworkCount > 0) ? "Toca una red" : "Sin redes";
}

void renderWiFiSelectionScreen() {
  gfx->fillScreen(uiColorBackground());
  gfx->fillRect(0, 0, gfx->width(), CHAT_AREA_TOP, uiColorHeader());
  drawBatteryIndicator();
  useDefaultTextStyle();
  gfx->setTextSize(2);
  gfx->setTextColor(RGB565_CYAN);
  gfx->setCursor(12, 34);
  gfx->print("WiFi / ");
  gfx->print(DEVICE_ID);

  gfx->setTextSize(3);
  gfx->setTextColor(RGB565_WHITE);
  gfx->setCursor(14, 64);
  gfx->print("Selecciona WiFi");

  for (int i = 0; i < wifiNetworkCount; i++) {
    const int y = WIFI_LIST_TOP + (i * WIFI_LIST_ROW_HEIGHT);
    const bool selected = (i == wifiSelectedNetworkIndex);
    const uint16_t fill = selected ? uiColorReplyBubble() : uiColorPanel();
    gfx->fillRoundRect(12, y, gfx->width() - 24, WIFI_LIST_ROW_HEIGHT - 4, 8, fill);
    gfx->drawRoundRect(12, y, gfx->width() - 24, WIFI_LIST_ROW_HEIGHT - 4, 8, RGB565_WHITE);
    useDefaultTextStyle();
    gfx->setTextSize(2);
    gfx->setTextColor(RGB565_WHITE, fill);
    gfx->setCursor(22, y + 22);
    gfx->print(asciiTextForNativeFont(trimmedServerMessage(wifiNetworkSsids[i], 20)));
    gfx->setCursor(gfx->width() - 82, y + 22);
    gfx->print(String(wifiNetworkRssi[i]));
    gfx->print(" dBm");
  }

  const int barY = gfx->height() - WIFI_ACTION_BAR_HEIGHT;
  gfx->fillRect(0, barY, gfx->width(), WIFI_ACTION_BAR_HEIGHT, uiColorHeader());
  gfx->drawFastHLine(0, barY, gfx->width(), uiColorPanel());

  const int buttonWidth = (gfx->width() - 30) / 2;
  gfx->fillRoundRect(10, barY + 8, buttonWidth, 36, 8, uiColorPanel());
  gfx->drawRoundRect(10, barY + 8, buttonWidth, 36, 8, RGB565_CYAN);
  gfx->fillRoundRect(20 + buttonWidth, barY + 8, buttonWidth, 36, 8, uiColorPanel());
  gfx->drawRoundRect(20 + buttonWidth, barY + 8, buttonWidth, 36, 8, RGB565_GREEN);

  useDefaultTextStyle();
  gfx->setTextSize(2);
  gfx->setTextColor(RGB565_CYAN);
  gfx->setCursor(26, barY + 31);
  gfx->print("Reescanear");
  gfx->setTextColor(RGB565_GREEN);
  gfx->setCursor(30 + buttonWidth, barY + 31);
  if (configuredWifiSsid.length() > 0) {
    gfx->print("Usar guardada");
  } else {
    gfx->print("Sin guardada");
  }

  gfx->setTextColor(RGB565_YELLOW);
  gfx->setCursor(14, barY - 10);
  gfx->print(asciiTextForNativeFont(trimmedServerMessage(wifiStatusMessage, 28)));
}

String wifiKeyboardRowText(int rowIndex) {
  if (wifiKeyboardSymbols) {
    switch (rowIndex) {
      case 0: return "1234567890";
      case 1: return "!@#$%^&*()";
      case 2: return "-_=+[]{}\\";
      default: return "/?.,:;<>|";
    }
  }

  switch (rowIndex) {
    case 0: return "1234567890";
    case 1: return wifiKeyboardUppercase ? "QWERTYUIOP" : "qwertyuiop";
    case 2: return wifiKeyboardUppercase ? "ASDFGHJKL" : "asdfghjkl";
    default: return wifiKeyboardUppercase ? "ZXCVBNM.-_" : "zxcvbnm.-_";
  }
}

void renderWiFiPasswordScreen() {
  gfx->fillScreen(uiColorBackground());
  gfx->fillRect(0, 0, gfx->width(), CHAT_AREA_TOP, uiColorHeader());
  drawBatteryIndicator();
  useDefaultTextStyle();
  gfx->setTextSize(2);
  gfx->setTextColor(RGB565_CYAN);
  gfx->setCursor(12, 34);
  gfx->print("WiFi / ");
  gfx->print(DEVICE_ID);

  gfx->setTextSize(3);
  gfx->setTextColor(RGB565_WHITE);
  gfx->setCursor(14, 64);
  gfx->print("Clave WiFi");

  gfx->setTextSize(2);
  gfx->setCursor(14, 96);
  gfx->print("SSID: ");
  if (wifiSelectedNetworkIndex >= 0 && wifiSelectedNetworkIndex < wifiNetworkCount) {
    gfx->print(asciiTextForNativeFont(trimmedServerMessage(wifiNetworkSsids[wifiSelectedNetworkIndex], 24)));
  } else {
    gfx->print(asciiTextForNativeFont(trimmedServerMessage(configuredWifiSsid, 24)));
  }

  gfx->fillRoundRect(12, 112, gfx->width() - 24, 44, 8, uiColorPanel());
  gfx->drawRoundRect(12, 112, gfx->width() - 24, 44, 8, RGB565_WHITE);
  gfx->setCursor(20, 140);
  gfx->print(maskedPassword(wifiPasswordInput));

  gfx->setTextColor(RGB565_YELLOW);
  gfx->setCursor(14, 170);
  gfx->print(asciiTextForNativeFont(trimmedServerMessage(wifiStatusMessage, 28)));

  const int keyboardWidth = gfx->width() - 24;
  for (int row = 0; row < 4; row++) {
    const String rowText = wifiKeyboardRowText(row);
    const int count = rowText.length();
    const int keyWidth = (keyboardWidth - ((count - 1) * WIFI_KEY_GAP)) / count;
    const int y = WIFI_KEYBOARD_TOP + (row * (WIFI_KEY_HEIGHT + WIFI_KEY_GAP));
    for (int col = 0; col < count; col++) {
      const int x = 12 + (col * (keyWidth + WIFI_KEY_GAP));
      gfx->fillRoundRect(x, y, keyWidth, WIFI_KEY_HEIGHT, 6, uiColorPanel());
      gfx->drawRoundRect(x, y, keyWidth, WIFI_KEY_HEIGHT, 6, RGB565_WHITE);
      useDefaultTextStyle();
      gfx->setTextSize(2);
      gfx->setTextColor(RGB565_WHITE, uiColorPanel());
      gfx->setCursor(x + (keyWidth / 2) - 6, y + 28);
      gfx->print(rowText[col]);
    }
  }

  const int actionY = WIFI_KEYBOARD_TOP + (4 * (WIFI_KEY_HEIGHT + WIFI_KEY_GAP)) + 4;
  const int actionCount = 6;
  const char *labels[actionCount] = {"Redes", "Shift", wifiKeyboardSymbols ? "ABC" : "Sym", "Esp", "<-", "OK"};
  const uint16_t colors[actionCount] = {RGB565_CYAN, RGB565_YELLOW, RGB565_WHITE, RGB565_WHITE, RGB565_RED, RGB565_GREEN};
  const int actionWidth = (gfx->width() - 24 - ((actionCount - 1) * WIFI_KEY_GAP)) / actionCount;
  for (int i = 0; i < actionCount; i++) {
    const int x = 12 + (i * (actionWidth + WIFI_KEY_GAP));
    gfx->fillRoundRect(x, actionY, actionWidth, 42, 6, uiColorPanel());
    gfx->drawRoundRect(x, actionY, actionWidth, 42, 6, colors[i]);
    useDefaultTextStyle();
    gfx->setTextSize(2);
    gfx->setTextColor(colors[i], uiColorPanel());
    gfx->setCursor(x + 8, actionY + 26);
    gfx->print(labels[i]);
  }
}

void renderCurrentUi() {
  if (uiMode == UI_MODE_WIFI_LIST) {
    renderWiFiSelectionScreen();
  } else if (uiMode == UI_MODE_WIFI_PASSWORD) {
    renderWiFiPasswordScreen();
  } else {
    renderChatScreen();
  }
}

void startWiFiSelection() {
  uiMode = UI_MODE_WIFI_LIST;
  wifiSelectedNetworkIndex = -1;
  wifiPasswordInput = configuredWifiPass;
  wifiKeyboardUppercase = false;
  wifiKeyboardSymbols = false;
  wifiStatusMessage = "Configuracion WiFi";
  wifiUiTouchDown = false;
  scanWiFiNetworks();
  renderCurrentUi();
}

bool connectSelectedWifi() {
  String ssid = configuredWifiSsid;
  if (wifiSelectedNetworkIndex >= 0 && wifiSelectedNetworkIndex < wifiNetworkCount) {
    ssid = wifiNetworkSsids[wifiSelectedNetworkIndex];
  }

  ssid.trim();
  if (ssid.length() == 0) {
    wifiStatusMessage = "Selecciona una red";
    renderCurrentUi();
    return false;
  }

  saveWiFiCredentials(ssid, wifiPasswordInput);
  wifiBackgroundStarted = false;
  wifiStatusMessage = "Conectando...";
  renderCurrentUi();

  const bool connected = connectWiFi(false);
  if (connected) {
    wifiStatusMessage = "WiFi OK";
    uiMode = UI_MODE_CHAT;
    showIdlePrompt();
    return true;
  }

  wifiStatusMessage = "Clave o WiFi incorrecta";
  uiMode = UI_MODE_WIFI_PASSWORD;
  renderCurrentUi();
  return false;
}

void maybeAutoConnectConfiguredWifi() {
  if (uiMode != UI_MODE_CHAT || appState != STATE_IDLE) {
    return;
  }
  if (WiFi.status() == WL_CONNECTED || wifiConnectAttemptInProgress) {
    return;
  }
  if (configuredWifiSsid.length() == 0) {
    startWiFiSelection();
    return;
  }
  if ((millis() - lastWifiConnectAttemptMs) < WIFI_CONNECT_RETRY_MS) {
    return;
  }

  lastWifiConnectAttemptMs = millis();
  wifiConnectAttemptInProgress = true;
  startWiFiBackground();
  wifiConnectAttemptInProgress = false;
}

bool handleWifiUiTouch() {
  const uint32_t now = millis();
  if ((now - lastTouchPollMs) < TOUCH_POLL_MS) {
    return true;
  }
  lastTouchPollMs = now;

  TouchPoint touchPoint;
  if (!readTouchPoint(touchPoint)) {
    return true;
  }

  if (!touchPoint.touched) {
    if (wifiUiTouchDown) {
      const int dx = (int)wifiUiLastX - (int)wifiUiTouchStartX;
      const int dy = (int)wifiUiLastY - (int)wifiUiTouchStartY;
      const bool isTap = abs(dx) <= TOUCH_HOLD_MOVE_TOLERANCE_PX && abs(dy) <= TOUCH_HOLD_MOVE_TOLERANCE_PX;
      wifiUiTouchDown = false;
      if (!isTap) {
        return true;
      }

      const int x = wifiUiLastX;
      const int y = wifiUiLastY;
      markUserInteraction();

      if (uiMode == UI_MODE_WIFI_LIST) {
        const int barY = gfx->height() - WIFI_ACTION_BAR_HEIGHT;
        const int buttonWidth = (gfx->width() - 30) / 2;

        if (y >= WIFI_LIST_TOP && y < barY - 4) {
          const int index = (y - WIFI_LIST_TOP) / WIFI_LIST_ROW_HEIGHT;
          if (index >= 0 && index < wifiNetworkCount) {
            wifiSelectedNetworkIndex = index;
            wifiPasswordInput = (wifiNetworkSsids[index] == configuredWifiSsid) ? configuredWifiPass : "";
            wifiStatusMessage = "Introduce la clave";
            uiMode = UI_MODE_WIFI_PASSWORD;
            renderCurrentUi();
            return true;
          }
        }

        if (y >= barY + 8 && y <= barY + 44) {
          if (x >= 10 && x <= (10 + buttonWidth)) {
            scanWiFiNetworks();
            renderCurrentUi();
            return true;
          }
          if (x >= (20 + buttonWidth) && x <= (20 + (buttonWidth * 2))) {
            if (configuredWifiSsid.length() > 0) {
              wifiSelectedNetworkIndex = -1;
              wifiPasswordInput = configuredWifiPass;
              uiMode = UI_MODE_WIFI_PASSWORD;
              wifiStatusMessage = "Usando red guardada";
              renderCurrentUi();
            }
            return true;
          }
        }
      } else if (uiMode == UI_MODE_WIFI_PASSWORD) {
        const int actionY = WIFI_KEYBOARD_TOP + (4 * (WIFI_KEY_HEIGHT + WIFI_KEY_GAP)) + 4;
        if (y >= actionY && y <= actionY + 42) {
          const int actionCount = 6;
          const int actionWidth = (gfx->width() - 24 - ((actionCount - 1) * WIFI_KEY_GAP)) / actionCount;
          const int index = (x - 12) / (actionWidth + WIFI_KEY_GAP);
          if (index >= 0 && index < actionCount) {
            switch (index) {
              case 0:
                uiMode = UI_MODE_WIFI_LIST;
                wifiStatusMessage = "Selecciona una red";
                renderCurrentUi();
                return true;
              case 1:
                wifiKeyboardUppercase = !wifiKeyboardUppercase;
                renderCurrentUi();
                return true;
              case 2:
                wifiKeyboardSymbols = !wifiKeyboardSymbols;
                renderCurrentUi();
                return true;
              case 3:
                wifiPasswordInput += " ";
                renderCurrentUi();
                return true;
              case 4:
                if (wifiPasswordInput.length() > 0) {
                  wifiPasswordInput.remove(wifiPasswordInput.length() - 1);
                }
                renderCurrentUi();
                return true;
              case 5:
                connectSelectedWifi();
                return true;
            }
          }
        }

        if (y >= WIFI_KEYBOARD_TOP && y < actionY - 4) {
          const int row = (y - WIFI_KEYBOARD_TOP) / (WIFI_KEY_HEIGHT + WIFI_KEY_GAP);
          if (row >= 0 && row < 4) {
            const String rowText = wifiKeyboardRowText(row);
            const int count = rowText.length();
            const int keyWidth = ((gfx->width() - 24) - ((count - 1) * WIFI_KEY_GAP)) / count;
            for (int col = 0; col < count; col++) {
              const int keyX = 12 + (col * (keyWidth + WIFI_KEY_GAP));
              if (x >= keyX && x <= (keyX + keyWidth)) {
                wifiPasswordInput += rowText[col];
                renderCurrentUi();
                return true;
              }
            }
          }
        }
      }
    }
    return true;
  }

  if (!wifiUiTouchDown) {
    wifiUiTouchDown = true;
    wifiUiTouchStartX = touchPoint.x;
    wifiUiTouchStartY = touchPoint.y;
  }
  wifiUiLastX = touchPoint.x;
  wifiUiLastY = touchPoint.y;
  return true;
}


