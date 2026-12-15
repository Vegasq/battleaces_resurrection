"""Practice-only AI rating events remain tied to the current loading ticket."""
import tempfile
import unittest
from pathlib import Path

from tools import match_loading_evidence


def log(events):
    lines = ['Match loading UI created: privateCanvas=1 inputBlocked=0 owner=fixture']
    rated = set()
    for event, source, ticket, stage in events:
        if event == 'ratings':
            rated.add(ticket)
        lines.append(f'Match loading event={event} source={source} ticket={ticket} identity=match-{ticket} '
                     f'stage={stage} pending={0 if event == "ready" else 1} '
                     f'visible={0 if event == "ready" else 1} nativeVisible={0 if event == "ready" else 1} '
                     'rendererFailed=0 reason=')
        if event == 'ready':
            game_source = 'public' if ticket in rated else source
            lines.insert(-1, f'Match loading readiness: source={game_source} ticket={ticket} nativeInGame=1 botReady=1')
    return '\n'.join(lines) + '\n'


class MatchLoadingEvidenceTests(unittest.TestCase):
    def check(self, events, source='practice'):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            game, output = root/'game', root/'output'
            game.mkdir(); output.mkdir()
            return match_loading_evidence.check(log(events), game, output, 42,
                                                source=source, ready=1)

    def test_practice_ratings_after_begin_before_loading_is_accepted(self):
        result = self.check([('show', 'practice', 1, 'preparing'),
                             ('ratings', 'practice', 1, 'preparing'),
                             ('stage', 'practice', 1, 'loading'),
                             ('ready', 'practice', 1, 'starting')])
        self.assertEqual([row['event'] for row in result['events']],
                         ['show', 'ratings', 'stage', 'ready'])

    def test_ratings_are_rejected_for_other_sources_stale_tickets_or_after_loading(self):
        invalid = [
            ('dedicated', [('show', 'dedicated', 1, 'preparing'),
                           ('ratings', 'dedicated', 1, 'preparing'),
                           ('ready', 'dedicated', 1, 'starting')]),
            ('practice', [('show', 'practice', 1, 'preparing'),
                          ('ratings', 'practice', 2, 'preparing'),
                          ('ready', 'practice', 1, 'starting')]),
            ('practice', [('show', 'practice', 1, 'preparing'),
                          ('stage', 'practice', 1, 'loading'),
                          ('ratings', 'practice', 1, 'loading'),
                          ('ready', 'practice', 1, 'starting')]),
        ]
        for source, events in invalid:
            with self.subTest(source=source, events=events), self.assertRaises(AssertionError):
                self.check(events, source=source)


if __name__ == '__main__':
    unittest.main()
