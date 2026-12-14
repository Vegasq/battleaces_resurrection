import tempfile
import unittest
from pathlib import Path

from tools.verify_public_ai import ladder_record_path, verify_ladder_evidence


class PublicAILadderEvidenceTests(unittest.TestCase):
    def test_auto_rating_requires_visible_pairing_result_and_persisted_record(self):
        profile = 'publicai_012345abcdef'
        match_id = '0123456789abcdef0123456789abcdef'
        with tempfile.TemporaryDirectory() as temp:
            game = Path(temp)
            record = ladder_record_path(game, profile)
            record.parent.mkdir(parents=True)
            record.write_bytes(b'1032 -1 1\n')
            log = (
                '[1] AI ladder pairing: player=1000 opponent=1000 fixed=0 mode=1\n'
                f'[2] Practice requested: match={match_id} mode=1 selectedDeckSnapshot=1 standalone=1\n'
                f'[3] Match loading event=ratings source=practice ticket=1 identity={match_id} '
                'stage=preparing pending=1 visible=1 nativeVisible=1 rendererFailed=0 reason=\n'
                f'[4] AI ladder result: before=1000 opponent=1000 won=1 after=1032 match={match_id}\n'
            )
            result = verify_ladder_evidence(log, game, profile, [1])
            self.assertEqual(result['record'], '1032 -1 1\n')
            record.write_bytes(b'1032 -1 0\n')
            with self.assertRaises(AssertionError):
                verify_ladder_evidence(log, game, profile, [1])
            self.assertEqual(result['results'], [dict(before=1000, opponent=1000, won=True, after=1032,
                                                     match=match_id)])

    def test_fixed_rating_is_exact_and_never_rewritten(self):
        profile = 'publicai_012345abcdef'
        match_id = 'fedcba9876543210fedcba9876543210'
        with tempfile.TemporaryDirectory() as temp:
            game = Path(temp)
            record = ladder_record_path(game, profile)
            record.parent.mkdir(parents=True)
            record.write_bytes(b'1000 1277\n')
            log = (
                '[1] AI ladder pairing: player=1000 opponent=1277 fixed=1 mode=1\n'
                f'[2] Practice requested: match={match_id} mode=1 selectedDeckSnapshot=1 standalone=1\n'
                f'[3] Match loading event=ratings source=practice ticket=2 identity={match_id} '
                'stage=preparing pending=1 visible=1 nativeVisible=1 rendererFailed=0 reason=\n'
            )
            result = verify_ladder_evidence(log, game, profile, [1], fixed_rating=1277)
            self.assertTrue(result['fixed'])
            self.assertEqual(result['record'], '1000 1277\n')
            self.assertEqual(result['results'], [])

    def test_unrendered_rating_event_fails(self):
        profile = 'publicai_012345abcdef'
        match_id = '0123456789abcdef0123456789abcdef'
        with tempfile.TemporaryDirectory() as temp:
            game = Path(temp)
            record = ladder_record_path(game, profile)
            record.parent.mkdir(parents=True)
            record.write_bytes(b'1032 -1\n')
            log = (
                '[1] AI ladder pairing: player=1000 opponent=1000 fixed=0 mode=1\n'
                f'[2] Practice requested: match={match_id} mode=1 selectedDeckSnapshot=1 standalone=1\n'
                f'[3] Match loading event=ratings source=practice ticket=1 identity={match_id} '
                'stage=preparing pending=1 visible=1 nativeVisible=0 rendererFailed=0 reason=\n'
                f'[4] AI ladder result: before=1000 opponent=1000 won=1 after=1032 match={match_id}\n'
            )
            with self.assertRaises(AssertionError):
                verify_ladder_evidence(log, game, profile, [1])


if __name__ == '__main__':
    unittest.main()
