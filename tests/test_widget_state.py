import os, unittest

class WidgetStateTests(unittest.TestCase):
    def test_meetings_action_uses_local_vault_not_remote_mount(self):
        path = os.path.expanduser('~/.config/omarchy/plugins/achagani.zoom-notes/bin/zoomstate.py')
        with open(path) as fh:
            source = fh.read()
        self.assertIn('"meetings": VAULT,', source)
        self.assertNotIn('"meetings": "/run/media/achagani/SharedData/Meetings"', source)

if __name__ == '__main__':
    unittest.main()
