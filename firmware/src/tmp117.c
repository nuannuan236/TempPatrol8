#include "tmp117.h"
#include "config.h"

int16_t tmp117_raw_to_centi(int16_t raw)
{
    int32_t v = (int32_t)raw * 25;          /* raw × 0.78125 = raw × 25 / 32 */
    v = (v >= 0) ? (v + 16) / 32 : (v - 16) / 32;
    return (int16_t)v;
}

#ifndef UNIT_TEST

static HAL_StatusTypeDef rd16(I2C_HandleTypeDef *h, uint8_t addr7, uint8_t reg, uint16_t *val)
{
    uint8_t b[2];
    HAL_StatusTypeDef st = HAL_I2C_Mem_Read(h, (uint16_t)(addr7 << 1), reg, I2C_MEMADD_SIZE_8BIT, b, 2, I2C_TIMEOUT_MS);
    if (st == HAL_OK) *val = (uint16_t)((b[0] << 8) | b[1]);    /* 高字节在前 */
    return st;
}

static HAL_StatusTypeDef wr16(I2C_HandleTypeDef *h, uint8_t addr7, uint8_t reg, uint16_t val)
{
    uint8_t b[2] = {(uint8_t)(val >> 8), (uint8_t)(val & 0xFF)};
    return HAL_I2C_Mem_Write(h, (uint16_t)(addr7 << 1), reg, I2C_MEMADD_SIZE_8BIT, b, 2, I2C_TIMEOUT_MS);
}

tmp117_status_t tmp117_init(I2C_HandleTypeDef *h, uint8_t addr7, HAL_StatusTypeDef *hal_out)
{
    uint16_t id = 0, cfg = 0;
    HAL_StatusTypeDef st = rd16(h, addr7, TMP117_REG_ID, &id);
    if (hal_out) *hal_out = st;
    if (st != HAL_OK) return TMP117_ERR_BUS;
    if ((id & 0x0FFFu) != TMP117_DEVICE_ID) return TMP117_ERR_ID;

    st = wr16(h, addr7, TMP117_REG_CONFIG, TMP117_CONFIG_VALUE);
    if (st == HAL_OK) st = rd16(h, addr7, TMP117_REG_CONFIG, &cfg);
    if (hal_out) *hal_out = st;
    if (st != HAL_OK) return TMP117_ERR_BUS;
    /* 回读校验可写位（bit11:1），状态位 15:12 与 bit0 不参与比较 */
    if ((cfg & 0x0FFEu) != (TMP117_CONFIG_VALUE & 0x0FFEu)) return TMP117_ERR_BUS;
    return TMP117_OK;
}

tmp117_status_t tmp117_read_raw(I2C_HandleTypeDef *h, uint8_t addr7, int16_t *raw, HAL_StatusTypeDef *hal_out)
{
    uint16_t v = 0;
    HAL_StatusTypeDef st = rd16(h, addr7, TMP117_REG_TEMP, &v);
    if (hal_out) *hal_out = st;
    if (st != HAL_OK) return TMP117_ERR_BUS;
    *raw = (int16_t)v;
    return TMP117_OK;
}

#endif
