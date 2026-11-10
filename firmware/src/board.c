#include "board.h"
#include "config.h"

I2C_HandleTypeDef g_i2c[2];
bool g_clock_from_hse;
static IWDG_HandleTypeDef s_iwdg;

typedef struct { GPIO_TypeDef *port; uint16_t pin; } pin_t;

static const pin_t s_alarm_led[CH_NUM] = {
    {GPIOA, GPIO_PIN_0}, {GPIOA, GPIO_PIN_1}, {GPIOA, GPIO_PIN_4}, {GPIOA, GPIO_PIN_5},
    {GPIOA, GPIO_PIN_6}, {GPIOA, GPIO_PIN_7}, {GPIOB, GPIO_PIN_0}, {GPIOB, GPIO_PIN_1},
};

/* I2C 引脚：I2C1 = PB6(SCL)/PB7(SDA)，I2C2 = PB10(SCL)/PB11(SDA) */
static const uint16_t s_scl[2] = {GPIO_PIN_6, GPIO_PIN_10};
static const uint16_t s_sda[2] = {GPIO_PIN_7, GPIO_PIN_11};
static I2C_TypeDef *const s_i2c_inst[2] = {I2C1, I2C2};

void board_clock_init(void)
{
    RCC_OscInitTypeDef osc = {0};
    RCC_ClkInitTypeDef clk = {0};

    /* 首选外部 8 MHz 晶振 ×9 = 72 MHz */
    osc.OscillatorType = RCC_OSCILLATORTYPE_HSE;
    osc.HSEState = RCC_HSE_ON;
    osc.HSEPredivValue = RCC_HSE_PREDIV_DIV1;
    osc.HSIState = RCC_HSI_ON;
    osc.PLL.PLLState = RCC_PLL_ON;
    osc.PLL.PLLSource = RCC_PLLSOURCE_HSE;
    osc.PLL.PLLMUL = RCC_PLL_MUL9;
    g_clock_from_hse = (HAL_RCC_OscConfig(&osc) == HAL_OK);

    if (!g_clock_from_hse) {
        /* 晶振不起振时回退到内部 HSI/2 ×16 = 64 MHz */
        osc.OscillatorType = RCC_OSCILLATORTYPE_HSI;
        osc.HSEState = RCC_HSE_OFF;
        osc.HSIState = RCC_HSI_ON;
        osc.HSICalibrationValue = RCC_HSICALIBRATION_DEFAULT;
        osc.PLL.PLLSource = RCC_PLLSOURCE_HSI_DIV2;
        osc.PLL.PLLMUL = RCC_PLL_MUL16;
        if (HAL_RCC_OscConfig(&osc) != HAL_OK) {
            for (;;) {}
        }
    }

    clk.ClockType = RCC_CLOCKTYPE_HCLK | RCC_CLOCKTYPE_SYSCLK | RCC_CLOCKTYPE_PCLK1 | RCC_CLOCKTYPE_PCLK2;
    clk.SYSCLKSource = RCC_SYSCLKSOURCE_PLLCLK;
    clk.AHBCLKDivider = RCC_SYSCLK_DIV1;
    clk.APB1CLKDivider = RCC_HCLK_DIV2;     /* APB1 最高 36 MHz */
    clk.APB2CLKDivider = RCC_HCLK_DIV1;
    if (HAL_RCC_ClockConfig(&clk, FLASH_LATENCY_2) != HAL_OK) {
        for (;;) {}
    }
}

void board_gpio_init(void)
{
    __HAL_RCC_GPIOA_CLK_ENABLE();
    __HAL_RCC_GPIOB_CLK_ENABLE();
    __HAL_RCC_GPIOC_CLK_ENABLE();
    __HAL_RCC_AFIO_CLK_ENABLE();
    __HAL_AFIO_REMAP_SWJ_NOJTAG();          /* 保留 SWD，释放 JTAG 引脚 */

    GPIO_InitTypeDef g = {0};
    g.Mode = GPIO_MODE_OUTPUT_PP;
    g.Pull = GPIO_NOPULL;
    g.Speed = GPIO_SPEED_FREQ_LOW;

    for (int i = 0; i < CH_NUM; i++) {
        HAL_GPIO_WritePin(s_alarm_led[i].port, s_alarm_led[i].pin, GPIO_PIN_RESET);
        g.Pin = s_alarm_led[i].pin;
        HAL_GPIO_Init(s_alarm_led[i].port, &g);
    }
    HAL_GPIO_WritePin(BUZZER_PORT, BUZZER_PIN, GPIO_PIN_RESET);
    g.Pin = BUZZER_PIN;
    HAL_GPIO_Init(BUZZER_PORT, &g);

    HAL_GPIO_WritePin(RS485_DE_PORT, RS485_DE_PIN, GPIO_PIN_RESET);   /* 上电先处于接收态 */
    g.Pin = RS485_DE_PIN;
    HAL_GPIO_Init(RS485_DE_PORT, &g);

    HAL_GPIO_WritePin(RUN_LED_PORT, RUN_LED_PIN, GPIO_PIN_SET);       /* PC13 低电平点亮，先熄灭 */
    g.Pin = RUN_LED_PIN;
    HAL_GPIO_Init(RUN_LED_PORT, &g);

    g.Mode = GPIO_MODE_INPUT;
    g.Pull = GPIO_PULLUP;                   /* 板上已有 10k 上拉，内部上拉作冗余 */
    g.Pin = KEY_PIN;
    HAL_GPIO_Init(KEY_PORT, &g);
}

static void delay_us(uint32_t us)
{
    uint32_t n = us * (SystemCoreClock / 4000000u) + 1u;
    while (n--) { __NOP(); }
}

static void i2c_pins_af(int bus)
{
    GPIO_InitTypeDef g = {0};
    g.Pin = s_scl[bus] | s_sda[bus];
    g.Mode = GPIO_MODE_AF_OD;
    g.Pull = GPIO_NOPULL;
    g.Speed = GPIO_SPEED_FREQ_HIGH;
    HAL_GPIO_Init(GPIOB, &g);
}

static void i2c_periph_init(int bus)
{
    I2C_HandleTypeDef *h = &g_i2c[bus];
    h->Instance = s_i2c_inst[bus];
    h->Init.ClockSpeed = I2C_SPEED_HZ;
    h->Init.DutyCycle = I2C_DUTYCYCLE_2;
    h->Init.OwnAddress1 = 0;
    h->Init.AddressingMode = I2C_ADDRESSINGMODE_7BIT;
    h->Init.DualAddressMode = I2C_DUALADDRESS_DISABLE;
    h->Init.OwnAddress2 = 0;
    h->Init.GeneralCallMode = I2C_GENERALCALL_DISABLE;
    h->Init.NoStretchMode = I2C_NOSTRETCH_DISABLE;
    HAL_I2C_Init(h);
}

void board_i2c_recover(int bus)
{
    HAL_I2C_DeInit(&g_i2c[bus]);

    /* 用 GPIO 开漏模拟：若有从机拉住 SDA，打 9 个 SCL 时钟让它释放，再发 STOP */
    GPIO_InitTypeDef g = {0};
    g.Pin = s_scl[bus] | s_sda[bus];
    g.Mode = GPIO_MODE_OUTPUT_OD;
    g.Pull = GPIO_NOPULL;
    g.Speed = GPIO_SPEED_FREQ_HIGH;
    HAL_GPIO_WritePin(GPIOB, s_scl[bus] | s_sda[bus], GPIO_PIN_SET);
    HAL_GPIO_Init(GPIOB, &g);
    delay_us(10);
    for (int i = 0; i < 9; i++) {
        HAL_GPIO_WritePin(GPIOB, s_scl[bus], GPIO_PIN_RESET);
        delay_us(5);
        HAL_GPIO_WritePin(GPIOB, s_scl[bus], GPIO_PIN_SET);
        delay_us(5);
    }
    HAL_GPIO_WritePin(GPIOB, s_sda[bus], GPIO_PIN_RESET);
    delay_us(5);
    HAL_GPIO_WritePin(GPIOB, s_scl[bus], GPIO_PIN_SET);
    delay_us(5);
    HAL_GPIO_WritePin(GPIOB, s_sda[bus], GPIO_PIN_SET);
    delay_us(5);

    /* 外设软复位，清除 STM32F1 I2C 的 BUSY 标志卡死问题 */
    s_i2c_inst[bus]->CR1 |= I2C_CR1_SWRST;
    s_i2c_inst[bus]->CR1 &= ~I2C_CR1_SWRST;

    i2c_pins_af(bus);
    i2c_periph_init(bus);
}

void board_i2c_init(void)
{
    __HAL_RCC_I2C1_CLK_ENABLE();
    __HAL_RCC_I2C2_CLK_ENABLE();
    for (int bus = 0; bus < 2; bus++) {
        g_i2c[bus].Instance = s_i2c_inst[bus];
        board_i2c_recover(bus);     /* 上电先做一次总线恢复，再初始化 */
    }
}

void board_iwdg_init(void)
{
    /* LSI ≈ 40 kHz，64 分频 → 625 Hz，重装 1250 → 约 2 s 超时 */
    s_iwdg.Instance = IWDG;
    s_iwdg.Init.Prescaler = IWDG_PRESCALER_64;
    s_iwdg.Init.Reload = 1250;
    HAL_IWDG_Init(&s_iwdg);
}

void board_iwdg_refresh(void)
{
    HAL_IWDG_Refresh(&s_iwdg);
}

void board_alarm_led(int ch, bool on)
{
    HAL_GPIO_WritePin(s_alarm_led[ch].port, s_alarm_led[ch].pin, on ? GPIO_PIN_SET : GPIO_PIN_RESET);
}

void board_buzzer(bool on)
{
    HAL_GPIO_WritePin(BUZZER_PORT, BUZZER_PIN, on ? GPIO_PIN_SET : GPIO_PIN_RESET);
}

void board_run_led(bool on)
{
    HAL_GPIO_WritePin(RUN_LED_PORT, RUN_LED_PIN, on ? GPIO_PIN_RESET : GPIO_PIN_SET);
}

bool board_key_pressed(void)
{
    return HAL_GPIO_ReadPin(KEY_PORT, KEY_PIN) == GPIO_PIN_RESET;
}
