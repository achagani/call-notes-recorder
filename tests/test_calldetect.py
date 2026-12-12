import json, os, sys, tempfile, unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import calldetect as cd

CFG = cd.config()
MIC = '''Source Output #1096
\tSource: 128
\t\tapplication.process.id = "98510"
\t\tapplication.process.binary = "ffmpeg"
\t\tmedia.name = "record"
'''
PLAY = '''Sink Input #1118
\tCorked: no
\t\tapplication.process.id = "99062"
\t\tapplication.process.binary = "pacat"
'''


def window(title, klass="firefox"):
    return {"title": title, "class": klass, "initialClass": klass}


class DetectorTests(unittest.TestCase):
    def test_parse_mic(self):
        self.assertEqual(cd.parse_streams(MIC), [{"index": 1096, "binary": "ffmpeg", "pid": "98510"}])

    def test_parse_play(self):
        self.assertEqual(cd.parse_streams(PLAY)[0]["binary"], "pacat")

    def test_parse_empty(self):
        self.assertEqual(cd.parse_streams(""), [])

    def test_zoom_native(self):
        self.assertEqual(cd.app_for_binary("zoom", [], CFG), "zoom")

    def test_ignored(self):
        self.assertEqual(cd.app_for_binary("voxtype", [], CFG), "")

    def test_meet_browser(self):
        self.assertEqual(cd.app_for_binary("firefox", [window("Weekly sync - Google Meet")], CFG), "meet")

    def test_non_call_browser(self):
        self.assertEqual(cd.app_for_binary("firefox", [window("YouTube")], CFG), "")

    def test_unrelated_browser_window(self):
        wins = [window("Weekly sync - Google Meet", "firefox")]
        self.assertEqual(cd.app_for_binary("chrome", wins, CFG), "")

    def test_zoom_web_app(self):
        self.assertEqual(cd.app_for_binary("chrome", [window("Zoom", "app.zoom.us")], CFG), "zoom")

    def test_unknown_native(self):
        self.assertEqual(cd.app_for_binary("signal-desktop", [], CFG), "other")

    def test_title_keeps_meeting_name(self):
        wins = [window("*Weekly sync - Google Meet - Mozilla Firefox")]
        self.assertEqual(cd.title_for_app("meet", wins, CFG, "firefox"), "Weekly sync")

    def test_title_meet_prefix(self):
        self.assertEqual(cd.clean_title("Meet – abc-defg-hij"), "abc-defg-hij")

    def test_stale_error_does_not_emit_call(self):
        with tempfile.TemporaryDirectory() as tmp:
            call = os.path.join(tmp, "call.json")
            with mock.patch.object(cd, "CALL_FILE", call), mock.patch.object(cd, "detect", side_effect=OSError("pactl missing")):
                with self.assertRaises(SystemExit):
                    cd.main()
            with open(call) as fh:
                self.assertFalse(json.load(fh)["call"])

    def test_zoom_adapter_has_priority(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = os.path.join(tmp, "state.json")
            call = os.path.join(tmp, "call.json")
            cfg = dict(CFG, zoompage_start_polls=1)
            def fake_run(args):
                if args[:2] == ["hyprctl", "clients"]:
                    return "[]"
                if args[-1] == "source-outputs":
                    return MIC.replace("ffmpeg", "pacat")
                if args[-1] == "sink-inputs":
                    return PLAY
                if args[-1] == "get-default-sink":
                    return "sink"
                return "source"
            with mock.patch.object(cd, "STATE_FILE", state), mock.patch.object(cd, "CALL_FILE", call),                  mock.patch.object(cd, "LASTGOOD", os.path.join(tmp, "last.json")),                  mock.patch.object(cd, "config", return_value=cfg),                  mock.patch.object(cd, "zoompage_state", return_value={"in_call": True, "title": "Weekly sync"}),                  mock.patch.object(cd, "run", side_effect=fake_run):
                context = cd.detect()
            self.assertEqual((context["call"], context["app"], context["reason"]), (True, "zoom", "zoompage"))
            self.assertEqual(context["title"], "Weekly sync")

    def test_graph_requires_configured_polls(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = dict(CFG, graph_start_polls=2)
            def fake_run(args):
                if args[:2] == ["hyprctl", "clients"]:
                    return "[]"
                if args[-1] == "source-outputs":
                    return MIC.replace("ffmpeg", "pacat")
                if args[-1] == "sink-inputs":
                    return PLAY
                if args[-1] == "get-default-sink":
                    return "sink"
                return "source"
            with mock.patch.object(cd, "STATE_FILE", os.path.join(tmp, "state.json")),                  mock.patch.object(cd, "CALL_FILE", os.path.join(tmp, "call.json")),                  mock.patch.object(cd, "config", return_value=cfg),                  mock.patch.object(cd, "zoompage_state", return_value={}),                  mock.patch.object(cd, "run", side_effect=fake_run):
                first = cd.detect()
                second = cd.detect()
            self.assertFalse(first["call"])
            self.assertTrue(second["call"])
            self.assertEqual(second["reason"], "graph")

    def test_zoom_counter_survives_competing_graph_stream(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = dict(CFG, zoompage_start_polls=3, graph_start_polls=4)
            def fake_run(args):
                if args[:2] == ["hyprctl", "clients"]:
                    return "[]"
                if args[-1] == "source-outputs":
                    return MIC
                if args[-1] == "sink-inputs":
                    return PLAY.replace("pacat", "ffmpeg")
                if args[-1] == "get-default-sink":
                    return "sink"
                return "source"
            with mock.patch.object(cd, "STATE_FILE", os.path.join(tmp, "state.json")),                  mock.patch.object(cd, "CALL_FILE", os.path.join(tmp, "call.json")),                  mock.patch.object(cd, "LASTGOOD", os.path.join(tmp, "last.json")),                  mock.patch.object(cd, "config", return_value=cfg),                  mock.patch.object(cd, "zoompage_state", return_value={"in_call": True, "title": "Weekly sync"}),                  mock.patch.object(cd, "run", side_effect=fake_run):
                cd.detect(); cd.detect(); third = cd.detect()
            self.assertEqual(third["reason"], "zoompage")
            self.assertEqual(third["app"], "zoom")

    def test_native_app_does_not_inherit_zoom_window(self):
        self.assertEqual(cd.app_for_binary("signal-desktop", [window("Zoom", "zoom")], CFG), "other")

    def test_meet_title_outranks_idle_zoom_web_app(self):
        wins = [window("Meet - kvt-iczf-jyh - Google Chrome", "google-chrome"),
                window("Zoom", "app.zoom.us")]
        self.assertEqual(cd.app_for_binary("chrome", wins, CFG), "meet")

    def test_meet_title_outranks_extensions_page(self):
        wins = [window("Extensions - Record Google Meet: AI Note Taker - Google Chrome", "google-chrome"),
                window("Meet - kvt-iczf-jyh - Google Chrome", "google-chrome")]
        self.assertEqual(cd.title_for_app("meet", wins, CFG, "chrome"), "kvt-iczf-jyh")


if __name__ == "__main__":
    unittest.main()
