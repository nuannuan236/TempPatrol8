/**
 * @file ds18b20.h
 * @brief DS18B20 数字温度传感器（依据 ADI/Maxim DS18B20 数据手册）
 *
 * - 外部供电 3.0~5.5 V，本板 3.3 V；家族码 0x28；
 * - 温度寄存器：二进制补码，1/16 °C/LSB（Table 1：+85 °C = 0550h，-55 °C = FC90h，+125 °C = 07D0h）；
 *   上电复位值为 +85 °C（0550h）；
 * - 配置字节 0 R1 R0 11111，12 位 = 0x7F；9/10/11 位时温度低 3/2/1 位无定义；
 * - 暂存器 9 字节：温度 LSB、MSB、TH、TL、配置、保留 ×3、CRC（前 8 字节的 CRC8）；
 * - 12 位转换时间最大 750 ms；外部供电时 Convert T 之后的读时隙在转换中返回 0，完成后返回 1。
 *
 * 上电复位检测：本程序把 TH/TL 写成标记 0x5A/0xA5（只写暂存器，不存 EEPROM）。
 * 探头掉电复位后暂存器从 EEPROM 重新载入，标记丢失，据此识别"这次读数可能是上电值"
 * （原厂上电值为 85 °C；公开资料记录有的仿品上电值为 25 °C，所以不能只看数值）。
 * 部分仿品可能不保存写入的 TH/TL：连续两次写配置后仍读不到标记的探头，
 * 退回到"85.00 °C 且与上次有效值相差 ≥ 5 °C 才丢弃"的判断（见 patrol.c）。
 */
#ifndef DS18B20_H
#define DS18B20_H

#include <stdint.h>
#include <stdbool.h>
#include "onewire.h"

#define DS_FAMILY_CODE      0x28
#define DS_CMD_CONVERT_T    0x44
#define DS_CMD_READ_SP      0xBE
#define DS_CMD_WRITE_SP     0x4E
#define DS_RAW_POR          0x0550      /* +85 °C，上电复位值 */
#define DS_RAW_MIN          (-880)      /* -55 °C */
#define DS_RAW_MAX          2000        /* +125 °C */
#define DS_MARK_TH          0x5A
#define DS_MARK_TL          0xA5
#define DS_CFG_12BIT        0x7F

/** 1/16 °C 原始值 → 0.01 °C，四舍五入（raw × 25 / 4） */
int16_t ds_raw_to_centi(int16_t raw);

/**
 * 校验暂存器内容（纯逻辑）。
 * @param sp             读到的 9 字节
 * @param marker_trusted 该探头能保存 TH/TL 标记：标记丢失即视为复位过，本次读数一律丢弃
 * @param prev_valid     该探头是否有上一次有效温度（仅 marker_trusted 为 false 时使用）
 * @param prev_centi     上一次有效温度，0.01 °C
 * @param centi          输出：温度，0.01 °C（仅返回 RSN_OK 时有效）
 * @param need_config    输出：标记丢失或不是 12 位，需要重新写配置
 * @param marker_out     输出：读到了标记（CRC 正确时才有意义）
 * @return RSN_* 原因码（见 app.h），RSN_OK 表示有效
 */
uint8_t ds_check_scratchpad(const uint8_t sp[9], bool marker_trusted, bool prev_valid, int16_t prev_centi,
                            int16_t *centi, bool *need_config, bool *marker_out);

/** 复位 + Skip ROM + Convert T：所有探头同时开始转换 */
ow_status_t ds_convert_all(void);
/** 转换期间发一个读时隙：返回 true 表示所有探头都已转换完成 */
bool ds_conversion_done(void);
/** 复位 + Match ROM + Read Scratchpad，读 9 字节（不校验） */
ow_status_t ds_read_scratchpad(const uint8_t rom[8], uint8_t sp[9]);
/** 写暂存器：TH/TL = 标记，配置 = 12 位。rom 为 NULL 时对总线上所有探头写 */
ow_status_t ds_configure(const uint8_t rom[8]);

#endif
