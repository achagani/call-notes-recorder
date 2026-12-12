import json, os, subprocess, sys, tempfile, unittest
BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
class MetadataTests(unittest.TestCase):
    def test_title_update_preserves_app_fields(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'meeting.json')
            with open(path, 'w') as fh:
                json.dump({'app': 'meet', 'binary': 'chrome', 'title': 'old'}, fh)
            subprocess.run(['python3', os.path.join(BASE, 'meeting_meta.py'), d, 'new'], check=True, capture_output=True)
            with open(path) as fh:
                data = json.load(fh)
            self.assertEqual((data['app'], data['binary'], data['title']), ('meet', 'chrome', 'new'))
if __name__ == '__main__':
    unittest.main()
