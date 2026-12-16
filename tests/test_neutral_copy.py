"""Sample-event wording must not live in application code or page shells.

Event-specific words belong in event content (content.json, guides, quiz bank),
which organizers replace for each event. This list grows as Phase 0 moves more
of the original event's wording out of code.
"""
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
BANNED = ('Desert Rose', 'EventMarshal Competition', 'Example Venue', 'mac_at_work',
          'product vendor and implementation partner', 'password issued by Admin')
SOURCES = [p for pattern in ('*.py', 'static/*.html', 'static/*.js', 'live-display/*.jsx', 'live-display/*.tsx')
           for p in ROOT.glob(pattern)
           if p.name not in ('live-player.js', 'participant-prep-player.js', 'event-quiz.js')]


class NeutralCopy(unittest.TestCase):
    def test_sample_event_words_stay_out_of_code(self):
        found = [(p.relative_to(ROOT).as_posix(), word) for p in SOURCES
                 for word in BANNED if word in p.read_text(encoding='utf-8')]
        self.assertEqual(found, [])


if __name__ == '__main__':
    unittest.main()
