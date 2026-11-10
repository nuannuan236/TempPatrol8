/**
 * @file onewire.h
 * @brief 1-Wire 总线：底层时隙（onewire_hw.c，依赖硬件）+ 协议层（onewire.c，纯逻辑）
 *
 * 协议层只通过 ow_hw_* 三个时隙函数访问总线，主机单元测试用软件模拟的总线替换它们
 * （host_tests/ow_sim.c），因此 ROM 搜索、Match ROM、暂存器读写都能在 PC 上测试。
 *
 * 时序依据 DS18B20 手册（ADI）"1-Wire Signaling"：
 *   复位 tRSTL ≥ 480 µs；存在脉冲 tPDHIGH 15~60 µs 后出现、持续 tPDLOW 60~240 µs；
 *   时隙 tSLOT 60~120 µs，时隙间恢复 tREC ≥ 1 µs；写 0 拉低 60~120 µs，写 1 拉低 1~15 µs；
 *   读时隙拉低 ≥ 1 µs 后释放，须在起始后 15 µs（tRDV）内采样。
 */
#ifndef ONEWIRE_H
#define ONEWIRE_H

#include <stdint.h>
#include <stdbool.h>

typedef enum {
    OW_OK = 0,
    OW_SHORT,           /* 总线被拉低（DQ 对地短路或某个探头损坏） */
    OW_NO_PRESENCE,     /* 复位后无存在脉冲（没有探头 / DQ 断开 / 缺上拉） */
} ow_status_t;

/* ---------- 底层时隙（onewire_hw.c 或测试中的模拟总线实现） ---------- */
void        ow_hw_init(void);
ow_status_t ow_hw_reset(void);
void        ow_hw_write_bit(uint8_t bit);
uint8_t     ow_hw_read_bit(void);

/* ---------- 协议层（onewire.c） ---------- */
#define OW_CMD_SEARCH_ROM   0xF0
#define OW_CMD_MATCH_ROM    0x55
#define OW_CMD_SKIP_ROM     0xCC

void    ow_write_byte(uint8_t b);
uint8_t ow_read_byte(void);

/** 复位后寻址：rom 为 NULL 时发 Skip ROM（所有器件），否则 Match ROM */
ow_status_t ow_select(const uint8_t rom[8]);

/* ROM 搜索（Maxim 应用笔记 AN187 的算法），每次调用找出一个器件 */
typedef struct {
    uint8_t rom[8];
    int     last_discrepancy;
    bool    last_device;
    ow_status_t bus;        /* 最近一次复位的结果 */
} ow_search_t;

void ow_search_begin(ow_search_t *s);
/**
 * @return 1：找到一个器件，ROM 写入 rom_out（已通过 CRC8 校验）；
 *         0：搜索结束（或总线上没有器件）；
 *        -1：出错（总线短路、搜索中途器件消失、ROM CRC 错误），本次搜索结束
 */
int ow_search_next(ow_search_t *s, uint8_t rom_out[8]);

#endif
