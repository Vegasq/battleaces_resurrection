"""Strict host configuration with paths relative to its own file, not the cwd."""
from __future__ import annotations
from dataclasses import dataclass
import ipaddress
import json
from pathlib import Path

from .paths import ROOT
from .protocol import MIN_INPUT_WINDOW, MAX_INPUT_WINDOW
from .client_compatibility import CLIENT_REVISION, DEFAULT_UPDATE_MESSAGE, validate_policy


class ConfigurationError(ValueError):
    pass


@dataclass(frozen=True)
class WineWorkerConfig:
    wine_executable: Path
    windows_python: Path
    prefix_template: Path
    cgroup_parent: Path | None = None


@dataclass(frozen=True)
class HostConfig:
    source: Path
    listen_host: str
    listen_port: int
    assets_directory: Path
    data_directory: Path
    certificate_file: Path | None
    private_key_file: Path | None
    credential_directory: Path | None
    max_rooms: int
    input_window: int
    diagnostic_audit: bool
    log_max_bytes: int
    log_backups: int
    allow_insecure_loopback: bool
    access_mode: str = 'invite'
    dashboard_host: str = '127.0.0.1'
    dashboard_port: int = 47624
    monitoring: bool = True
    relay_proxy_v1: bool = False
    monitor_days: int = 30
    monitor_mib: int = 128
    monitor_reserve_mib: int = 512
    monitor_ip_hours: int = 0
    minimum_client_revision: int = CLIENT_REVISION
    client_update_message: str = DEFAULT_UPDATE_MESSAGE
    experimental_command_scheduling: bool = True
    wine_worker: WineWorkerConfig | None = None
    upnp_port_mapping: bool = False


def load_config(path):
    path = Path(path).resolve()
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result: raise ConfigurationError('Duplicate configuration field')
            result[key] = value
        return result
    try:
        with path.open('rb') as source: raw = source.read(16385)
        if len(raw) > 16384: raise ConfigurationError('Configuration exceeds16 KiB')
        value = json.loads(raw.decode('utf-8-sig'), object_pairs_hook=pairs)
    except (OSError, UnicodeError, ValueError, RecursionError):
        raise ConfigurationError('Cannot read a bounded valid host configuration') from None
    optional_fields = {'relay_proxy_v1', 'monitoring', 'monitor_days', 'monitor_mib', 'monitor_reserve_mib', 'monitor_ip_hours','dashboard_host', 'dashboard_port', 'minimum_client_revision', 'client_update_message',
                       'experimental_command_scheduling', 'wine_worker', 'upnp_port_mapping'}
    fields = set(HostConfig.__dataclass_fields__) - {'source', 'access_mode'} - optional_fields
    if (not isinstance(value, dict) or type(value.get('schema')) is not int or value['schema'] not in (1, 2)
            or set(value) - optional_fields != fields | {'schema'} | ({'access_mode'} if value['schema'] == 2 else set())):
        raise ConfigurationError('Expected host configuration schema1/2 and its exact fields')
    value.setdefault('access_mode', 'invite')
    value.setdefault('dashboard_host', '127.0.0.1')
    value.setdefault('dashboard_port', 47624)
    value.setdefault('minimum_client_revision', CLIENT_REVISION)
    value.setdefault('client_update_message', DEFAULT_UPDATE_MESSAGE)
    value.setdefault('experimental_command_scheduling', True)
    value.setdefault('wine_worker', None)
    value.setdefault('upnp_port_mapping', False)
    if type(value.get('monitoring', True)) is not bool:
        raise ConfigurationError('monitoring must be true or false')
    for key, low, high in [('monitor_days', 1, 365), ('monitor_mib', 1, 4096),
                           ('monitor_reserve_mib', 1, 1048576), ('monitor_ip_hours', 0, 168)]:
        number = value.get(key, getattr(HostConfig, key))
        if type(number) is not int or not low <= number <= high:
            raise ConfigurationError(f'{key} must be an integer between {low} and {high}')
    worker = value['wine_worker']
    if worker is not None:
        required = {'wine_executable', 'windows_python', 'prefix_template'}
        if (not isinstance(worker, dict) or not required <= set(worker)
                or set(worker) - required - {'cgroup_parent'}):
            raise ConfigurationError('wine_worker requires wine_executable, windows_python and prefix_template; cgroup_parent is optional')
        resolved = {}
        for name, item in worker.items():
            if name == 'cgroup_parent' and item is None:
                resolved[name] = None
                continue
            if (not isinstance(item, str) or not item.strip() or '\0' in item
                    or item.startswith(('\\\\', '//'))):
                raise ConfigurationError('wine_worker.' + name + ' must be a nonempty local path')
            resolved[name] = (path.parent / item).resolve()
        value['wine_worker'] = WineWorkerConfig(**resolved)
    try: validate_policy(value['minimum_client_revision'], value['client_update_message'])
    except ValueError as error: raise ConfigurationError(str(error)) from None
    try:
        if not isinstance(value['dashboard_host'], str): raise ValueError()
        ipaddress.IPv4Address(value['dashboard_host'])
    except ValueError:
        raise ConfigurationError('dashboard_host must be a numeric IPv4 bind address') from None
    if type(value['dashboard_port']) is not int or not 0 <= value['dashboard_port'] <= 65535:
        raise ConfigurationError('dashboard_port must be0(disabled) or1..65535')
    if value['dashboard_port'] == value['listen_port']:
        raise ConfigurationError('Dashboard and game must use different ports')
    if value['access_mode'] not in ('invite', 'rc-open'):
        raise ConfigurationError('access_mode must be invite or rc-open')
    for name, minimum, maximum in (('listen_port', 1, 65535), ('max_rooms', 1, 64),
            ('input_window', MIN_INPUT_WINDOW, MAX_INPUT_WINDOW), ('log_max_bytes', 65536, 64*1024*1024), ('log_backups', 1, 16)):
        if type(value[name]) is not int or not minimum <= value[name] <= maximum:
            raise ConfigurationError(f'{name} must be an integer in {minimum}..{maximum}')
    for name in ('diagnostic_audit', 'allow_insecure_loopback', 'experimental_command_scheduling',
                 'upnp_port_mapping'):
        if type(value[name]) is not bool: raise ConfigurationError(name + ' must be true or false')
    try:
        if not isinstance(value['listen_host'], str): raise ValueError()
        address = ipaddress.IPv4Address(value['listen_host'])
    except ValueError:
        raise ConfigurationError('listen_host must be a numeric IPv4 bind address') from None
    if type(value.get('relay_proxy_v1', False)) is not bool:
        raise ConfigurationError('relay_proxy_v1 must be true or false')
    if value.get('relay_proxy_v1') and (not address.is_loopback or value['allow_insecure_loopback']):
        raise ConfigurationError('Trusted relay metadata requires an exclusive loopback TLS listener')
    if value['allow_insecure_loopback'] and not address.is_loopback:
        raise ConfigurationError('Development plaintext is restricted to numeric loopback')
    for name in ('assets_directory', 'data_directory', 'certificate_file', 'private_key_file', 'credential_directory'):
        item = value[name]
        optional = name in ('certificate_file', 'private_key_file', 'credential_directory')
        if optional and item is None: continue
        if not isinstance(item, str) or not item.strip() or '\0' in item or item.startswith(('\\\\', '//')):
            raise ConfigurationError(name + ' must be a nonempty local path')
        value[name] = (path.parent / item).resolve()
    secure = [value[name] is not None for name in ('certificate_file', 'private_key_file', 'credential_directory')]
    if value['access_mode'] == 'rc-open':
        if not all(secure[:2]) or secure[2] or value['allow_insecure_loopback']:
            raise ConfigurationError('RC open mode requires TLS certificate/key, no invite store and no plaintext')
        secure[2] = True  # Only certificate/key pairing is required in this mode.
    if any(secure) != all(secure) or (not all(secure) and not value['allow_insecure_loopback']):
        raise ConfigurationError('Certificate, private key and credential directory are required together')
    if all(secure) and value['allow_insecure_loopback']:
        raise ConfigurationError('Choose TLS or explicit development loopback, not both')
    assets, data = value['assets_directory'], value['data_directory']
    if assets.is_relative_to(data) or data.is_relative_to(assets):
        raise ConfigurationError('Assets and writable server data must be separate directories')
    credentials = value['credential_directory']
    if credentials and (credentials.is_relative_to(assets) or assets.is_relative_to(credentials)):
        raise ConfigurationError('Credential storage must be separate from game assets')
    # The bundle's runtime and application tree are both immutable. A checkout
    # still permits its existing ignored local/ development directory.
    bundled = ROOT.name == 'app' and ROOT.parent.name == 'program'
    program = ROOT.parent if bundled else ROOT
    for name in ('assets_directory', 'data_directory', 'credential_directory'):
        item = value[name]
        if item and item.is_relative_to(program) and (bundled or not item.is_relative_to(ROOT / 'local')):
            raise ConfigurationError(name + ' must be outside program files or under local/ in a checkout')
    if bundled and (path.is_relative_to(program) or any(value[name] and value[name].is_relative_to(program)
                     for name in ('certificate_file', 'private_key_file'))):
        raise ConfigurationError('Keep configuration and TLS files outside the bundled program directory')
    for name in ('certificate_file', 'private_key_file'):
        item = value[name]
        if item and (item.is_relative_to(data) or item.is_relative_to(assets)):
            raise ConfigurationError('Keep TLS files in config, separate from game assets and server data')
    if path.is_relative_to(data) or path.is_relative_to(assets):
        raise ConfigurationError('Keep host configuration separate from assets and writable data')
    value.pop('schema')
    return HostConfig(source=path, **value)
