/**
 * @file onewire_hw.c
 * @brief 1-Wire 底层时隙：PB12 开漏输出 + 外部 4.7k 上拉，微秒延时用 DWT（失败时 TIM3），见 board.c
 *
 * 关中断原则（不能影响 Modbus 串口接收：115200 bit/s 时一个字符约 87 µs，USART 只有 1 字节接收缓冲）：
 *   - 只有"写 1"与"读"时隙的前 ~12 µs 关中断：这两段时序必须在 15 µs 内完成，被中断拉长会出错；
 *   - 复位脉冲、写 0 的低电平、时隙后的等待都不关中断：被中断拉长几微秒到几十微秒仍在手册允许范围内
 *     （外部供电时 tRSTL 无上限；写 0 低电平允许 60~120 µs，本程序用 65 µs）；
 *   - 存在脉冲不是在某一时刻采样一次，而是在释放后 10~250 µs 内反复采样，任一次为低即认为有存在脉冲。
 *     存在脉冲至少持续 60 µs，所以中途被中断打断也不会漏掉。
 */
#include "onewire.h"
#include "board.h"
#include "config.h"

static inline void dq_low(void)     { OW_PORT->BRR  = OW_PIN; }
static inline void dq_release(void) { OW_PORT->BSRR = OW_PIN; }
static inline bool dq_high(void)    { return (OW_PORT->IDR & OW_PIN) != 0u; }

static inline uint32_t irq_save(void)
{
    uint32_t m = __get_PRIMASK();
    __disable_irq();
    return m;
}

static inline void irq_restore(uint32_t m)
{
    __set_PRIMASK(m);
}

void ow_hw_init(void)
{
    __HAL_RCC_GPIOB_CLK_ENABLE();
    dq_release();
    GPIO_InitTypeDef g = {0};
    g.Pin = OW_PIN;
    g.Mode = GPIO_MODE_OUTPUT_OD;           /* 开漏：写 1 = 释放，由外部上拉拉高；输入寄存器仍可读引脚电平 */
    g.Pull = GPIO_NOPULL;
    g.Speed = GPIO_SPEED_FREQ_MEDIUM;
    HAL_GPIO_Init(OW_PORT, &g);
}

ow_status_t ow_hw_reset(void)
{
    /* 复位前总线应为高；等最多 500 µs（上一个时隙的恢复或长线缆上升沿），仍为低则判定短路 */
    dq_release();
    for (int i = 0; i < 50 && !dq_high(); i++) board_delay_us(10);
    if (!dq_high()) return OW_SHORT;

    dq_low();
    board_delay_us(500);                    /* tRSTL ≥ 480 µs */
    dq_release();
    board_delay_us(10);                     /* 等上拉把线拉起来，再开始找存在脉冲 */

    bool presence = false;
    for (int t = 10; t < 250; t += 5) {     /* 存在脉冲出现在释放后 15~60 µs，持续 60~240 µs */
        if (!dq_high()) presence = true;
        board_delay_us(5);
    }
    board_delay_us(250);                    /* 补足 tRSTH ≥ 480 µs */
    if (!dq_high()) return OW_SHORT;        /* 存在脉冲早该结束，仍为低说明总线被拉住 */
    return presence ? OW_OK : OW_NO_PRESENCE;
}

void ow_hw_write_bit(uint8_t bit)
{
    if (bit) {
        uint32_t m = irq_save();
        dq_low();
        board_delay_us(2);                  /* 写 1：拉低 1~15 µs */
        dq_release();
        irq_restore(m);
        board_delay_us(63);                 /* 补足时隙 + 恢复 */
    } else {
        dq_low();
        board_delay_us(65);                 /* 写 0：拉低 60~120 µs，不关中断 */
        dq_release();
        board_delay_us(5);                  /* tREC */
    }
}

uint8_t ow_hw_read_bit(void)
{
    uint32_t m = irq_save();
    dq_low();
    board_delay_us(2);                      /* 读时隙：拉低 ≥ 1 µs 后释放 */
    dq_release();
    board_delay_us(9);                      /* 在起始后约 12 µs 采样（< tRDV 15 µs） */
    uint8_t b = dq_high() ? 1u : 0u;
    irq_restore(m);
    board_delay_us(55);                     /* 补足时隙 + 恢复 */
    return b;
}
