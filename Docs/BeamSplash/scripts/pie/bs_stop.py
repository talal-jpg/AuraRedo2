# bs_stop.py - ends an armed bs_pie.py run now (inbox).
try:
    bs_finish('stopped by bs_stop.py')
    print('stopped')
except NameError:
    print('not armed')
