#include "modbus_slave.h"
#include "mb_crc.h"
#include "regmap.h"

static uint16_t be16(const uint8_t *p) { return (uint16_t)((p[0] << 8) | p[1]); }

static size_t finish(uint8_t *resp, size_t n)
{
    uint16_t crc = mb_crc16(resp, n);
    resp[n++] = (uint8_t)(crc & 0xFF);      /* CRC 低字节在前 */
    resp[n++] = (uint8_t)(crc >> 8);
    return n;
}

static size_t exception(uint8_t *resp, uint8_t addr, uint8_t fc, uint8_t code)
{
    resp[0] = addr;
    resp[1] = (uint8_t)(fc | 0x80);
    resp[2] = code;
    return finish(resp, 3);
}

size_t mb_slave_process(const uint8_t *req, size_t len, uint8_t my_addr, uint8_t *resp)
{
    if (len < 4 || len > MB_FRAME_MAX) return 0;
    uint16_t crc = (uint16_t)(req[len - 2] | (req[len - 1] << 8));
    if (crc != mb_crc16(req, len - 2)) return 0;

    uint8_t addr = req[0];
    bool broadcast = (addr == 0);
    if (!broadcast && addr != my_addr) return 0;

    uint8_t fc = req[1];
    const uint8_t *pdu = &req[2];
    size_t pdu_len = len - 4;           /* 去掉地址、功能码、CRC */
    uint16_t regs[MB_MAX_READ_REGS];
    uint8_t ex;
    size_t n;

    switch (fc) {
    case 0x03:
    case 0x04: {
        if (broadcast) return 0;
        if (pdu_len != 4) return exception(resp, addr, fc, MB_EX_ILLEGAL_VALUE);
        uint16_t start = be16(pdu), qty = be16(pdu + 2);
        if (qty < 1 || qty > MB_MAX_READ_REGS) return exception(resp, addr, fc, MB_EX_ILLEGAL_VALUE);
        ex = (fc == 0x03) ? regmap_read_holding(start, qty, regs) : regmap_read_input(start, qty, regs);
        if (ex) return exception(resp, addr, fc, ex);
        resp[0] = addr; resp[1] = fc; resp[2] = (uint8_t)(qty * 2);
        n = 3;
        for (uint16_t i = 0; i < qty; i++) {
            resp[n++] = (uint8_t)(regs[i] >> 8);
            resp[n++] = (uint8_t)(regs[i] & 0xFF);
        }
        return finish(resp, n);
    }
    case 0x06: {
        if (pdu_len != 4) return broadcast ? 0 : exception(resp, addr, fc, MB_EX_ILLEGAL_VALUE);
        uint16_t reg = be16(pdu), val = be16(pdu + 2);
        ex = regmap_write_holding(reg, 1, &val);
        if (broadcast) return 0;
        if (ex) return exception(resp, addr, fc, ex);
        for (n = 0; n < 6; n++) resp[n] = req[n];   /* 应答为请求原样回显 */
        return finish(resp, 6);
    }
    case 0x10: {
        if (pdu_len < 5) return broadcast ? 0 : exception(resp, addr, fc, MB_EX_ILLEGAL_VALUE);
        uint16_t start = be16(pdu), qty = be16(pdu + 2);
        uint8_t bytes = pdu[4];
        if (qty < 1 || qty > MB_MAX_WRITE_REGS || bytes != qty * 2 || pdu_len != 5u + bytes) {
            return broadcast ? 0 : exception(resp, addr, fc, MB_EX_ILLEGAL_VALUE);
        }
        for (uint16_t i = 0; i < qty; i++) regs[i] = be16(pdu + 5 + i * 2);
        ex = regmap_write_holding(start, qty, regs);
        if (broadcast) return 0;
        if (ex) return exception(resp, addr, fc, ex);
        for (n = 0; n < 6; n++) resp[n] = req[n];
        return finish(resp, 6);
    }
    default:
        return broadcast ? 0 : exception(resp, addr, fc, MB_EX_ILLEGAL_FUNCTION);
    }
}
