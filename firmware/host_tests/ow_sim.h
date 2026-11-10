/**
 * 软件模拟的 1-Wire 总线与 DS18B20（位级），替换 onewire_hw.c，供主机单元测试使用。
 *
 * 每个模拟器件实现：复位/存在脉冲、Skip ROM、Match ROM、Search ROM、Convert T、
 * Read Scratchpad、Write Scratchpad；读时隙按"线与"合成（任一器件输出 0 则读到 0）。
 * 模拟时间：每个复位约 1 ms、每个时隙约 70 µs 计入 g_sim_us；转换在 conv_ms 毫秒后完成。
 * 可注入故障：拔掉探头、总线短路、读数据位翻转（CRC 错误）、转换后掉电复位（85 °C）。
 */
#ifndef OW_SIM_H
#define OW_SIM_H

#include <stdint.h>
#include <stdbool.h>

#define SIM_MAX 16

typedef struct {
    bool     present;
    uint8_t  rom[8];
    uint8_t  sp[9];
    uint8_t  ee_th, ee_tl, ee_cfg;  /* EEPROM 内容，上电时载入暂存器 */
    int16_t  temp_raw;              /* Convert T 时写入温度寄存器的值（1/16 °C） */
    bool     corrupt;               /* 读暂存器时翻转第 0 字节最低位 */
    bool     por_on_convert;        /* 转换命令后立即掉电复位（暂存器回到上电值） */
    int16_t  por_raw;               /* 上电时温度寄存器的值：原厂 0x0550（85 °C），有的仿品 0x0190（25 °C） */
    bool     ignore_th_tl;          /* 写暂存器时不保存 TH/TL（模拟不能保存标记的仿品） */
    uint32_t conv_ms;               /* 转换耗时 */
    uint64_t conv_start_us;
    int      conv_count;
    /* 协议状态 */
    int      st;
    uint8_t  acc;
    int      nb, idx, sbit, sphase;
    bool     match;
} simdev_t;

extern simdev_t g_sim[SIM_MAX];
extern int      g_sim_n;
extern bool     g_sim_short;        /* 总线对地短路 */
extern uint64_t g_sim_us;           /* 模拟时间，µs */
extern uint64_t g_sim_last_convert_us;

void sim_clear(void);
/** 生成一个家族码 0x28、CRC 正确的 ROM 码 */
void sim_make_rom(uint8_t rom[8], uint32_t seed);
simdev_t *sim_add(uint32_t seed, int16_t temp_raw);
/** 上电：暂存器 = 85 °C + EEPROM 中的 TH/TL/配置 */
void sim_power_on(simdev_t *d);

#endif
