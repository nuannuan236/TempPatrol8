#include <string.h>
#include "mb_port.h"
#include "modbus_slave.h"
#include "config.h"
#include "stm32f1xx_hal.h"

typedef enum { ST_RX, ST_FRAME_READY, ST_PROCESSING, ST_TX } port_state_t;

static UART_HandleTypeDef s_uart;
static volatile port_state_t s_state;
static uint8_t  s_rx[MB_FRAME_MAX];
static volatile uint16_t s_rx_len;
static volatile bool s_rx_err;
static uint8_t  s_tx[MB_FRAME_MAX];
static volatile uint16_t s_tx_len, s_tx_pos;
static uint16_t s_t35_us, s_gap_max_us;

static inline void de_tx(bool on)
{
    HAL_GPIO_WritePin(RS485_DE_PORT, RS485_DE_PIN, on ? GPIO_PIN_SET : GPIO_PIN_RESET);
}

static void rx_restart(void)
{
    s_rx_len = 0;
    s_rx_err = false;
    s_state = ST_RX;
}

void mb_port_init(uint32_t baud)
{
    /* ---- 帧间隔时间 ---- */
    uint32_t char11_us = 11000000u / baud;
    uint32_t char10_us = 10000000u / baud;      /* 8N1 实际字符时长 */
    uint32_t t15, t35;
    if (baud > 19200u) { t15 = 750u; t35 = 1750u; }
    else { t15 = char11_us * 3u / 2u; t35 = char11_us * 7u / 2u; }
    s_t35_us = (uint16_t)t35;
    /* 两次 RXNE 之间的间隔 = 一个字符时长 + 静默时间 */
    s_gap_max_us = (uint16_t)(char10_us + t15);

    /* ---- USART1：PA9 TX 复用推挽，PA10 RX 输入上拉 ---- */
    __HAL_RCC_USART1_CLK_ENABLE();
    GPIO_InitTypeDef g = {0};
    g.Pin = GPIO_PIN_9;
    g.Mode = GPIO_MODE_AF_PP;
    g.Speed = GPIO_SPEED_FREQ_HIGH;
    HAL_GPIO_Init(GPIOA, &g);
    g.Pin = GPIO_PIN_10;
    g.Mode = GPIO_MODE_INPUT;
    g.Pull = GPIO_PULLUP;
    HAL_GPIO_Init(GPIOA, &g);

    s_uart.Instance = USART1;
    s_uart.Init.BaudRate = baud;
    s_uart.Init.WordLength = UART_WORDLENGTH_8B;
    s_uart.Init.StopBits = UART_STOPBITS_1;
    s_uart.Init.Parity = UART_PARITY_NONE;
    s_uart.Init.Mode = UART_MODE_TX_RX;
    s_uart.Init.HwFlowCtl = UART_HWCONTROL_NONE;
    s_uart.Init.OverSampling = UART_OVERSAMPLING_16;
    HAL_UART_Init(&s_uart);

    /* ---- TIM2：1 MHz 自由计数，CC1 用于 t3.5 超时 ---- */
    __HAL_RCC_TIM2_CLK_ENABLE();
    uint32_t pclk1 = HAL_RCC_GetPCLK1Freq();
    uint32_t timclk = ((RCC->CFGR & RCC_CFGR_PPRE1) == RCC_CFGR_PPRE1_DIV1) ? pclk1 : pclk1 * 2u;
    TIM2->CR1 = 0;
    TIM2->PSC = (uint16_t)(timclk / 1000000u - 1u);
    TIM2->ARR = 0xFFFF;
    TIM2->CNT = 0;
    TIM2->EGR = TIM_EGR_UG;             /* 立即装载预分频值 */
    TIM2->SR = 0;
    TIM2->DIER = 0;
    TIM2->CR1 = TIM_CR1_CEN;

    rx_restart();
    de_tx(false);
    HAL_NVIC_SetPriority(USART1_IRQn, 1, 0);
    HAL_NVIC_SetPriority(TIM2_IRQn, 2, 0);
    HAL_NVIC_EnableIRQ(USART1_IRQn);
    HAL_NVIC_EnableIRQ(TIM2_IRQn);
    USART1->CR1 |= USART_CR1_RXNEIE;
}

void mb_port_uart_isr(void)
{
    uint32_t sr = USART1->SR;

    if (sr & (USART_SR_RXNE | USART_SR_ORE | USART_SR_FE | USART_SR_NE)) {
        uint8_t b = (uint8_t)USART1->DR;            /* 读 SR 再读 DR 清除错误标志 */
        if (s_state == ST_RX) {
            uint16_t elapsed = (uint16_t)TIM2->CNT;
            bool in_frame = (TIM2->DIER & TIM_DIER_CC1IE) != 0;
            if (in_frame && elapsed > s_gap_max_us) s_rx_err = true;   /* 字符间隔 > t1.5 */
            if (sr & (USART_SR_ORE | USART_SR_FE | USART_SR_NE)) s_rx_err = true;
            if (s_rx_len < MB_FRAME_MAX) s_rx[s_rx_len++] = b;
            else s_rx_err = true;
            TIM2->CNT = 0;
            TIM2->CCR1 = s_t35_us;
            TIM2->SR = ~TIM_SR_CC1IF;
            TIM2->DIER |= TIM_DIER_CC1IE;
        }
    }

    if ((USART1->CR1 & USART_CR1_TXEIE) && (sr & USART_SR_TXE)) {
        if (s_tx_pos < s_tx_len) {
            USART1->DR = s_tx[s_tx_pos++];
        } else {
            USART1->CR1 &= ~USART_CR1_TXEIE;
            USART1->CR1 |= USART_CR1_TCIE;          /* 等最后一个字节移出移位寄存器 */
        }
    }
    if ((USART1->CR1 & USART_CR1_TCIE) && (sr & USART_SR_TC)) {
        USART1->CR1 &= ~USART_CR1_TCIE;
        de_tx(false);                               /* 发送完毕再切回接收 */
        rx_restart();
    }
}

void mb_port_tim_isr(void)
{
    if ((TIM2->SR & TIM_SR_CC1IF) && (TIM2->DIER & TIM_DIER_CC1IE)) {
        TIM2->SR = ~TIM_SR_CC1IF;
        TIM2->DIER &= ~TIM_DIER_CC1IE;
        if (s_state == ST_RX) {
            if (!s_rx_err && s_rx_len >= 4) s_state = ST_FRAME_READY;
            else rx_restart();                      /* 坏帧丢弃 */
        }
    }
}

size_t mb_port_get_frame(uint8_t *buf, size_t max)
{
    if (s_state != ST_FRAME_READY) return 0;
    size_t n = s_rx_len < max ? s_rx_len : max;
    memcpy(buf, s_rx, n);
    s_state = ST_PROCESSING;
    return n;
}

void mb_port_rx_release(void)
{
    __disable_irq();
    rx_restart();
    __enable_irq();
}

void mb_port_send(const uint8_t *buf, size_t len)
{
    if (len == 0 || len > MB_FRAME_MAX) { mb_port_rx_release(); return; }
    memcpy(s_tx, buf, len);
    __disable_irq();
    s_tx_len = (uint16_t)len;
    s_tx_pos = 0;
    s_state = ST_TX;
    de_tx(true);
    USART1->CR1 |= USART_CR1_TXEIE;
    __enable_irq();
}

bool mb_port_busy(void)
{
    return s_state == ST_TX;
}
