"""Pydactyl constants."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version('py-dactyl')
except PackageNotFoundError:
    __version__ = '0.0.0.dev0'

USER_AGENT = 'Pydactyl/' + __version__

POWER_SIGNALS = ('start', 'stop', 'restart', 'kill')
REQUEST_TYPES = ('GET', 'POST', 'PATCH', 'DELETE', 'PUT')
SCHEDULE_ACTIONS = ('command', 'power', 'backup')
USE_SSL = {True: 'https', False: 'http'}
