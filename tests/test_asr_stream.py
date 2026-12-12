import json, os, sys, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import asr_stream

class RosterTests(unittest.TestCase):
    def test_non_zoom_session_never_reads_zoom_roster(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, 'meeting.json'), 'w') as fh:
                json.dump({'app': 'meet'}, fh)
            asr_stream.roster(d, 0)
            self.assertFalse(os.path.exists(os.path.join(d, 'participants.jsonl')))
            self.assertFalse(os.path.exists(os.path.join(d, 'participants.txt')))

if __name__ == '__main__':
    unittest.main()
