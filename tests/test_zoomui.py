import json, os, sys, tempfile, unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import zoomui


class FakeWS:
    upgrades = 0
    def __init__(self, host, port, path):
        type(self).upgrades += 1
        self.path = path
        self.closed = False
    def call(self, msg_id, method, params=None, session=None):
        if self.closed:
            raise RuntimeError("closed")
        if method == "Target.getTargets":
            return {"result": {"targetInfos": [{"targetId": "page-1", "type": "page", "url": "https://app.zoom.us/wc/123/join"}]}}
        if method == "Target.attachToTarget":
            return {"result": {"sessionId": "session-1"}}
        if method == "Runtime.evaluate":
            value = {"inCall": True, "names": ["Demo Speaker"], "title": "Demo", "speaking": ""}
            return {"result": {"result": {"value": value}}}
        raise AssertionError(method)
    def close(self):
        self.closed = True


class ZoomConnectionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.port_file = os.path.join(self.tmp.name, "DevToolsActivePort")
        with open(self.port_file, "w") as fh:
            fh.write("42455\n/devtools/browser/guid-a\n")
        self.patches = [
            mock.patch.object(zoomui, "PORT_FILE", self.port_file),
            mock.patch.object(zoomui, "CONNECTION_LOG", os.path.join(self.tmp.name, "connections.log")),
            mock.patch.object(zoomui, "WS", FakeWS),
        ]
        for p in self.patches:
            p.start()
        FakeWS.upgrades = 0
        self.pages = []
        self.page_patch = mock.patch.object(zoomui, "zoom_window_present", side_effect=lambda: bool(self.pages))
        self.page_patch.start()
        self.target = {"targetId": "page-1", "type": "page", "url": "https://app.zoom.us/wc/123/join"}

    def tearDown(self):
        self.page_patch.stop()
        for p in reversed(self.patches):
            p.stop()
        self.tmp.cleanup()

    def test_idle_pages_never_open_websocket(self):
        client = zoomui.Client()
        for _ in range(10):
            state = client.evaluate()
        self.assertEqual(FakeWS.upgrades, 0)
        self.assertFalse(state["cdp"]["connected"])

    def test_live_page_reuses_one_websocket(self):
        self.pages.append(self.target)
        client = zoomui.Client()
        first = client.evaluate()
        second = client.evaluate()
        self.assertEqual(FakeWS.upgrades, 1)
        self.assertTrue(first["in_call"] and second["in_call"])
        self.assertEqual(client.browser_id, "/devtools/browser/guid-a")

    def test_disconnect_gets_one_bounded_reconnect(self):
        self.pages.append(self.target)
        client = zoomui.Client()
        client.evaluate()
        client.fail(RuntimeError("socket closed"))
        paused = client.evaluate()
        self.assertIn("reconnect", paused["error"])
        self.assertEqual(FakeWS.upgrades, 1)
        client.retry_after = 0
        client.evaluate()
        self.assertEqual(FakeWS.upgrades, 2)
        self.assertEqual(client.connects, 2)

    def test_new_browser_guid_gets_new_socket(self):
        self.pages.append(self.target)
        client = zoomui.Client()
        client.evaluate()
        client.close("test")
        with open(self.port_file, "w") as fh:
            fh.write("42455\n/devtools/browser/guid-b\n")
        client.evaluate()
        self.assertEqual(FakeWS.upgrades, 2)
        self.assertEqual(client.browser_id, "/devtools/browser/guid-b")

    def test_page_disappearance_closes_after_grace(self):
        self.pages.append(self.target)
        client = zoomui.Client()
        client.evaluate()
        self.pages.clear()
        client.last_live = 0
        state = client.evaluate()
        self.assertFalse(state["cdp"]["connected"])
        self.assertEqual(client.disconnects, 1)


if __name__ == "__main__":
    unittest.main()
