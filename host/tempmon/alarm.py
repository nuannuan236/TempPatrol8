"""带回差的上下限报警判断，与固件 alarm.c 规则相同（温度单位 0.01 °C）。"""

from .regmap import ST_HIGH, ST_LOW


def alarm_eval(prev_status: int, temp: int, valid: bool, enabled: bool, high: int, low: int, hyst: int) -> int:
    if not enabled or not valid:
        return 0
    st = prev_status & (ST_HIGH | ST_LOW)
    if st & ST_HIGH:
        if temp < high - hyst:
            st &= ~ST_HIGH
    elif temp > high:
        st |= ST_HIGH
    if st & ST_LOW:
        if temp > low + hyst:
            st &= ~ST_LOW
    elif temp < low:
        st |= ST_LOW
    return st
