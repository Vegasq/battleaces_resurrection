"""Temporary IPv4 UPnP IGD lease for the TLS game listener."""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
from http.client import HTTPConnection, HTTPException
from ipaddress import IPv4Address, IPv4Network
from secrets import token_hex
import socket
import time
from urllib.parse import urljoin, urlsplit
from xml.etree import ElementTree as xml


SSDP = ('239.255.255.250', 1900)
# UDP connect only asks the OS to select a route. Use unicast so Windows
# selects the LAN adapter even when the multicast route prefers loopback.
DEFAULT_ROUTE_PROBE = ('192.0.2.1', 9)
IGD = 'urn:schemas-upnp-org:device:InternetGatewayDevice:'
WAN = 'urn:schemas-upnp-org:service:'
SERVICES = {WAN + service for service in ('WANIPConnection:1', 'WANIPConnection:2', 'WANPPPConnection:1')}
LAN = tuple(map(IPv4Network, ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16')))
SOAP = 'http://schemas.xmlsoap.org/soap/envelope/'
SOAP_ENCODING = 'http://schemas.xmlsoap.org/soap/encoding/'
DISCOVERY_SECONDS = 1.5
HTTP_SECONDS = 1.0
MAX_RESPONSE = 128 * 1024
LEASE_SECONDS = 600
RETRY_SECONDS = 120


class GatewayError(ValueError):
    def __init__(self, code=None):
        super().__init__('UPnP gateway request failed')
        self.code = code


def private_address(ip):
    try:
        return any(IPv4Address(ip) in network for network in LAN)
    except ValueError:
        return False


def router_url(url, router):
    if not url.isascii() or any(character.isspace() or ord(character) < 32 for character in url):
        raise GatewayError()
    parsed = urlsplit(url)
    if (parsed.scheme != 'http' or parsed.hostname != router or parsed.username is not None
            or parsed.fragment or not private_address(router)):
        raise GatewayError()
    return parsed


def request_xml(url, router, *, body=None, headers=None):
    parsed = router_url(url, router)
    path = parsed.path or '/'
    if parsed.query:
        path += '?' + parsed.query
    connection = HTTPConnection(router, parsed.port, timeout=HTTP_SECONDS)
    try:
        connection.request('GET' if body is None else 'POST', path, body, headers or {})
        with connection.getresponse() as response:
            status = response.status
            payload = response.read(MAX_RESPONSE + 1)
    finally:
        connection.close()
    if len(payload) > MAX_RESPONSE or status not in (200, 500):
        raise GatewayError()
    try:
        document = xml.fromstring(payload)
    except LookupError as error:
        raise GatewayError() from error
    if status == 500:
        code = document.findtext('.//{*}errorCode', '')
        raise GatewayError(int(code) if code.isascii() and code.isdecimal() and len(code) <= 3 else None)
    return document


@dataclass(frozen=True)
class Gateway:
    router: str
    local_ip: str
    url: str
    service: str

    def call(self, action, fields):
        envelope = xml.Element(f'{{{SOAP}}}Envelope', {f'{{{SOAP}}}encodingStyle': SOAP_ENCODING})
        command = xml.SubElement(xml.SubElement(envelope, f'{{{SOAP}}}Body'), f'{{{self.service}}}{action}')
        for name, value in fields.items():
            xml.SubElement(command, name).text = str(value)
        document = request_xml(self.url, self.router, body=xml.tostring(envelope, encoding='utf-8'),
                               headers={'Content-Type': 'text/xml; charset="utf-8"',
                                        'SOAPAction': f'"{self.service}#{action}"'})
        result = document.find(f'.//{{{self.service}}}{action}Response')
        if result is None:
            raise GatewayError()
        return {node.tag.rsplit('}', 1)[-1]: node.text or '' for node in result}


def discovery_replies(bind_host, *, first_only=False):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as route:
        if bind_host == '0.0.0.0':
            route.connect(DEFAULT_ROUTE_PROBE)
            bind_host = route.getsockname()[0]
        if not private_address(bind_host):
            return bind_host, ()
    replies = {}
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as listener:
        listener.bind((bind_host, 0))
        listener.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(bind_host))
        listener.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 1)
        for version in (1, 2):
            message = (f'M-SEARCH * HTTP/1.1\r\nHOST: {SSDP[0]}:{SSDP[1]}\r\n'
                       f'MAN: "ssdp:discover"\r\nMX: 1\r\nST: {IGD}{version}\r\n\r\n')
            listener.sendto(message.encode('ascii'), SSDP)
        deadline = time.monotonic() + DISCOVERY_SECONDS
        while len(replies) < 4:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            listener.settimeout(remaining)
            try:
                packet, (router, _) = listener.recvfrom(8192)
            except TimeoutError:
                break
            lines = packet.decode('iso-8859-1').splitlines()
            if not lines or lines[0].split()[0:2] != ['HTTP/1.1', '200']:
                continue
            headers = {key.lower(): value.strip() for line in lines[1:]
                       for key, sep, value in (line.partition(':'),) if sep}
            if headers.get('st') in (IGD + '1', IGD + '2') and 'location' in headers:
                replies.setdefault(router, headers['location'])
                if first_only:
                    break
    return bind_host, replies.items()


NETWORK_ERRORS = (OSError, HTTPException, ValueError, xml.ParseError)


def discover_gateway(bind_host, *, first_only=False):
    local_ip, replies = discovery_replies(bind_host, first_only=first_only)
    for router, description in replies:
        try:
            document = request_xml(description, router)
            device = document.find('./{*}device')
            if device is None or device.findtext('./{*}deviceType') not in (IGD + '1', IGD + '2'):
                continue
            for service in device.findall('.//{*}service'):
                service_type = service.findtext('./{*}serviceType')
                control = service.findtext('./{*}controlURL')
                if service_type in SERVICES and control:
                    url = urljoin(document.findtext('./{*}URLBase') or description, control)
                    router_url(url, router)
                    return Gateway(router, local_ip, url, service_type)
        except NETWORK_ERRORS:
            continue
    return None


def game_mapping_key(port):
    return dict(NewRemoteHost='', NewExternalPort=port, NewProtocol='TCP')


def local_game_host(local_ip, public_ip, port):
    """Read the router's existing game lease. A candidate still needs a TLS check."""
    gateway = discover_gateway(local_ip, first_only=True)
    if gateway is None or gateway.call('GetExternalIPAddress', {}).get('NewExternalIPAddress') != public_ip:
        return None
    entry = gateway.call('GetSpecificPortMappingEntry', game_mapping_key(port))
    host = entry.get('NewInternalClient')
    if (entry.get('NewEnabled') in ('1', 'true') and entry.get('NewInternalPort') == str(port)
            and entry.get('NewPortMappingDescription', '').startswith('Battle Aces ')
            and private_address(host) and host != gateway.router):
        return host
    return None


class PortLease:
    def __init__(self, gateway, port):
        self.gateway = gateway
        self.port = port
        self.description = 'Battle Aces ' + token_hex(8)
        self.key = game_mapping_key(port)
        self.renew_in = LEASE_SECONDS / 2

    def current(self):
        try:
            return self.gateway.call('GetSpecificPortMappingEntry', self.key)
        except GatewayError as error:
            if error.code == 714:
                return None
            raise

    def owns(self, entry):
        return (entry is not None and entry.get('NewPortMappingDescription') == self.description
                and entry.get('NewInternalClient') == self.gateway.local_ip
                and entry.get('NewInternalPort') == str(self.port))

    def open(self):
        entry = self.current()
        if entry is not None and not self.owns(entry):
            return 'existing_mapping'
        try:
            self.gateway.call('AddPortMapping', dict(self.key, NewInternalPort=self.port,
                NewInternalClient=self.gateway.local_ip, NewEnabled=1, NewLeaseDuration=LEASE_SECONDS,
                NewPortMappingDescription=self.description))
        except GatewayError as error:
            if error.code == 718:
                return 'existing_mapping'
            if error.code == 725:
                return 'requires_permanent_mapping'
            raise
        confirmed = self.current()
        if not self.owns(confirmed):
            return 'mapping_unconfirmed'
        duration = confirmed.get('NewLeaseDuration', '')
        if not duration.isascii() or not duration.isdecimal() or len(duration) > 10:
            return 'mapping_unconfirmed'
        duration = int(duration)
        if duration == 0:
            self.close()
            return 'requires_permanent_mapping'
        if confirmed.get('NewEnabled') not in ('1', 'true'):
            return 'mapping_unconfirmed'
        self.renew_in = max(1, min(duration, LEASE_SECONDS) / 2)
        return 'mapped'

    def close(self):
        if self.owns(self.current()):
            self.gateway.call('DeletePortMapping', self.key)
            return True
        return False


async def maintain(bind_host, port, stop, audit):
    """Run beside the listener. Router failures must leave hosting available."""
    lease = None
    last_status = None
    try:
        while not stop.is_set():
            try:
                if lease is None:
                    gateway = await asyncio.to_thread(discover_gateway, bind_host)
                    if gateway is not None:
                        lease = PortLease(gateway, port)
                if stop.is_set():
                    break
                status = await asyncio.to_thread(lease.open) if lease else 'gateway_unavailable'
            except NETWORK_ERRORS:
                status = 'gateway_error'
            if status != last_status:
                audit('game_port_upnp', port=port, status=status)
                last_status = status
            interval = lease.renew_in if status == 'mapped' else RETRY_SECONDS
            try:
                await asyncio.wait_for(stop.wait(), timeout=interval)
            except TimeoutError:
                if status in ('gateway_error', 'gateway_unavailable') and lease is not None:
                    # Keep the lease token while this gateway may still own a mapping.
                    # Moving to a different router leaves the previous short lease to expire.
                    try:
                        gateway = await asyncio.to_thread(discover_gateway, bind_host)
                        if gateway is not None and gateway != lease.gateway:
                            lease = PortLease(gateway, port)
                    except NETWORK_ERRORS:
                        pass
    finally:
        if lease is not None:
            try:
                if await asyncio.to_thread(lease.close):
                    audit('game_port_upnp', port=port, status='released')
            except NETWORK_ERRORS:
                audit('game_port_upnp', port=port, status='cleanup_unconfirmed')
