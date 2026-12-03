"""Kodi-free regression tests for the TVP video tokenizer route."""

import ast
import os
import pathlib
import unittest
from collections import namedtuple
from datetime import datetime, timedelta
from unittest.mock import Mock


Stream = namedtuple("Stream", "url proto mime begin")


class SimpleURL(str):
    """Minimal URL test double exposing the query property used by Libka."""
    @property
    def query(self):
        return {}


class PathArg:
    def __class_getitem__(cls, _):
        return int


def load_video_method():
    path = pathlib.Path(os.environ.get("TVP_TEST_MAIN_PATH", pathlib.Path(__file__).resolve().parents[1] / "main.py"))
    module = ast.parse(path.read_text(encoding="utf-8"))
    cls = next(node for node in module.body if isinstance(node, ast.ClassDef) and node.name == "TvpPlugin")
    func = next(node for node in cls.body if isinstance(node, ast.FunctionDef) and node.name == "video")
    func.decorator_list = []
    namespace = {
        "PathArg": PathArg,
        "Stream": Stream,
        "datetime": datetime,
        "timedelta": timedelta,
        "xbmcgui": Mock(),
        "xbmcplugin": Mock(),
        "log": lambda *args, **kwargs: None,
        "L": lambda code, fallback: fallback,
    }
    exec(compile(ast.Module(body=[func], type_ignores=[]), str(path), "exec"), namespace)
    return namespace["video"]


class VideoTokenizerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.video = staticmethod(load_video_method())

    def make_host(self, response):
        host = Mock()
        host.site.details.return_value = {"type": "video", "live_video_id": 13788556}
        host.site.jget.return_value = response
        host._item_start_time.return_value = None
        host._item_end_time.return_value = None
        host.get_stream_of_type.return_value = Stream(SimpleURL("https://example.test/stream.m3u8"), "hls", "application/x-mpegurl", None)
        host._play.return_value = "RESOLVED_PLAYBACK"
        return host

    def test_sport_event_uses_current_tokenizer_and_plays(self):
        payload = {
            "payment_type": 0, "status": "OK", "mimeType": "application/x-mpegurl",
            "formats": [{"mimeType": "application/x-mpegurl", "url": "https://example.test/stream.m3u8", "totalBitrate": 6000000}],
        }
        host = self.make_host(payload)
        self.assertEqual(self.video(host, 96525509), "RESOLVED_PLAYBACK")
        host.site.jget.assert_called_once_with("https://api.tvp.pl/tokenizer/token/96525509")
        host.get_stream_of_type.assert_called_once_with(
            payload["formats"], mimetype="application/x-mpegurl", catchup=False, live=False
        )
        host._play.assert_called_once_with(host.get_stream_of_type.return_value)

    def test_paid_status_is_not_treated_as_free_stream(self):
        host = self.make_host({"payment_type": 1, "status": "OK", "formats": []})
        host.site.jpost.return_value = {"error": "invalid_credentials"}
        host.settings.email = "test@example.invalid"
        host.settings.password = "not-a-real-password"
        self.assertIsNone(self.video(host, 96525509))
        host.site.jpost.assert_called_once()
        host._play.assert_not_called()

    def test_vod_playlist_does_not_call_sport_tokenizer(self):
        playlist = {"sources": {"HLS": [{"src": "https://example.test/vod.m3u8"}]}}
        host = self.make_host(playlist)
        self.assertIsNone(self.video(host, 12345, vod=True, paid=False))
        host.site.jget.assert_called_once_with(
            "https://vod.tvp.pl/api/products/12345/videos/playlist?platform=BROWSER&videoType=MOVIE"
        )
        host._play.assert_called_once()
        self.assertEqual(host._play.call_args.args[0].url, "https://example.test/vod.m3u8")


if __name__ == "__main__":
    unittest.main()
