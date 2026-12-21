"""Config-file host with explicit native-Windows or Linux/Wine worker routing."""
from __future__ import annotations
import argparse
import asyncio
import ctypes
from ipaddress import IPv4Address
import json
import os
from pathlib import Path
import platform
import secrets
import ssl
import sys
import tempfile
import time

from .configuration import load_config, ConfigurationError
from .assets import verify_assets, AssetError, ASSET_FAILURES
from .credentials import CredentialStore, CredentialError
from .tls_transport import load_server_context, TLSConfigurationError
from .game_data import GameTemplate
from .worker_client import SimulationWorker, WorkerError
from .paths import ROOT, BUNDLED_SNAPSHOT_DECODER
from .profiles import ProfileStore
from .cosmetics import CosmeticCatalog
from .dedicated_server import DedicatedServer
from .admission import AdmissionController
from .host_audit import QueuedHostAudit as HostAudit
from .web_dashboard import Dashboard
from .monitor import Monitor
from .monitor_store import Journal
from .state_lock import exclusive_state, StateBusyError
from .protobuf_wire import field_uint
from . import protocol
from .upnp import maintain as maintain_upnp


def prepare(config, *, player_hosting=False):
    if player_hosting:
        if config.wine_worker is not None:
            raise ConfigurationError('Player hosting cannot use a Wine backend')
    elif config.wine_worker is None:
        if os.name != 'nt' or ctypes.sizeof(ctypes.c_void_p) != 8:
            raise ConfigurationError('The simulation host requires64-bit Windows or an explicit wine_worker configuration on Linux')
    elif not sys.platform.startswith('linux') or ctypes.sizeof(ctypes.c_void_p) != 8:
        raise ConfigurationError('wine_worker requires a64-bit Linux coordinator')
    manifest = (verify_assets(config.assets_directory, coordinator_only=True) if player_hosting
                else verify_assets(config.assets_directory))
    if player_hosting and not {'cosmetic-catalog.json', 'bot-catalog.json'} <= manifest['files'].keys():
        raise ConfigurationError('Player hosting needs the full build 37822 cosmetics and team catalog export')
    template = GameTemplate.load(config.assets_directory / 'map-1v1.pb.gz',
        catalog_path=config.assets_directory / 'unit-catalog.json', descriptors_path=config.assets_directory / 'descriptors')
    context = store = None
    if not config.allow_insecure_loopback:
        context = load_server_context(config.certificate_file, config.private_key_file)
        if config.access_mode == 'invite':
            store = CredentialStore(config.credential_directory)
            store.list_public()  # Exercise private locking and parsing before listening.
    config.data_directory.mkdir(parents=True, exist_ok=True)
    # Verify create/write/fsync/delete under the configured account, without
    # touching a profile, invite, existing log or program file.
    with tempfile.TemporaryFile(dir=config.data_directory) as probe:
        probe.write(b'Battle Aces host write check\n'); probe.flush(); os.fsync(probe.fileno())
    (config.data_directory / 'workers').mkdir(exist_ok=True)
    return template, context, store, manifest


def select_worker_backend(config):
    if config.wine_worker is None:
        return None
    from .wine_worker import WineWorkerBackend
    settings = config.wine_worker
    try:
        options = {'cgroup_parent': settings.cgroup_parent} if settings.cgroup_parent is not None else {}
        return WineWorkerBackend(wine_executable=settings.wine_executable,
                                 windows_python=settings.windows_python,
                                 prefix_template=settings.prefix_template, **options)
    except (OSError, ValueError) as error:
        raise ConfigurationError('Invalid wine_worker runtime: ' + str(error)) from None


def bundled_worker_options():
    if ROOT.name != 'app' or ROOT.parent.name != 'program':
        return {}
    from tools.package_integrity import verify
    package = ROOT.parent.parent
    decoder = verify(package, 'server')['files'].get(BUNDLED_SNAPSHOT_DECODER)
    if decoder is None:
        return {}
    return dict(state_mode='ownership', snapshot_decoder_library=package / BUNDLED_SNAPSHOT_DECODER,
                snapshot_decoder_sha256=decoder['sha256'])


async def check_native(config, template, *, backend=None, **worker_options):
    match = template.build_match([dict(slot=0, player_id=1, name='Health A', army_id=0),
                                  dict(slot=1, player_id=2, name='Health B', army_id=1)],
                                 template.default_decks, seed=1, game_name='host-health-check')
    worker = await SimulationWorker.create(match.raw_game_data, config.assets_directory / 'Simulation.dll',
                                           working_directory=config.data_directory / 'workers', backend=backend,
                                           **worker_options)
    try:
        initial = (await worker.state(mode=worker.state_mode) if worker_options else await worker.state())
        result = await worker.process_frame(field_uint(1, 0) + field_uint(2, 20) + field_uint(3, 50))
        if initial['frame'] != 0xffffffff or result.frame != 0:
            raise WorkerError('native startup check returned an unexpected frame')
        report = dict(pid=worker.pid, simulation_sha256=worker.dll_sha256, created=True, stepped_frame=result.frame)
        if worker_options:
            report.update(state_mode=worker.state_mode, projection_version=worker.projection_version,
                          snapshot_decoder_sha256=worker.decoder_info['library_sha256'])
        if backend is not None:
            report.update(guardian_pid=worker.pid, native_pid=worker.native_pid,
                          worker_runtime=worker.runtime_info)
    finally:
        await worker.close()
    if worker.process.poll() != 0: raise WorkerError('native startup check did not close cleanly')
    if backend is not None:
        statistics = worker.backend_statistics
        if (not isinstance(statistics, dict) or statistics.get('native_exit_code') != 0
                or not all(statistics.get(name) is True for name in
                           ('cleanup_complete', 'prefix_removed', 'cgroup_removed'))):
            raise WorkerError('Wine native startup check did not complete owned worker cleanup')
        report['backend_statistics'] = statistics
    report.update(exit_code=0, reaped=True)
    return report


async def run(config, *, player_hosting=False, check_only=False, on_progress=None, on_ready=None, package_version='development', on_server=None):
    # Claim data before checking storage, starting a worker or opening logs.
    # Check/backup/another host must never race this deployment's mutations.
    with exclusive_state(config.data_directory):
        return await _run_owned(config, player_hosting=player_hosting, check_only=check_only, on_progress=on_progress, on_ready=on_ready,
                                package_version=package_version, on_server=on_server)


async def _run_owned(config, *, player_hosting=False, check_only=False, on_progress=None, on_ready=None, package_version='development', on_server=None):
    template, context, store, manifest = prepare(config, player_hosting=True) if player_hosting else prepare(config)
    backend = None if player_hosting else select_worker_backend(config)
    worker_options = {} if player_hosting else bundled_worker_options()
    if on_progress: on_progress('assets_and_storage_checked')
    native = None if player_hosting else await check_native(config, template, backend=backend, **worker_options)
    if on_progress: on_progress('native_checked')
    health = dict(passed=True, python=platform.python_version(), openssl=ssl.OPENSSL_VERSION,
        platform=platform.platform(), pointer_bits=ctypes.sizeof(ctypes.c_void_p)*8,
        game_build=manifest['game_build'], game_protocol=protocol.VERSION, asset_format=manifest['asset_format'],
        tls=context is not None, credential_store_checked=store is not None, native=native,
        worker_backend='player' if player_hosting else 'wine' if backend is not None else 'windows',
        scope='coordinator only, player worker untested' if player_hosting else 'local configuration, asset hashes, private storage if enabled, native create/step/close; no internet reachability proof')
    print(json.dumps(health, separators=(',', ':')), flush=True)
    if check_only: return health
    server = dashboard = monitor = upnp_task = None
    stop_upnp = asyncio.Event()
    loop = asyncio.get_running_loop()
    def audit_failed():
        print('Host audit writer failed; stopping server. Check writable log storage and queue capacity.', file=sys.stderr)
        if server is not None and server.listener is not None:
            server.listener.close()
    audit = HostAudit(config.data_directory / 'logs', max_bytes=config.log_max_bytes,
                      backups=config.log_backups, diagnostics=config.diagnostic_audit,
                      on_failure=lambda: loop.call_soon_threadsafe(audit_failed))
    try:
        from .worker_ai import AISetup
        templates, catalog = {1: template}, None
        if 'bot-catalog.json' in manifest['files']:
            from .ai_rules import RuleBook
            from .bot_catalog import BotCatalog
            for mode, filename in ((2, 'map-2v2.pb.gz'), (5, 'map-2vai.pb.gz')):
                templates[mode] = GameTemplate.load(config.assets_directory/filename,
                    catalog_path=config.assets_directory/'unit-catalog.json', descriptors_path=config.assets_directory/'descriptors')
            catalog = BotCatalog(config.assets_directory, template=template, rules=RuleBook(config.assets_directory))
        cosmetics = CosmeticCatalog(config.assets_directory) if 'cosmetic-catalog.json' in manifest['files'] else None
        if cosmetics and cosmetics.sha256 != manifest['files']['cosmetic-catalog.json']:
            raise ValueError('Cosmetic catalog changed after asset verification')
        server = DedicatedServer(template, ProfileStore(config.data_directory / 'profiles', template, catalog=cosmetics),
            player_hosting=player_hosting, audit=audit, data_dir=None, audit_state=config.diagnostic_audit,
            max_rooms=config.max_rooms, input_window=config.input_window, templates=templates, bot_catalog=catalog,
            minimum_client_revision=config.minimum_client_revision, client_update_message=config.client_update_message,
            experimental_command_scheduling=config.experimental_command_scheduling,
            tls_context=context, admission=AdmissionController(store, rc_open=config.access_mode == 'rc-open',
                                                             package_version=package_version) if context else None,
            sim_factory=lambda data: SimulationWorker.create(data, config.assets_directory / 'Simulation.dll',
                working_directory=config.data_directory / 'workers', backend=backend, **worker_options),
            ai_factory=lambda data, bots: SimulationWorker.create(data, config.assets_directory / 'Simulation.dll',
                working_directory=config.data_directory / 'workers', ai=AISetup(config.assets_directory, bots),
                backend=backend, **worker_options))
        server.relay_proxy_v1 = getattr(config, 'relay_proxy_v1', False)
        if getattr(config, 'monitoring', False):
            server.monitor = monitor = Monitor(config)
            await monitor.start()
            if monitor.errors:
                print('Monitoring storage unavailable. Check permissions and free space.', file=sys.stderr)
        elif hasattr(config, 'monitoring') and (config.data_directory / 'monitor').exists():
            try:
                await asyncio.to_thread(Journal(config).scan, time.time())
            except Exception:
                print('Monitoring cleanup failed. Check storage permissions.', file=sys.stderr)
        if config.dashboard_port:
            dashboard = Dashboard(server, config.data_directory / 'web-matches.json')
            dashboard.recording = getattr(config, 'monitoring', True)
            try:
                web_address = await dashboard.start(config.dashboard_host, config.dashboard_port)
                print(f'Server dashboard: http://{web_address[0]}:{web_address[1]}', flush=True)
            except (OSError, ValueError):
                await dashboard.close()
                dashboard = None
                print('Dashboard unavailable: check loopback, port, dashboard-private and web-matches.json; game hosting continues.', file=sys.stderr)
        address = await server.start(config.listen_host, config.listen_port)
        audit.raise_if_failed()
        if context is not None and not IPv4Address(address[0]).is_loopback and config.upnp_port_mapping:
            upnp_task = asyncio.create_task(maintain_upnp(address[0], address[1], stop_upnp, audit))
        if on_server: on_server(server)
        if on_ready: on_ready(address)
        print(f'Battle Aces server listening on {address[0]}:{address[1]}; Ctrl+C stops it cleanly.', flush=True)
        await server.listener.serve_forever()
    finally:
        stop_upnp.set()
        try:
            if on_progress: on_progress('stopping')
            if server is not None: await server.close()
        finally:
            try:
                try:
                    if dashboard is not None: await dashboard.close()
                finally:
                    if monitor is not None: await monitor.close()
            finally:
                try:
                    if upnp_task is not None: await upnp_task
                finally:
                    await audit.aclose()


def managed_directory(config_path):
    """Only the user's configured relay host opts into cooperative handoff."""
    if os.name != 'nt' or not os.environ.get('LOCALAPPDATA'):
        return None
    folder = Path(os.environ['LOCALAPPDATA']) / 'BattleAcesResurrection' / 'GameRelay'
    try:
        with (folder / 'relay.json').open(encoding='utf-8-sig') as stream:
            settings = json.loads(stream.read(65536))
        if (Path(settings['host_config']).resolve() == config_path.resolve()
                and Path(settings['runtime']).resolve() == Path(sys.executable).resolve()):
            return folder
    except (OSError, ValueError, TypeError, KeyError, RuntimeError):
        pass
    return None


async def serve_managed(config, version, folder):
    """One local cooperative stop request per live host. Never signal a PID."""
    ready = asyncio.Event()
    server = None

    def attach(value):
        nonlocal server
        server = value
        ready.set()

    ident = secrets.token_hex(16)
    status = folder / 'community.status'
    temporary = folder / (ident + '.tmp')
    request = folder / (ident + '.stop')
    running = asyncio.create_task(run(config, package_version=version, on_server=attach))
    started = asyncio.create_task(ready.wait())
    try:
        await asyncio.wait((running, started), return_when=asyncio.FIRST_COMPLETED)
        if running.done():
            return await running
        while not running.done():
            players = sum(1 for p in server.peers if p.profile_id and not p.closed)
            try:
                temporary.write_text(f'{ident} {config.listen_port} {players}', encoding='ascii')
                temporary.replace(status)
                if (folder / 'disabled').is_file() and request.is_file() and abs(time.time() - request.stat().st_mtime) <= 15:
                    # Recheck the number confirmed by the operator before disconnecting players.
                    with request.open('rb') as stream:
                        if stream.read(16) == str(players).encode('ascii'):
                            return
            except OSError:
                pass  # Missing or locked local controls must not interrupt gameplay.
            await asyncio.wait((running,), timeout=1)
        return await running
    finally:
        started.cancel()
        running.cancel()
        await asyncio.gather(started, running, return_exceptions=True)
        try:
            temporary.unlink(missing_ok=True)
            if ready.is_set() and status.read_bytes().startswith(ident.encode('ascii') + b' '):
                status.unlink()
        except OSError:
            pass


def main(argv=None, *, package_version='development'):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, required=True)
    parser.add_argument('--check', action='store_true', help='check assets/storage and native worker without opening a public listener')
    parser.add_argument('--player-hosting', action='store_true', help='experimental human community matches using elected clients')
    args = parser.parse_args(argv)
    try:
        config = load_config(args.config)
        folder = None if args.check else managed_directory(args.config)
        if args.player_hosting:
            asyncio.run(run(config, check_only=args.check, player_hosting=True, package_version=protocol.PACKAGE_VERSION))
        elif folder is not None:
            asyncio.run(serve_managed(config, package_version, folder))
        else:
            asyncio.run(run(config, check_only=args.check, package_version=package_version))
        return 0
    except KeyboardInterrupt:
        return 0
    except (ConfigurationError, CredentialError, TLSConfigurationError, StateBusyError) as error:
        print('Host configuration failed: ' + str(error), file=sys.stderr)
    except AssetError as error:
        print('Host asset check failed: ' + ASSET_FAILURES.get(error.code, ASSET_FAILURES['invalid_manifest']), file=sys.stderr)
    except (OSError, ValueError, WorkerError) as error:
        print('Host startup/runtime check failed (' + type(error).__name__ + '): verify local assets, writable data, certificate and native runtime.', file=sys.stderr)
    return 1


if __name__ == '__main__': raise SystemExit(main())
