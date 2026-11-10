#include "alarm.h"
#include "app.h"

uint16_t alarm_eval(uint16_t prev_status, int16_t temp, bool valid, bool enabled,
                    int16_t high, int16_t low, uint16_t hyst)
{
    if (!enabled || !valid) {
        return 0;
    }
    int32_t t = temp;
    uint16_t st = prev_status & (ST_HIGH | ST_LOW);

    if (st & ST_HIGH) {
        if (t < (int32_t)high - (int32_t)hyst) st &= (uint16_t)~ST_HIGH;
    } else if (t > high) {
        st |= ST_HIGH;
    }

    if (st & ST_LOW) {
        if (t > (int32_t)low + (int32_t)hyst) st &= (uint16_t)~ST_LOW;
    } else if (t < low) {
        st |= ST_LOW;
    }
    return st;
}
