import asyncio
import unittest
from unittest import mock
from xml.etree import ElementTree as xml

from server import upnp


class Router:
    """In-memory IGD with the same SOAP action responses as a leased mapping."""
    local_ip = '192.168.10.25'

    def __init__(self):
        self.entry = None
        self.actions = []
        self.lease_seconds = 40
        self.add_error = None

    def call(self, action, fields):
        self.actions.append(action)
        assert (fields['NewProtocol'], fields['NewExternalPort'], fields['NewRemoteHost']) == ('TCP', 47623, '')
        if action == 'GetSpecificPortMappingEntry':
            if self.entry is None:
                raise upnp.GatewayError(714)
            return self.entry
        if action == 'AddPortMapping':
            if self.add_error:
                raise upnp.GatewayError(self.add_error)
            assert fields['NewLeaseDuration'] == upnp.LEASE_SECONDS
            self.entry = {key: str(fields[key]) for key in ('NewInternalClient', 'NewInternalPort',
                                                           'NewPortMappingDescription', 'NewEnabled')}
            self.entry['NewLeaseDuration'] = str(self.lease_seconds)
            return {}
        if action == 'DeletePortMapping':
            self.entry = None
            return {}
        raise AssertionError(action)


class PortMappingTests(unittest.TestCase):
    def setUp(self):
        self.router = Router()
        self.lease = upnp.PortLease(self.router, 47623)

    def test_temporary_mapping_renews_and_releases(self):
        for _ in range(2):
            self.assertEqual(self.lease.open(), 'mapped')
            self.assertEqual(self.lease.renew_in, 20)
        self.assertEqual(self.router.actions.count('AddPortMapping'), 2)
        self.assertTrue(self.lease.close())
        self.assertIsNone(self.router.entry)

    def test_existing_or_replaced_mapping_belongs_to_someone_else(self):
        self.assertEqual(self.lease.open(), 'mapped')
        self.router.entry['NewPortMappingDescription'] = 'Other application'
        self.router.actions.clear()
        self.assertEqual(self.lease.open(), 'existing_mapping')
        self.assertFalse(self.lease.close())
        self.assertEqual(self.router.actions, ['GetSpecificPortMappingEntry'] * 2)
        self.assertEqual(self.router.entry['NewPortMappingDescription'], 'Other application')

    def test_conflict_and_permanent_mapping_errors_leave_manual_hosting(self):
        for error, status in ((718, 'existing_mapping'), (725, 'requires_permanent_mapping')):
            with self.subTest(error=error):
                self.router.add_error = error
                self.assertEqual(self.lease.open(), status)
                self.assertIsNone(self.router.entry)
        self.assertEqual(self.router.actions.count('AddPortMapping'), 2)

    def test_router_that_silently_creates_a_permanent_rule_is_cleaned_up(self):
        self.router.lease_seconds = 0
        self.assertEqual(self.lease.open(), 'requires_permanent_mapping')
        self.assertIsNone(self.router.entry)

    def test_gateway_control_url_stays_on_discovery_responder(self):
        description = 'http://192.168.10.1:1234/description.xml'
        service = upnp.WAN + 'WANIPConnection:1'
        document = xml.fromstring(f'<root><device><deviceType>{upnp.IGD}1</deviceType><serviceList>'
                                  f'<service><serviceType>{service}</serviceType>'
                                  '<controlURL>/upnp/nat</controlURL></service></serviceList></device></root>')
        with (mock.patch.object(upnp, 'discovery_replies', return_value=(self.router.local_ip,
                                                                  [('192.168.10.1', description)])),
              mock.patch.object(upnp, 'request_xml', return_value=document)):
            gateway = upnp.discover_gateway('0.0.0.0')
            self.assertEqual(gateway.url, 'http://192.168.10.1:1234/upnp/nat')
            for url in ('http://192.168.10.2/control', 'http://example.org/control',
                        'http://name@192.168.10.1/control', 'file:///control'):
                document.find('.//controlURL').text = url
                self.assertIsNone(upnp.discover_gateway('0.0.0.0'))

    def test_local_route_requires_the_same_public_address_and_an_enabled_game_lease(self):
        gateway = mock.Mock(router='192.168.10.1')
        entry = dict(NewPortMappingDescription='Battle Aces 20ac14ed8175da3b',
                     NewInternalClient='192.168.10.44', NewInternalPort='47623', NewEnabled='1')
        public_ip = '203.0.113.50'
        with mock.patch.object(upnp, 'discover_gateway', return_value=gateway):
            gateway.call.return_value = {'NewExternalIPAddress': '203.0.113.99'}
            self.assertIsNone(upnp.local_game_host(self.router.local_ip, public_ip, 47623))
            gateway.call.assert_called_once_with('GetExternalIPAddress', {})
            for changes in ({}, {'NewEnabled': '0'}, {'NewPortMappingDescription': 'Another game'},
                            {'NewInternalClient': '127.0.0.1'}, {'NewInternalClient': '192.168.10.1'},
                            {'NewInternalClient': 'example.org'}, {'NewInternalPort': '47624'}):
                with self.subTest(changes=changes):
                    gateway.call.side_effect = [{'NewExternalIPAddress': public_ip}, dict(entry, **changes)]
                    route = upnp.local_game_host(self.router.local_ip, public_ip, 47623)
                    self.assertEqual(route, None if changes else '192.168.10.44')
                    gateway.call.assert_called_with('GetSpecificPortMappingEntry', self.lease.key)


class PortMappingLifetimeTests(unittest.IsolatedAsyncioTestCase):
    async def test_shutdown_cleans_up_mapping_and_audits_result(self):
        stop = asyncio.Event()
        router = Router()
        events = []

        def audit(event, **fields):
            events.append((event, fields))
            stop.set()

        with mock.patch.object(upnp, 'discover_gateway', return_value=router):
            await asyncio.wait_for(upnp.maintain('0.0.0.0', 47623, stop, audit), timeout=3)
        self.assertEqual(events, [
            ('game_port_upnp', {'port': 47623, 'status': 'mapped'}),
            ('game_port_upnp', {'port': 47623, 'status': 'released'}),
        ])
        self.assertIsNone(router.entry)

    async def test_discovery_failure_leaves_host_lifetime_available(self):
        stop = asyncio.Event()

        def audit(event, **fields):
            self.assertEqual((event, fields['status']), ('game_port_upnp', 'gateway_unavailable'))
            stop.set()

        with mock.patch.object(upnp, 'discover_gateway', return_value=None):
            await asyncio.wait_for(upnp.maintain('0.0.0.0', 47623, stop, audit), timeout=3)
