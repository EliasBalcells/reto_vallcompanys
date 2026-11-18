/*
 * Minimal ES7210 microphone driver for Arduino ESP32.
 * Adapted from Espressif's ES7210 support so this sketch can initialize
 * the watch microphone path without pulling in ESP-IDF audio frameworks.
 */

#pragma once

#include "esp_types.h"
#include "esp_err.h"

#ifdef __cplusplus
extern "C" {
#endif

typedef void *es7210_handle_t;

#define ES7210_ADDRESS_00 0x40u
#define ES7210_ADDRESS_01 0x41u
#define ES7210_ADDRESS_10 0x42u
#define ES7210_ADDRESS_11 0x43u

typedef enum {
    ES7210_INPUT_MIC1 = 0x01,
    ES7210_INPUT_MIC2 = 0x02,
    ES7210_INPUT_MIC3 = 0x04,
    ES7210_INPUT_MIC4 = 0x08
} es7210_input_mics_t;

typedef enum {
    ES7210_GAIN_0DB = 0,
    ES7210_GAIN_3DB,
    ES7210_GAIN_6DB,
    ES7210_GAIN_9DB,
    ES7210_GAIN_12DB,
    ES7210_GAIN_15DB,
    ES7210_GAIN_18DB,
    ES7210_GAIN_21DB,
    ES7210_GAIN_24DB,
    ES7210_GAIN_27DB,
    ES7210_GAIN_30DB,
    ES7210_GAIN_33DB,
    ES7210_GAIN_34_5DB,
    ES7210_GAIN_36DB,
    ES7210_GAIN_37_5DB,
} es7210_gain_t;

esp_err_t es7210_init(es7210_handle_t dev, int sample_frequency, es7210_gain_t gain, es7210_input_mics_t mic_select);
esp_err_t es7210_stop(es7210_handle_t dev);
esp_err_t es7210_gain_set(es7210_handle_t dev, es7210_input_mics_t mic_select, es7210_gain_t gain);
void es7210_register_dump(es7210_handle_t dev);
es7210_handle_t es7210_create(const unsigned int port, const uint16_t dev_addr);
void es7210_delete(es7210_handle_t dev);

#ifdef __cplusplus
}
#endif
