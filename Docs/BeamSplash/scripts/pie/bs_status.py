# bs_status.py - one line on the armed bs_pie.py run (inbox): phase, shot, errors, last events.
try:
    print('STATUS run %s phase %s shot %s/%d done %s reason %s errors %d keepalive %d grabs %s | last %s' % (
        BS['run'], BS['phase'], BS['shot'], len(BS_PLAN), BS['done'], BS.get('reason'), len(BS['errors']), BS['keepalive'],
        BS['grabs'], BS['events'][-3:]))
    for e in BS['errors'][-3:]:
        print('ERR', e[-500:])
except NameError:
    print('STATUS not armed')
