/**
 * @file patrol.c
 * @brief 巡检状态机（不直接依赖硬件：总线经 onewire/ds18b20，时间由调用者传入，可在主机上测试）
 */
#include <string.h>
#include "patrol.h"
#include "app.h"
#include "params.h"
#include "alarm.h"
#include "ds18b20.h"

app_state_t g_app;

typedef enum { P_IDLE, P_SCAN, P_WAIT, P_READ } pstate_t;

#define LIST_MAX (CH_NUM + SCAN_MAX)

static pstate_t s_state;
static bool     s_started;
static bool     s_scan_req;
static uint32_t s_t_cycle, s_t_conv, s_t_poll;

/* 扫描 */
static ow_search_t s_search;
static uint16_t s_found;
static uint16_t s_scan_flags;
static uint8_t  s_scan_buf[SCAN_MAX][8];

/* 本周期要读的探头（已绑定工位 + 扫描列表，去重） */
static uint8_t  s_list[LIST_MAX][8];
static uint8_t  s_list_n, s_list_i;
static int8_t   s_ch_idx[CH_NUM];       /* 工位 → 列表下标，-1 = 未绑定 */
static int8_t   s_scan_idx[SCAN_MAX];   /* 扫描列表 → 列表下标，-1 = 空位 */
static uint8_t  s_res_reason[LIST_MAX];
static int16_t  s_res_temp[LIST_MAX];

/* 每个探头的 TH/TL 标记状态，与 s_list 一一对应，重建列表时按 ROM 码继承 */
typedef struct {
    uint8_t cfg_tries;      /* 自上次读到标记以来写配置的次数 */
    bool    no_marker;      /* 写了 MARKER_TRY_MAX 次仍读不到标记：该探头不能保存标记 */
} marker_state_t;
static marker_state_t s_mk[LIST_MAX];
static uint16_t s_bus;                  /* 本周期观察到的最差总线状态 */

static uint8_t bus_reason(ow_status_t st)
{
    return st == OW_SHORT ? RSN_BUS_SHORT : RSN_NO_PRESENCE;
}

static void note_bus(ow_status_t st)
{
    if (st == OW_SHORT) s_bus = BUS_SHORT;
    else if (st == OW_NO_PRESENCE && s_bus == BUS_OK) s_bus = BUS_NO_PRESENCE;
}

static int list_add(const uint8_t rom[8])
{
    for (int i = 0; i < s_list_n; i++) {
        if (memcmp(s_list[i], rom, 8) == 0) return i;
    }
    if (s_list_n >= LIST_MAX) return -1;
    memcpy(s_list[s_list_n], rom, 8);
    return s_list_n++;
}

static void build_list(void)
{
    uint8_t old_rom[LIST_MAX][8];
    marker_state_t old_mk[LIST_MAX];
    uint8_t old_n = s_list_n;
    memcpy(old_rom, s_list, sizeof(old_rom));
    memcpy(old_mk, s_mk, sizeof(old_mk));

    s_list_n = 0;
    s_list_i = 0;
    for (int ch = 0; ch < CH_NUM; ch++) {
        s_ch_idx[ch] = bind_rom_empty(g_bind.rom[ch]) ? -1 : (int8_t)list_add(g_bind.rom[ch]);
    }
    int n = g_app.scan_info & 0xFFu;
    if (n > SCAN_MAX) n = SCAN_MAX;
    for (int i = 0; i < SCAN_MAX; i++) {
        s_scan_idx[i] = (i < n) ? (int8_t)list_add(g_app.scan_rom[i]) : -1;
    }
    for (int i = 0; i < s_list_n; i++) {        /* 继承上一轮的标记状态；新出现的探头从头开始 */
        memset(&s_mk[i], 0, sizeof(s_mk[i]));
        for (int j = 0; j < old_n; j++) {
            if (memcmp(old_rom[j], s_list[i], 8) == 0) { s_mk[i] = old_mk[j]; break; }
        }
    }
}

/* 列表中第 i 个探头的上一次有效温度：优先取绑定它的工位，否则取扫描列表 */
static bool prev_temp(int i, int16_t *t)
{
    for (int ch = 0; ch < CH_NUM; ch++) {
        if (s_ch_idx[ch] == i && g_app.temp[ch] != TEMP_INVALID) { *t = g_app.temp[ch]; return true; }
    }
    for (int k = 0; k < SCAN_MAX; k++) {
        if (s_scan_idx[k] == i && g_app.scan_temp[k] != TEMP_INVALID) { *t = g_app.scan_temp[k]; return true; }
    }
    return false;
}

static void read_one(int i)
{
    uint8_t sp[9];
    ow_status_t st = ds_read_scratchpad(s_list[i], sp);
    note_bus(st);
    s_res_temp[i] = TEMP_INVALID;
    if (st != OW_OK) {
        s_res_reason[i] = bus_reason(st);
        return;
    }
    int16_t prev = 0, t = 0;
    bool prev_ok = prev_temp(i, &prev);
    bool need_cfg = false, marker = false;
    marker_state_t *mk = &s_mk[i];
    if (mk->cfg_tries >= MARKER_TRY_MAX) mk->no_marker = true;   /* 已写过 2 次仍没有标记 */
    uint8_t r = ds_check_scratchpad(sp, !mk->no_marker, prev_ok, prev, &t, &need_cfg, &marker);
    s_res_reason[i] = r;
    if (r == RSN_OK) s_res_temp[i] = t;
    if (r == RSN_NO_RESPONSE || r == RSN_CRC) return;          /* 数据不可信，不更新标记状态 */
    if (marker) {
        mk->cfg_tries = 0;
        mk->no_marker = false;
    }
    if (need_cfg) {                             /* 探头复位过或不是 12 位：重新写配置与标记，下个周期生效 */
        ds_configure(s_list[i]);
        if (!marker && mk->cfg_tries < 0xFF) mk->cfg_tries++;
    }
}

static void apply_channel(int ch)
{
    bool enabled = (g_params.enable_mask >> ch) & 1u;
    int i = s_ch_idx[ch];

    if (i < 0) {                                /* 未绑定：不测温、不报故障、不报警 */
        g_app.temp[ch] = TEMP_INVALID;
        g_app.fail_cnt[ch] = 0;
        g_app.reason[ch] = RSN_UNBOUND;
        g_app.status[ch] = (uint16_t)(ST_UNBOUND | (enabled ? ST_ENABLED : 0u));
        return;
    }

    uint16_t st = (uint16_t)(g_app.status[ch] & ~ST_UNBOUND);
    uint8_t r = s_res_reason[i];
    g_app.reason[ch] = r;
    if (r == RSN_OK) {
        g_app.temp[ch] = s_res_temp[i];
        g_app.fail_cnt[ch] = 0;
        st &= (uint16_t)~ST_FAULT;
    } else {
        if (g_app.fail_cnt[ch] < 255) g_app.fail_cnt[ch]++;
        if (g_app.fail_cnt[ch] >= FAULT_CONFIRM_CNT) {  /* 连续 3 次失败才判故障，之前保留上一次温度 */
            g_app.temp[ch] = TEMP_INVALID;
            st |= ST_FAULT;
        }
    }
    if (!enabled) st &= (uint16_t)~ST_FAULT;    /* 未使能的通道不报故障 */

    bool valid = (g_app.temp[ch] != TEMP_INVALID) && !(st & ST_FAULT);
    uint16_t al = alarm_eval(st, g_app.temp[ch], valid, enabled,
                             g_params.high[ch], g_params.low[ch], g_params.hyst);
    g_app.status[ch] = (uint16_t)((st & ST_FAULT) | al | (enabled ? ST_ENABLED : 0u));
}

static void finish_cycle(void)
{
    for (int ch = 0; ch < CH_NUM; ch++) apply_channel(ch);
    for (int k = 0; k < SCAN_MAX; k++) {
        int i = s_scan_idx[k];
        g_app.scan_temp[k] = (i >= 0 && s_res_reason[i] == RSN_OK) ? s_res_temp[i] : TEMP_INVALID;
    }
    g_app.bus_status = s_bus;
    g_app.scan_count++;
    s_state = P_IDLE;
}

static void start_convert(uint32_t now)
{
    s_bus = BUS_OK;
    build_list();
    ow_status_t st = ds_convert_all();
    note_bus(st);
    if (st != OW_OK) {                          /* 总线故障：本周期所有探头记为同一原因 */
        for (int i = 0; i < s_list_n; i++) {
            s_res_reason[i] = bus_reason(st);
            s_res_temp[i] = TEMP_INVALID;
        }
        finish_cycle();
        return;
    }
    s_t_conv = s_t_poll = now;
    s_state = P_WAIT;
}

static void finish_scan(uint32_t now)
{
    uint16_t n = s_found > SCAN_MAX ? SCAN_MAX : s_found;
    memset(g_app.scan_rom, 0, sizeof(g_app.scan_rom));
    memcpy(g_app.scan_rom, s_scan_buf, (size_t)n * 8u);
    for (int k = 0; k < SCAN_MAX; k++) g_app.scan_temp[k] = TEMP_INVALID;
    g_app.scan_info = (uint16_t)(n | s_scan_flags);
    g_app.scan_seq++;
    if (n) ds_configure(NULL);                  /* 所有探头：12 位 + 复位标记 */
    start_convert(now);
}

void patrol_init(void)
{
    memset(&g_app, 0, sizeof(g_app));
    for (int ch = 0; ch < CH_NUM; ch++) {
        g_app.temp[ch] = TEMP_INVALID;
        g_app.reason[ch] = bind_rom_empty(g_bind.rom[ch]) ? RSN_UNBOUND : RSN_OK;
        if (bind_rom_empty(g_bind.rom[ch])) g_app.status[ch] = ST_UNBOUND;
    }
    for (int k = 0; k < SCAN_MAX; k++) g_app.scan_temp[k] = TEMP_INVALID;
    s_state = P_IDLE;
    s_started = false;
    s_scan_req = true;                          /* 上电先扫描一次 */
    s_list_n = 0;
    memset(s_mk, 0, sizeof(s_mk));
    ow_hw_init();
}

void patrol_request_scan(void)
{
    s_scan_req = true;
}

void patrol_poll(uint32_t now)
{
    switch (s_state) {
    case P_IDLE:
        if (s_started && (now - s_t_cycle) < PATROL_PERIOD_MS) return;
        if (!s_started || (now - s_t_cycle) >= 2u * PATROL_PERIOD_MS) s_t_cycle = now;  /* 落后过多时重新对齐 */
        else s_t_cycle += PATROL_PERIOD_MS;
        s_started = true;
        if (s_scan_req) {
            s_scan_req = false;
            ow_search_begin(&s_search);
            s_found = 0;
            s_scan_flags = 0;
            g_app.scan_info |= SCAN_INFO_BUSY;
            s_state = P_SCAN;
        } else {
            start_convert(now);
        }
        return;

    case P_SCAN: {
        uint8_t rom[8];
        int r = ow_search_next(&s_search, rom);
        if (r == 1) {                           /* 每步找一个，下次调用继续 */
            if (s_found < SCAN_MAX) memcpy(s_scan_buf[s_found], rom, 8);
            else s_scan_flags |= SCAN_INFO_TRUNC;
            if (s_found < 0xFF) s_found++;
            return;
        }
        if (r < 0) s_scan_flags |= SCAN_INFO_ERR;
        finish_scan(now);
        return;
    }

    case P_WAIT:
        if ((now - s_t_poll) < CONV_POLL_MS) return;
        s_t_poll = now;
        if ((now - s_t_conv) >= CONV_TIMEOUT_MS || ds_conversion_done()) s_state = P_READ;
        return;

    case P_READ:
        if (s_list_i < s_list_n) {
            read_one(s_list_i++);
            return;
        }
        finish_cycle();
        return;
    }
}
