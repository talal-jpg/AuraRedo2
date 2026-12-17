#!/bin/bash
cd "$(dirname "$0")"
export EGL_PLATFORM=surfaceless
python3 render_i2.py -- --shots side,side_stbd,q34,q34_belly,q34_bow,stern_q34,close_flank --scale 0.5 --tag final > /tmp/rf_a.log 2>&1 &
( python3 render_i2.py -- --state before --shots side,side_stbd,q34,q34_belly,q34_bow,stern_q34 --scale 0.5 --tag final > /tmp/rf_b.log 2>&1 ;
  python3 render_i2.py -- --shots close_pod,q34_stbd,q34_belly_aft,bow_low,gantry_side,transom,fan_close --scale 0.5 --tag final > /tmp/rf_c.log 2>&1 ) &
wait
echo ALLDONE >> /tmp/rf_a.log
