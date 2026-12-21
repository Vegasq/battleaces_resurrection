import asyncio
from pathlib import Path
import re
import unittest

from server import client_compatibility as policy, protocol as p, community_protocol as c
from tests.test_dedicated_server import DedicatedFixture, TestPeer


class ClientCompatibilityTests(DedicatedFixture):
    async def handshake(self, revision, *, community=False, package=policy.PACKAGE_VERSION):
        reader, writer = await asyncio.open_connection(*self.address[:2])
        peer = TestPeer(reader, writer); self.clients.append(peer)
        payload = (c.hello('version-test', 'Version test', client_revision=revision, package_version=package) if community
                   else p.hello(0, 'version-test', 'Version test', client_revision=revision, package_version=package))
        await peer.send(c.HELLO if community else p.HELLO, payload)
        return peer

    async def test_legacy_client_rejected_before_presence_room_profile_or_worker(self):
        for community in (False, True):
            with self.subTest(community=community):
                if self.server is not None: await self.server.close()
                await self.start(minimum_client_revision=1)
                peer = await self.handshake(None, community=community)
                error = (await peer.receive(p.ERROR)).decode()
                self.assertTrue(error.startswith(f'BA_UPDATE_REQUIRED/1/Server {policy.PACKAGE_VERSION} / Client unversioned'))
                self.assertFalse(self.server.rooms or self.server.community.sessions or self.workers)
                self.assertFalse(list((self.folder/'profiles').glob('*.json')))
                await peer.close()

    async def test_matching_package_can_negotiate_feature_revision(self):
        await self.start(minimum_client_revision=1)
        peer = await self.handshake(2)
        self.assertEqual(p.decode_welcome(await peer.receive(p.WELCOME))[0], 0)
        self.assertEqual(len(self.server.rooms), 1)

    async def test_rejection_contains_configured_plain_text(self):
        text = 'Client update required.\nGet the newest installer from GitHub Releases.'
        await self.start(minimum_client_revision=2, client_update_message=text)
        peer = await self.handshake(1, community=True)
        self.assertEqual((await peer.receive(p.ERROR)).decode(), policy.rejection(2, text))
        self.assertTrue(any(row['event']=='client_update_required' and row['client_revision']==1 for row in self.events))

    async def test_exact_package_version_is_mandatory_even_with_zero_minimum(self):
        await self.start(minimum_client_revision=0)
        for community in (True, False):
            for revision, package in ((None,None),(1,None),(5,'0.6.0'),(5,'0.7.0'),(5,'0.7.1'),(5,'0.7.3'),
                                      (5,policy.PACKAGE_VERSION+'-test.1'),(5,policy.PACKAGE_VERSION+'+1')):
                with self.subTest(community=community, package=package, revision=revision):
                    peer = await self.handshake(revision, community=community, package=package)
                    error = (await peer.receive(p.ERROR)).decode()
                    self.assertIn(f'Server {policy.PACKAGE_VERSION} / Client {package or "unversioned"}',error)
                    self.assertFalse(self.server.rooms or self.server.community.sessions or self.workers)
                    self.assertFalse(list((self.folder/'profiles').glob('*.json')))
                    await peer.close()

    async def test_same_package_admitted_after_rejection(self):
        await self.start()
        rejected = await self.handshake(5, community=True, package='0.6.0')
        await rejected.receive(p.ERROR)
        accepted = await self.handshake(5, community=True)
        await accepted.receive(c.WELCOME)
        self.assertEqual(len(self.server.community.sessions),1)


class CompatibilityPolicyTests(unittest.TestCase):
    def test_revision_does_not_replace_build_and_protocol_validation(self):
        for revision in (None, 0, 1, 5):
            payload = p.hello(0, 'test', 'Test', client_revision=revision)
            self.assertEqual(p.client_revision(payload), revision or 0)
            self.assertEqual(p.decode_hello(payload)[:3], (0, 'test', 'Test'))
            with self.assertRaises(p.ProtocolError): p.decode_hello(payload[:3]+bytes(32)+payload[35:])

    def test_package_length_text_and_trailing_data(self):
        old = p.hello(0,'test','Test',package_version=None)
        self.assertEqual(p.client_release(old),(policy.CLIENT_REVISION,None))
        for trailer in (b'x',b'\\x00\\x00',p.encode_string('x'*49),p.encode_string('0.7.0\\n'),
                        p.encode_string(policy.PACKAGE_VERSION)+b'x',b'\\x01\\x00\\xff'):
            with self.assertRaises(p.ProtocolError):p.decode_hello(old+trailer)

    def test_native_and_package_release_policy_agree(self):
        root=Path(__file__).resolve().parents[1]
        native=(root/'client_patch/src/client_compatibility.hpp').read_text()
        self.assertEqual(int(re.search(r'constexpr uint32_t revision=(\d+);',native)[1]),policy.CLIENT_REVISION)
        from tools.build_windows_packages import PACKAGE_VERSION
        self.assertIn(PACKAGE_VERSION, policy.DEFAULT_UPDATE_MESSAGE)
        self.assertIn('BA_PACKAGE_VERSION='+PACKAGE_VERSION+'"',native)

    def test_bounded_plain_text_policy(self):
        for minimum, text in ((True,'Update'),(-1,'Update'),(2**32,'Update'),(1,''),(1,'x'*161),(1,'bad\rtext'),(1,'bad\x00text')):
            with self.subTest(minimum=minimum,text=text), self.assertRaises(ValueError): policy.validate_policy(minimum,text)
