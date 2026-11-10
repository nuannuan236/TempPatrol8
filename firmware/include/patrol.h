/**
 * @file patrol.h
 * @brief 8 路温度巡检：CH1~4 在 I2C1，CH5~8 在 I2C2，地址 0x48~0x4B
 */
#ifndef PATROL_H
#define PATROL_H

void patrol_init(void);
/** 执行一轮巡检：读 8 路温度、判断故障、更新报警状态 */
void patrol_run(void);

#endif
