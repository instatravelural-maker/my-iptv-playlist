import json
import unittest
from unittest.mock import patch
import subprocess
from pathlib import Path
from urllib.parse import urlparse

import build_playlist as builder


class ChannelFilterTests(unittest.TestCase):
    def test_russian_kazakh_channel_is_allowed(self):
        channel = {"id": "test.kz", "name": "Канал", "country": "KZ"}
        self.assertEqual(
            builder.allowed_tv_channel(channel, feed={"languages": ["rus"]}),
            (True, ""),
        )
        self.assertEqual(builder.excluded_country(channel, channel["id"]), "")

    def test_belarusian_and_israeli_russian_channels_are_allowed(self):
        for country in ("BY", "IL"):
            with self.subTest(country=country):
                channel = {"id": "test." + country.lower(), "name": "Канал",
                           "country": country}
                self.assertEqual(
                    builder.allowed_tv_channel(channel, feed={"languages": ["ru"]}),
                    (True, ""),
                )

    def test_ukrainian_channel_is_excluded_even_when_russian(self):
        channel = {"id": "test.ua", "name": "Канал", "country": "UA"}
        self.assertFalse(
            builder.allowed_tv_channel(channel, feed={"languages": ["rus"]})[0]
        )
        self.assertEqual(
            builder.allowed_tv_channel(
                {"id": "local", "name": "Украинское ТВ"},
                feed={"languages": ["rus"]},
            )[0],
            False,
        )
        self.assertEqual(
            builder.allowed_tv_channel(
                {"id": "local", "name": "Канал"},
                feed={"id": "Ukraine", "languages": ["rus"]},
            )[0],
            False,
        )
        self.assertEqual(builder.excluded_country(channel_id="pes-ua"), "Украина")

    def test_radio_is_not_allowed_but_russian_music_tv_is(self):
        self.assertFalse(
            builder.allowed_tv_channel(
                {"id": "radio", "name": "Radio Example", "country": "RU"},
                feed={"languages": ["rus"]},
            )[0]
        )
        self.assertFalse(
            builder.allowed_tv_channel(
                {"id": "mislabelled-tv", "name": "Обычное название"},
                {"url": "https://example.invalid/rufm/live.m3u8"},
                {"languages": ["rus"]},
            )[0]
        )
        music = {"id": "music-tv", "name": "Музыкальный телеканал",
                 "country": "KZ", "categories": ["music"]}
        self.assertTrue(
            builder.allowed_tv_channel(music, feed={"languages": ["rus"]})[0]
        )
        self.assertTrue(
            builder.validate_m3u([
                "#EXTM3U",
                '#EXTINF:-1 tvg-name="Музыкальный телеканал" '
                'group-title="Музыкальные телеканалы",Музыкальный телеканал',
                "#EXTGRP:Музыкальные телеканалы",
                "https://example.invalid/live.m3u8",
            ])
            is None
        )

    def test_existing_belarusian_entries_remain_and_known_bad_entries_are_removed(self):
        playlist = Path("playlist.m3u").read_text(encoding="utf-8-sig")
        entries = list(builder.parse_m3u(playlist))
        titles = [builder.split_title(info)[0] for info, _extras, _url in entries]
        urls = [url for _info, _extras, url in entries]
        self.assertIn("Беларусь 1", titles)
        self.assertNotIn("Вести FM", titles)
        self.assertFalse(any(builder.RADIO_URL_RE.search(urlparse(url).path)
                             for url in urls))
        self.assertFalse(any(builder.excluded_country(channel_id=builder.get_attribute(info, "tvg-id"))
                             for info, _extras, _url in entries))

    def test_country_does_not_confirm_russian_language(self):
        self.assertFalse(
            builder.allowed_tv_channel(
                {"id": "local.ru", "name": "Local", "country": "RU"}
            )[0]
        )


class MediaCheckTests(unittest.TestCase):
    def test_video_without_video_track_is_rejected(self):
        result = subprocess.CompletedProcess(
            args=[], returncode=0, stdout=json.dumps({"streams": []}), stderr="",
        )
        with patch.object(builder.shutil, "which", side_effect=["ffprobe", "ffmpeg"]), \
                patch.object(builder.subprocess, "run", return_value=result):
            self.assertEqual(
                builder.probe_video_decode("https://example.invalid/live"),
                {"status": "no_video", "details": "no video track present"},
            )

    def test_video_without_audio_track_is_rejected(self):
        payload = {
            "streams": [{"index": 0, "codec_type": "video"}],
            "packets": [{"stream_index": 0, "size": 100}],
        }
        result = subprocess.CompletedProcess(
            args=[], returncode=0, stdout=json.dumps(payload), stderr="",
        )
        with patch.object(builder.shutil, "which", return_value="ffprobe"), \
                patch.object(builder.subprocess, "run", return_value=result):
            self.assertEqual(
                builder.probe_audio_track("https://example.invalid/live")["status"],
                "no_audio",
            )

    def test_early_stream_termination_fails_stability_window(self):
        self.assertEqual(
            builder.stability_probe_result(
                0, "out_time_us=150000000\nprogress=end\n", 151, 300,
            ),
            "unstable",
        )
        self.assertEqual(
            builder.stability_probe_result(
                0, "out_time_us=300000000\nprogress=end\n", 301, 300,
            ),
            "ok",
        )

    def test_existing_unverified_channel_is_retained_but_new_one_is_not(self):
        self.assertTrue(
            builder.should_retain_unverified(
                "stability_unverified", "https://example.invalid/old", {
                    "https://example.invalid/old",
                },
            )
        )
        self.assertFalse(
            builder.should_retain_unverified(
                "unstable", "https://example.invalid/old", {
                    "https://example.invalid/old",
                },
            )
        )
        self.assertFalse(
            builder.should_retain_unverified(
                "unverified", "https://example.invalid/new", set(),
            )
        )


class RequiredBrandTests(unittest.TestCase):
    def test_required_brands_are_recognized_without_substitution(self):
        cases = {
            "Discovery Channel": "Discovery Channel",
            "Investigation Discovery": "Investigation Discovery (ID)",
            "National Geographic": "National Geographic",
            "Nat Geo Wild": "Nat Geo Wild",
        }
        for name, expected in cases.items():
            with self.subTest(name=name):
                self.assertEqual(
                    builder.discovery_brand({"name": name}), expected,
                )


if __name__ == "__main__":
    unittest.main()
