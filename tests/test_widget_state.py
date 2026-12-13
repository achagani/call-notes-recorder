import os, unittest

class WidgetStateTests(unittest.TestCase):
    def test_meetings_state_uses_local_vault_not_remote_mount(self):
        path = os.path.expanduser('~/.config/omarchy/plugins/achagani.zoom-notes/bin/zoomstate.py')
        with open(path) as fh:
            source = fh.read()
        self.assertIn('"meetings": VAULT,', source)
        self.assertNotIn('"meetings": "/run/media/achagani/SharedData/Meetings"', source)

    def test_meetings_action_shows_list_without_closing_popup(self):
        path = os.path.expanduser('~/.config/omarchy/plugins/achagani.zoom-notes/Widget.qml')
        with open(path) as fh:
            source = fh.read()
        start = source.index('{ label: "Meetings"')
        action = source[start:start + 250]
        self.assertIn('root.backToThreads()', action)
        self.assertNotIn('root.openPath', action)
        self.assertNotIn('root.close()', action)
    def test_build_marker_matches_release(self):
        path = os.path.expanduser('~/.config/omarchy/plugins/achagani.zoom-notes/Widget.qml')
        with open(path) as fh:
            source = fh.read()
        self.assertIn('readonly property string build: "1.0.2"', source)


if __name__ == '__main__':
    unittest.main()
