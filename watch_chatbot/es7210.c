/*
 * Minimal ES7210 microphone driver for Arduino ESP32.
 * Adapted from Espressif's ES7210 support so this sketch can initialize
 * the watch microphone path without pulling in ESP-IDF audio frameworks.
 */

#include <stdio.h>
#include <stdlib.h>
#include "es7210.h"
#include "esp_check.h"
#include "esp_log.h"
#include "esp32-hal-i2c.h"

typedef struct {
    unsigned int port;
    uint16_t dev_addr;
    es7210_input_mics_t mic_select;
    es7210_gain_t gain;
} es7210_dev_t;

typedef struct {
    uint32_t mclk;
    uint32_t sample_rate;
    uint8_t adc_div;
    uint8_t dll;
    uint8_t doubler;
    uint8_t osr;
    uint8_t lrck_h;
    uint8_t lrck_l;
} es7210_coeff_t;

static const char *TAG = "ES7210";

#define ES7210_RESET_REG00           0x00
#define ES7210_CLOCK_OFF_REG01       0x01
#define ES7210_MAINCLK_REG02         0x02
#define ES7210_LRCK_DIVH_REG04       0x04
#define ES7210_LRCK_DIVL_REG05       0x05
#define ES7210_POWER_DOWN_REG06      0x06
#define ES7210_OSR_REG07             0x07
#define ES7210_MODE_CONFIG_REG08     0x08
#define ES7210_TIME_CONTROL0_REG09   0x09
#define ES7210_TIME_CONTROL1_REG0A   0x0A
#define ES7210_SDP_INTERFACE1_REG11  0x11
#define ES7210_SDP_INTERFACE2_REG12  0x12
#define ES7210_ADC34_MUTERANGE_REG14 0x14
#define ES7210_ADC12_MUTERANGE_REG15 0x15
#define ES7210_ADC34_HPF2_REG20      0x20
#define ES7210_ADC34_HPF1_REG21      0x21
#define ES7210_ADC12_HPF1_REG22      0x22
#define ES7210_ADC12_HPF2_REG23      0x23
#define ES7210_ANALOG_REG40          0x40
#define ES7210_MIC12_BIAS_REG41      0x41
#define ES7210_MIC34_BIAS_REG42      0x42
#define ES7210_MIC1_GAIN_REG43       0x43
#define ES7210_MIC2_GAIN_REG44       0x44
#define ES7210_MIC3_GAIN_REG45       0x45
#define ES7210_MIC4_GAIN_REG46       0x46
#define ES7210_MIC1_POWER_REG47      0x47
#define ES7210_MIC2_POWER_REG48      0x48
#define ES7210_MIC3_POWER_REG49      0x49
#define ES7210_MIC4_POWER_REG4A      0x4A
#define ES7210_MIC12_POWER_REG4B     0x4B
#define ES7210_MIC34_POWER_REG4C     0x4C

static const es7210_coeff_t coeff_table[] = {
    {4096000, 16000, 0x01, 0x01, 0x01, 0x20, 0x01, 0x00},
    {11289600, 22050, 0x01, 0x01, 0x00, 0x20, 0x02, 0x00},
};

static inline esp_err_t es7210_write_reg(es7210_handle_t dev, uint8_t reg_addr, uint8_t data) {
    es7210_dev_t *es = (es7210_dev_t *)dev;
    const uint8_t write_buf[2] = {reg_addr, data};
    return i2cWrite(es->port, es->dev_addr, write_buf, sizeof(write_buf), 1000);
}

static inline esp_err_t es7210_read_reg(es7210_handle_t dev, uint8_t reg_addr, uint8_t *reg_value) {
    es7210_dev_t *es = (es7210_dev_t *)dev;
    size_t read_count = 0;
    return i2cWriteReadNonStop(es->port, es->dev_addr, &reg_addr, 1, reg_value, 1, 1000, &read_count);
}

static esp_err_t es7210_update_reg_bits(es7210_handle_t dev, uint8_t reg_addr, uint8_t mask, uint8_t data) {
    uint8_t regv = 0;
    ESP_RETURN_ON_ERROR(es7210_read_reg(dev, reg_addr, &regv), TAG, "I2C read/write error");
    regv = (regv & (~mask)) | (mask & data);
    return es7210_write_reg(dev, reg_addr, regv);
}

static const es7210_coeff_t *es7210_find_coeff(int sample_frequency) {
    const uint32_t mclk = (uint32_t)sample_frequency * 256u;
    for (size_t i = 0; i < (sizeof(coeff_table) / sizeof(coeff_table[0])); i++) {
        if (coeff_table[i].sample_rate == (uint32_t)sample_frequency && coeff_table[i].mclk == mclk) {
            return &coeff_table[i];
        }
    }
    return NULL;
}

static esp_err_t es7210_config_sample(es7210_handle_t dev, int sample_frequency) {
    const es7210_coeff_t *coeff = es7210_find_coeff(sample_frequency);
    ESP_RETURN_ON_FALSE(coeff != NULL, ESP_ERR_INVALID_ARG, TAG, "Unsupported sample rate");

    uint8_t regv = coeff->adc_div;
    regv |= coeff->doubler << 6;
    regv |= coeff->dll << 7;

    ESP_RETURN_ON_ERROR(es7210_write_reg(dev, ES7210_MAINCLK_REG02, regv), TAG, "I2C read/write error");
    ESP_RETURN_ON_ERROR(es7210_write_reg(dev, ES7210_OSR_REG07, coeff->osr), TAG, "I2C read/write error");
    ESP_RETURN_ON_ERROR(es7210_write_reg(dev, ES7210_LRCK_DIVH_REG04, coeff->lrck_h), TAG, "I2C read/write error");
    return es7210_write_reg(dev, ES7210_LRCK_DIVL_REG05, coeff->lrck_l);
}

static esp_err_t es7210_config_i2s_16bit(es7210_handle_t dev) {
    // 16-bit, I2S standard format.
    return es7210_write_reg(dev, ES7210_SDP_INTERFACE1_REG11, 0x60);
}

static esp_err_t es7210_mic_select_internal(es7210_handle_t dev, es7210_input_mics_t mic_select) {
    es7210_dev_t *es = (es7210_dev_t *)dev;
    es->mic_select = mic_select;

    ESP_RETURN_ON_ERROR(es7210_write_reg(dev, ES7210_MIC12_POWER_REG4B, 0xFF), TAG, "I2C read/write error");
    ESP_RETURN_ON_ERROR(es7210_write_reg(dev, ES7210_MIC34_POWER_REG4C, 0xFF), TAG, "I2C read/write error");

    if (mic_select & ES7210_INPUT_MIC1) {
        ESP_RETURN_ON_ERROR(es7210_update_reg_bits(dev, ES7210_CLOCK_OFF_REG01, 0x0B, 0x00), TAG, "I2C read/write error");
        ESP_RETURN_ON_ERROR(es7210_write_reg(dev, ES7210_MIC12_POWER_REG4B, 0x00), TAG, "I2C read/write error");
        ESP_RETURN_ON_ERROR(es7210_update_reg_bits(dev, ES7210_MIC1_GAIN_REG43, 0x10, 0x10), TAG, "I2C read/write error");
    }
    if (mic_select & ES7210_INPUT_MIC2) {
        ESP_RETURN_ON_ERROR(es7210_update_reg_bits(dev, ES7210_CLOCK_OFF_REG01, 0x0B, 0x00), TAG, "I2C read/write error");
        ESP_RETURN_ON_ERROR(es7210_write_reg(dev, ES7210_MIC12_POWER_REG4B, 0x00), TAG, "I2C read/write error");
        ESP_RETURN_ON_ERROR(es7210_update_reg_bits(dev, ES7210_MIC2_GAIN_REG44, 0x10, 0x10), TAG, "I2C read/write error");
    }
    if (mic_select & ES7210_INPUT_MIC3) {
        ESP_RETURN_ON_ERROR(es7210_update_reg_bits(dev, ES7210_CLOCK_OFF_REG01, 0x15, 0x00), TAG, "I2C read/write error");
        ESP_RETURN_ON_ERROR(es7210_write_reg(dev, ES7210_MIC34_POWER_REG4C, 0x00), TAG, "I2C read/write error");
        ESP_RETURN_ON_ERROR(es7210_update_reg_bits(dev, ES7210_MIC3_GAIN_REG45, 0x10, 0x10), TAG, "I2C read/write error");
    }
    if (mic_select & ES7210_INPUT_MIC4) {
        ESP_RETURN_ON_ERROR(es7210_update_reg_bits(dev, ES7210_CLOCK_OFF_REG01, 0x15, 0x00), TAG, "I2C read/write error");
        ESP_RETURN_ON_ERROR(es7210_write_reg(dev, ES7210_MIC34_POWER_REG4C, 0x00), TAG, "I2C read/write error");
        ESP_RETURN_ON_ERROR(es7210_update_reg_bits(dev, ES7210_MIC4_GAIN_REG46, 0x10, 0x10), TAG, "I2C read/write error");
    }

    if ((mic_select & (ES7210_INPUT_MIC1 | ES7210_INPUT_MIC2 | ES7210_INPUT_MIC3 | ES7210_INPUT_MIC4)) == 0) {
        return ESP_ERR_INVALID_ARG;
    }

    // Disable TDM for the simple watch use case.
    return es7210_write_reg(dev, ES7210_SDP_INTERFACE2_REG12, 0x00);
}

esp_err_t es7210_gain_set(es7210_handle_t dev, es7210_input_mics_t mic_select, es7210_gain_t gain) {
    es7210_dev_t *es = (es7210_dev_t *)dev;

    if (gain > ES7210_GAIN_37_5DB) {
        gain = ES7210_GAIN_37_5DB;
    }

    if (mic_select & ES7210_INPUT_MIC1) {
        ESP_RETURN_ON_ERROR(es7210_update_reg_bits(dev, ES7210_MIC1_GAIN_REG43, 0x0F, gain), TAG, "I2C read/write error");
    }
    if (mic_select & ES7210_INPUT_MIC2) {
        ESP_RETURN_ON_ERROR(es7210_update_reg_bits(dev, ES7210_MIC2_GAIN_REG44, 0x0F, gain), TAG, "I2C read/write error");
    }
    if (mic_select & ES7210_INPUT_MIC3) {
        ESP_RETURN_ON_ERROR(es7210_update_reg_bits(dev, ES7210_MIC3_GAIN_REG45, 0x0F, gain), TAG, "I2C read/write error");
    }
    if (mic_select & ES7210_INPUT_MIC4) {
        ESP_RETURN_ON_ERROR(es7210_update_reg_bits(dev, ES7210_MIC4_GAIN_REG46, 0x0F, gain), TAG, "I2C read/write error");
    }

    es->gain = gain;
    return ESP_OK;
}

static esp_err_t es7210_start(es7210_handle_t dev, uint8_t clock_reg_value) {
    es7210_dev_t *es = (es7210_dev_t *)dev;
    ESP_RETURN_ON_ERROR(es7210_write_reg(dev, ES7210_CLOCK_OFF_REG01, clock_reg_value), TAG, "I2C read/write error");
    ESP_RETURN_ON_ERROR(es7210_write_reg(dev, ES7210_POWER_DOWN_REG06, 0x00), TAG, "I2C read/write error");
    ESP_RETURN_ON_ERROR(es7210_write_reg(dev, ES7210_ANALOG_REG40, 0x43), TAG, "I2C read/write error");
    ESP_RETURN_ON_ERROR(es7210_write_reg(dev, ES7210_MIC1_POWER_REG47, 0x08), TAG, "I2C read/write error");
    ESP_RETURN_ON_ERROR(es7210_write_reg(dev, ES7210_MIC2_POWER_REG48, 0x08), TAG, "I2C read/write error");
    ESP_RETURN_ON_ERROR(es7210_write_reg(dev, ES7210_MIC3_POWER_REG49, 0x08), TAG, "I2C read/write error");
    ESP_RETURN_ON_ERROR(es7210_write_reg(dev, ES7210_MIC4_POWER_REG4A, 0x08), TAG, "I2C read/write error");
    ESP_RETURN_ON_ERROR(es7210_mic_select_internal(dev, es->mic_select), TAG, "I2C read/write error");
    return es7210_gain_set(dev, es->mic_select, es->gain);
}

esp_err_t es7210_init(es7210_handle_t dev, int sample_frequency, es7210_gain_t gain, es7210_input_mics_t mic_select) {
    es7210_dev_t *es = (es7210_dev_t *)dev;
    uint8_t clock_reg_value = 0;

    ESP_RETURN_ON_FALSE(dev != NULL, ESP_ERR_INVALID_ARG, TAG, "Null handle");
    ESP_RETURN_ON_FALSE(sample_frequency > 0, ESP_ERR_INVALID_ARG, TAG, "Invalid sample rate");

    es->mic_select = mic_select;
    es->gain = gain;

    ESP_RETURN_ON_ERROR(es7210_write_reg(dev, ES7210_RESET_REG00, 0xFF), TAG, "I2C read/write error");
    ESP_RETURN_ON_ERROR(es7210_write_reg(dev, ES7210_RESET_REG00, 0x41), TAG, "I2C read/write error");
    ESP_RETURN_ON_ERROR(es7210_write_reg(dev, ES7210_CLOCK_OFF_REG01, 0x3F), TAG, "I2C read/write error");
    ESP_RETURN_ON_ERROR(es7210_write_reg(dev, ES7210_TIME_CONTROL0_REG09, 0x30), TAG, "I2C read/write error");
    ESP_RETURN_ON_ERROR(es7210_write_reg(dev, ES7210_TIME_CONTROL1_REG0A, 0x30), TAG, "I2C read/write error");
    ESP_RETURN_ON_ERROR(es7210_write_reg(dev, ES7210_ADC12_HPF2_REG23, 0x2A), TAG, "I2C read/write error");
    ESP_RETURN_ON_ERROR(es7210_write_reg(dev, ES7210_ADC12_HPF1_REG22, 0x0A), TAG, "I2C read/write error");
    ESP_RETURN_ON_ERROR(es7210_write_reg(dev, ES7210_ADC34_HPF2_REG20, 0x0A), TAG, "I2C read/write error");
    ESP_RETURN_ON_ERROR(es7210_write_reg(dev, ES7210_ADC34_HPF1_REG21, 0x2A), TAG, "I2C read/write error");

    // Slave mode: the ESP32-S3 drives the I2S clocks.
    ESP_RETURN_ON_ERROR(es7210_update_reg_bits(dev, ES7210_MODE_CONFIG_REG08, 0x01, 0x00), TAG, "I2C read/write error");

    ESP_RETURN_ON_ERROR(es7210_write_reg(dev, ES7210_ANALOG_REG40, 0x43), TAG, "I2C read/write error");
    ESP_RETURN_ON_ERROR(es7210_write_reg(dev, ES7210_MIC12_BIAS_REG41, 0x70), TAG, "I2C read/write error");
    ESP_RETURN_ON_ERROR(es7210_write_reg(dev, ES7210_MIC34_BIAS_REG42, 0x70), TAG, "I2C read/write error");
    ESP_RETURN_ON_ERROR(es7210_write_reg(dev, ES7210_OSR_REG07, 0x20), TAG, "I2C read/write error");
    ESP_RETURN_ON_ERROR(es7210_write_reg(dev, ES7210_MAINCLK_REG02, 0xC1), TAG, "I2C read/write error");

    ESP_RETURN_ON_ERROR(es7210_config_i2s_16bit(dev), TAG, "I2C read/write error");
    ESP_RETURN_ON_ERROR(es7210_config_sample(dev, sample_frequency), TAG, "I2C read/write error");
    ESP_RETURN_ON_ERROR(es7210_mic_select_internal(dev, mic_select), TAG, "I2C read/write error");
    ESP_RETURN_ON_ERROR(es7210_gain_set(dev, mic_select, gain), TAG, "I2C read/write error");
    ESP_RETURN_ON_ERROR(es7210_read_reg(dev, ES7210_CLOCK_OFF_REG01, &clock_reg_value), TAG, "I2C read/write error");
    return es7210_start(dev, clock_reg_value);
}

esp_err_t es7210_stop(es7210_handle_t dev) {
    if (dev == NULL) {
        return ESP_OK;
    }

    ESP_RETURN_ON_ERROR(es7210_write_reg(dev, ES7210_MIC1_POWER_REG47, 0xFF), TAG, "I2C read/write error");
    ESP_RETURN_ON_ERROR(es7210_write_reg(dev, ES7210_MIC2_POWER_REG48, 0xFF), TAG, "I2C read/write error");
    ESP_RETURN_ON_ERROR(es7210_write_reg(dev, ES7210_MIC3_POWER_REG49, 0xFF), TAG, "I2C read/write error");
    ESP_RETURN_ON_ERROR(es7210_write_reg(dev, ES7210_MIC4_POWER_REG4A, 0xFF), TAG, "I2C read/write error");
    ESP_RETURN_ON_ERROR(es7210_write_reg(dev, ES7210_MIC12_POWER_REG4B, 0xFF), TAG, "I2C read/write error");
    ESP_RETURN_ON_ERROR(es7210_write_reg(dev, ES7210_MIC34_POWER_REG4C, 0xFF), TAG, "I2C read/write error");
    ESP_RETURN_ON_ERROR(es7210_write_reg(dev, ES7210_ANALOG_REG40, 0xC0), TAG, "I2C read/write error");
    ESP_RETURN_ON_ERROR(es7210_write_reg(dev, ES7210_CLOCK_OFF_REG01, 0x7F), TAG, "I2C read/write error");
    return es7210_write_reg(dev, ES7210_POWER_DOWN_REG06, 0x07);
}

void es7210_register_dump(es7210_handle_t dev) {
    if (dev == NULL) {
        return;
    }

    for (int reg = 0; reg <= 0x4C; reg++) {
        uint8_t value = 0;
        if (es7210_read_reg(dev, reg, &value) == ESP_OK) {
            printf("REG:%02x: %02x\n", reg, value);
        }
    }
}

es7210_handle_t es7210_create(const unsigned int port, const uint16_t dev_addr) {
    es7210_dev_t *dev = (es7210_dev_t *)calloc(1, sizeof(es7210_dev_t));
    if (dev == NULL) {
        return NULL;
    }

    dev->port = port;
    dev->dev_addr = dev_addr;
    dev->mic_select = (es7210_input_mics_t)(ES7210_INPUT_MIC1 | ES7210_INPUT_MIC2);
    dev->gain = ES7210_GAIN_24DB;
    return (es7210_handle_t)dev;
}

void es7210_delete(es7210_handle_t dev) {
    free(dev);
}
