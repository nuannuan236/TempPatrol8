/**
 * @file stm32f1xx_it.c
 * @brief 中断服务函数
 */
#include "stm32f1xx_hal.h"
#include "mb_port.h"

void NMI_Handler(void) {}

void HardFault_Handler(void)
{
    for (;;) {}     /* 看门狗会在约 2 s 后复位 */
}

void MemManage_Handler(void)  { for (;;) {} }
void BusFault_Handler(void)   { for (;;) {} }
void UsageFault_Handler(void) { for (;;) {} }
void SVC_Handler(void) {}
void DebugMon_Handler(void) {}
void PendSV_Handler(void) {}

void SysTick_Handler(void)
{
    HAL_IncTick();
}

void USART1_IRQHandler(void)
{
    mb_port_uart_isr();
}

void TIM2_IRQHandler(void)
{
    mb_port_tim_isr();
}
