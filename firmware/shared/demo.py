"""Strict timing capability and per-run request validation; no hardware imports."""
KEYS=('forward_ms','dwell_ms','max_forward_ms','max_dwell_ms')


def timing_profile(value=None,forward_ms=5000,dwell_ms=500):
    if value is None:
        value=dict(forward_ms=max(100,forward_ms),dwell_ms=dwell_ms,
                   max_forward_ms=max(5000,forward_ms),max_dwell_ms=30000)
    if not isinstance(value,dict) or set(value)!=set(KEYS):
        raise ValueError('complete demo timing profile required')
    if any(type(value[key]) is not int for key in KEYS):
        raise ValueError('demo times must be integer milliseconds')
    if not 100<=value['max_forward_ms']<=120000 or not 100<=value['max_dwell_ms']<=30000:
        raise ValueError('invalid demo timing limits')
    if not 100<=value['forward_ms']<=value['max_forward_ms'] or not 100<=value['dwell_ms']<=value['max_dwell_ms']:
        raise ValueError('demo defaults exceed timing limits')
    return {key:value[key] for key in KEYS}


def timing_request(payload,profile,allow_retreat):
    limits=timing_profile(profile)
    if not isinstance(payload,dict) or set(payload)!=set(('forward_ms','dwell_ms','return_enabled')):
        raise ValueError('forward, sampling and return settings required')
    for key,maximum in (('forward_ms','max_forward_ms'),('dwell_ms','max_dwell_ms')):
        if type(payload[key]) is not int or not 100<=payload[key]<=limits[maximum]:
            raise ValueError('demo time outside Motion board limits')
    if type(payload['return_enabled']) is not bool:
        raise ValueError('return setting must be boolean')
    if payload['return_enabled'] and allow_retreat is not True:
        raise ValueError('reverse path has not been enabled on Motion')
    return {key:payload[key] for key in ('forward_ms','dwell_ms','return_enabled')}
