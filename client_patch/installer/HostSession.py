"""One foreground LAN session owned by the Windows launcher's input pipe."""
import asyncio
from dataclasses import replace
import inspect
import ipaddress
import json
import os
import secrets
import socket
import sys
import threading

from server import host, rc_host
from server.configuration import ConfigurationError, load_config
from server.state_lock import StateBusyError
from tools.package_integrity import verify
from tools.package_server import PACKAGE


def options(address, port, rooms):
    ip = ipaddress.IPv4Address(address)
    networks = ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16')
    if address != '127.0.0.1' and not any(ip in ipaddress.ip_network(net) for net in networks):
        raise ConfigurationError('Choose a local IPv4 address.')
    if not 1 <= port <= 65535 or not 1 <= rooms <= 64:
        raise ConfigurationError('Check the game port and room limit.')
    return dict(listen_host=address, listen_port=port, max_rooms=rooms,
                upnp_port_mapping=False, dashboard_host='127.0.0.1', dashboard_port=0)


def configuration(root, settings):
    path = root / 'config/host.json'
    if not path.exists():
        # Generate the usual TLS identity, publishing only a LAN-configured file.
        # A concurrent first start must never overwrite the other host's config.
        stage = path.with_name('.lan-' + secrets.token_hex(12) + '.json')
        try:
            rc_host.initialize(stage, root / 'assets/build-37822')
            value = json.loads(stage.read_bytes())
            value.update(settings)
            with stage.open('w', encoding='utf-8') as stream:
                json.dump(value, stream, indent=2)
                stream.flush()
                os.fsync(stream.fileno())
            load_config(stage)
            try:
                os.link(stage, path)
            except FileExistsError:
                pass
        finally:
            stage.unlink(missing_ok=True)
    config = load_config(path)
    if config.access_mode != 'rc-open' or config.allow_insecure_loopback:
        raise ConfigurationError('Keep using the original launcher for an invite-only or development server.')
    # Never rewrite an existing host, change its keys or publish its dashboard.
    return replace(config, **settings)


class LiveStatus:
    """Only bounded counts and fixed error codes cross the launcher's pipe."""

    def __init__(self):
        self.server = None
        self.start_ms = -1
        self.failure = 0

    def attach(self, server):
        self.server = server
        if server.match_observer is None:
            server.match_observer = self.observe

    def observe(self, room, event, fields):
        if event == 'worker_started':
            self.start_ms = min(3600000, max(0, int(fields['elapsed_ms'])))
        elif event == 'match_aborted':
            self.failure = {
                'Server simulation startup timed out. Please retry.': 1,
                'world loading timeout': 2,
                'player input stalled': 3,
                'command connection activity stalled': 3,
                'server simulation error': 4,
                'custom match setup failed': 4,
                'public match setup failed': 4,
                'player disconnected': 5,
                'public player disconnected': 5,
            }.get(fields.get('reason'), 6)

    def line(self):
        players = sum(1 for peer in self.server.peers if peer.profile_id and not peer.closed)
        rooms = list(self.server.rooms.values())
        pending = sum(room.state == 'preparing' for room in rooms)
        active = sum(room.state in ('loading', 'running') for room in rooms)
        return f'BA_LAN_STATUS {players} {pending} {active} {self.start_ms} {self.failure}'

    async def publish(self):
        previous = None
        while True:
            if self.server is not None:
                current = self.line()
                if current != previous:
                    print(current, flush=True)
                    previous = current
            await asyncio.sleep(1)


async def serve(config, version, watch):
    loop = asyncio.get_running_loop()
    stop = asyncio.Event()

    def monitor():
        try:
            watch()  # Stop byte or EOF if the owning launcher exits.
        finally:
            if not loop.is_closed():
                loop.call_soon_threadsafe(stop.set)

    def ready(address):
        if address[:2] != (config.listen_host, config.listen_port):
            raise ConfigurationError('The server bound to an unexpected address.')
        print('BA_LAN_READY', flush=True)

    threading.Thread(target=monitor, daemon=True).start()
    status = LiveStatus()
    # Older installed payloads still support ready/stop over the same pipe.
    extra = {'on_server': status.attach} if 'on_server' in inspect.signature(host.run).parameters else {}
    reporting = asyncio.create_task(status.publish())
    running = asyncio.create_task(host.run(config, on_ready=ready, package_version=version, **extra))
    requested = asyncio.create_task(stop.wait())
    try:
        await asyncio.wait([running, requested], return_when=asyncio.FIRST_COMPLETED)
        if running.done():
            await running
            raise RuntimeError('Server exited unexpectedly')
        # host.run owns its listener, workers, audit trail and exclusive state.
        running.cancel()
        try:
            await running
        except asyncio.CancelledError:
            pass
    finally:
        requested.cancel()
        reporting.cancel()
        await asyncio.gather(requested, reporting, return_exceptions=True)


def main(address, port, rooms):
    try:
        version = verify(PACKAGE, 'server')['versions']['package']
        settings = options(address, port, rooms)
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            if hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
                probe.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            probe.bind((address, port))
        config = configuration(PACKAGE, settings)
        asyncio.run(serve(config, version, lambda: os.read(0, 1)))
        return 0
    except StateBusyError:
        reason = 'This server folder is already in use. Stop that host first.'
    except ConfigurationError as error:
        reason = str(error)
    except OSError as error:
        reason = ('That port is in use. Choose a different game port.'
                  if getattr(error, 'winerror', None) in (10048, 10013)
                  else 'Check the selected network address, folder permissions and port.')
    except Exception:
        reason = 'Could not run the host. Check the installed files, assets and configuration.'
    print('BA_LAN_ERROR ' + reason, flush=True)
    return 1


if __name__ == '__main__':
    sys.exit(main(sys.argv[1], int(sys.argv[2]), int(sys.argv[3])))
