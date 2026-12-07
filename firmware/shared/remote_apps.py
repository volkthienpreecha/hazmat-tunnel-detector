"""Entrypoints for the current rover and external USB gateway."""
from .runtime import load_config
from .radio import radio_options
from .boards import profile
from . import stream_apps


def validate_gateway(c):
    if c.get('role')!='gateway' or c.get('pins')!={}:raise ValueError('gateway has no sensor/actuator GPIOs')
    if c.get('hardware_confirmed') is not False or c.get('bench_confirmed') is not False:raise ValueError('gateway hardware flags remain false')
    profile(c);radio_options(c)


async def rover_main(config=None):
    return await stream_apps.rover_main(load_config() if config is None else config)


async def gateway_main(config=None):
    c=load_config() if config is None else config;validate_gateway(c)
    return await stream_apps.gateway_main(c)
