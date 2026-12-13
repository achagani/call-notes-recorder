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
        self.assertIn('readonly property string build: "1.0.4"', source)

    def test_back_to_meetings_suppresses_stale_selected_view(self):
        with open(os.path.expanduser('~/.config/omarchy/plugins/achagani.zoom-notes/Widget.qml')) as fh:
            source = fh.read()
        self.assertIn('root.clearingMeeting = true', source)
        self.assertIn('next.meeting_view = ({})', source)
        self.assertIn('if (root.clearingMeeting)', source)

    def test_meeting_selection_has_pending_state(self):
        with open(os.path.expanduser('~/.config/omarchy/plugins/achagani.zoom-notes/Widget.qml')) as fh:
            source = fh.read()
        self.assertIn('root.pendingMeeting = id', source)
        self.assertIn('loadingTimeout.restart()', source)
        self.assertIn('next.meeting_view.id === root.pendingMeeting', source)

    def test_loading_feedback_and_recovery_text_exist(self):
        with open(os.path.expanduser('~/.config/omarchy/plugins/achagani.zoom-notes/Widget.qml')) as fh:
            source = fh.read()
        self.assertIn('Loading meeting…', source)
        self.assertIn('The panel will update automatically.', source)
        self.assertIn('Click it again to retry.', source)

    def test_old_detail_is_hidden_while_new_meeting_loads(self):
        with open(os.path.expanduser('~/.config/omarchy/plugins/achagani.zoom-notes/Widget.qml')) as fh:
            source = fh.read()
        self.assertIn('root.viewing && root.pendingMeeting === ""', source)

    def test_selection_shell_commands_do_not_break_qml_strings(self):
        with open(os.path.expanduser('~/.config/omarchy/plugins/achagani.zoom-notes/Widget.qml')) as fh:
            source = fh.read()
        self.assertIn('printf "%s"', source)
        self.assertNotIn('> "$HOME/.cache/omarchy-zoom-notes/selected""', source)

    def test_left_column_clips_at_layout_boundary(self):
        with open(os.path.expanduser('~/.config/omarchy/plugins/achagani.zoom-notes/Widget.qml')) as fh:
            source = fh.read()
        start = source.index('id: leftCol')
        self.assertIn('clip: true', source[start:start + 120])

    def test_status_text_is_bounded_and_elided(self):
        with open(os.path.expanduser('~/.config/omarchy/plugins/achagani.zoom-notes/Widget.qml')) as fh:
            source = fh.read()
        text_at = source.index('text: root.statusText()', source.index('id: leftCol'))
        start = source.rfind('Text {', 0, text_at)
        block = source[start:text_at + 450]
        self.assertIn('width: leftCol.width - Style.space(20)', block)
        self.assertIn('maximumLineCount: 1', block)
        self.assertIn('elide: Text.ElideRight', block)


if __name__ == '__main__':
    unittest.main()
