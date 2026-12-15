import json
import unittest
from unittest.mock import patch
import subprocess
import tempfile
from pathlib import Path
from urllib.parse import urlparse

import build_playlist as builder


class ChannelFilterTests(unittest.TestCase):
    def test_adult_languages_and_other_filters(self):
        adult_english = {
            "id": "adult-english",
            "name": "Adult English",
            "country": "US",
            "categories": [],
        }
        adult_other = {
            "id": "adult-other",
            "name": "Adult Other",
            "country": "DE",
            "categories": [],
        }
        for channel in (adult_english, adult_other):
            with self.subTest(channel=channel):
                self.assertEqual(
                    builder.allowed_tv_channel(
                        channel,
                        stream={"language": "English"},
                        allow_all_languages=True,
                    ),
                    (True, ""),
                )

        radio = {
            "id": "adult-radio",
            "name": "Adult Radio",
            "country": "US",
            "categories": ["radio"],
        }
        self.assertFalse(
            builder.allowed_tv_channel(
                radio,
                stream={"language": "English"},
                allow_all_languages=True,
            )[0]
        )

        ukrainian = {
            "id": "adult.ua",
            "name": "Adult Channel",
            "country": "UA",
            "categories": [],
        }
        self.assertFalse(
            builder.allowed_tv_channel(
                ukrainian,
                stream={"language": "Russian"},
                allow_all_languages=True,
            )[0]
        )
        self.assertFalse(
            builder.allowed_tv_channel(
                {"id": "adult-local", "name": "Украинское ТВ", "country": "US"},
                stream={"language": "Russian"},
                allow_all_languages=True,
            )[0]
        )

    def test_regular_and_regional_english_remain_rejected(self):
        english = {
            "id": "english.local",
            "name": "English Channel",
            "country": "US",
            "categories": [],
        }
        for default_group in ("Общие", "Региональные"):
            with self.subTest(default_group=default_group):
                self.assertFalse(
                    builder.allowed_tv_channel(
                        english,
                        stream={"language": "English"},
                        allow_all_languages=(default_group == builder.ADULT_GROUP),
                    )[0]
                )

        russian = {
            "id": "russian.local",
            "name": "Русский канал",
            "country": "RU",
            "categories": [],
        }
        self.assertTrue(
            builder.allowed_tv_channel(
                russian,
                feed={"languages": ["rus"]},
            )[0]
        )

    def test_manual_adult_group_duplicates_and_invalid_urls(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "adult.m3u"
            path.write_text(
                "#EXTM3U\n"
                '#EXTINF:-1 tvg-id="" tvg-name="Adult English" '
                'tvg-language="English" group-title="Для взрослых",Adult English\n'
                "https://example.invalid/adult.m3u8\n"
                '#EXTINF:-1 tvg-id="" tvg-name="Adult Duplicate" '
                'tvg-language="Spanish" group-title="Для взрослых",Adult Duplicate\n'
                "https://example.invalid/adult.m3u8\n"
                '#EXTINF:-1 tvg-id="" tvg-name="Adult Radio" '
                'tvg-language="English" group-title="Для взрослых; Radio",Adult Radio\n'
                "https://example.invalid/radio.m3u8\n"
                '#EXTINF:-1 tvg-id="adult.ua" tvg-name="Украинский adult" '
                'tvg-language="English" group-title="Для взрослых",Украинский adult\n'
                "https://example.invalid/ukrainian.m3u8\n"
                '#EXTINF:-1 tvg-id="" tvg-name="Bad Adult" '
                'tvg-language="English" group-title="Для взрослых",Bad Adult\n'
                "not-a-url\n"
                '#EXTINF:-1 tvg-id="" tvg-name="Signed Adult" '
                'tvg-language="English" group-title="Для взрослых",Signed Adult\n'
                "https://example.invalid/adult.m3u8?access_token=secret\n",
                encoding="utf-8",
            )
            entries = []
            seen_urls = set()
            stats = builder.Counter()
            builder.add_manual_file(
                path, builder.ADULT_GROUP, entries, seen_urls, stats,
            )

        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["group"], builder.ADULT_GROUP)
        self.assertEqual(entries[0]["language"], "english")
        self.assertIn("Adult English", entries[0]["channel"]["name"])
        self.assertEqual(
            stats["Ручные списки: токенизированная/закрытая ссылка"], 1,
        )

    def test_adult_manual_duplicate_keeps_adult_group(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "adult.m3u"
            path.write_text(
                "#EXTM3U\n"
                '#EXTINF:-1 tvg-name="Adult English" '
                'tvg-language="English" group-title="Для взрослых",Adult English\n'
                "https://example.invalid/adult.m3u8\n",
                encoding="utf-8",
            )
            url = "https://example.invalid/adult.m3u8"
            entries = [{
                "channel": {"id": "existing", "name": "Existing"},
                "stream": {"title": "Existing"},
                "group": "Общие",
                "url": url,
                "quality": "",
                "source": "existing",
            }]
            builder.add_manual_file(
                path, builder.ADULT_GROUP, entries, {url}, builder.Counter(),
            )

        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["group"], builder.ADULT_GROUP)
        self.assertEqual(entries[0]["language"], "english")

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
        paths = [Path("playlist.m3u"), Path("playlist_unverified.m3u")]
        entries = []
        for path in paths:
            if path.exists():
                entries.extend(builder.parse_m3u(
                    path.read_text(encoding="utf-8-sig"),
                ))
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

    def test_sensitive_stream_urls_are_rejected(self):
        self.assertTrue(
            builder.is_sensitive_stream_url(
                "https://example.invalid/live.m3u8?access_token=secret",
            )
        )
        self.assertTrue(
            builder.is_sensitive_stream_url(
                "https://user:password@example.invalid/live.m3u8",
            )
        )
        self.assertTrue(
            builder.is_sensitive_stream_url(
                "https://fs.uplink.kz/live/channel.m3u8",
            )
        )
        self.assertFalse(
            builder.is_sensitive_stream_url(
                "https://example.invalid/live.m3u8",
            )
        )

    def test_playlist_outputs_split_verified_russian_adult_and_unverified(self):
        def item(name, group, language, status="ok", reason=""):
            return {
                "channel": {"id": name, "name": name, "country": ""},
                "stream": {"title": name, "language": language},
                "group": group,
                "url": f"https://example.invalid/{name}.m3u8",
                "quality": "",
                "source": "test",
                "language": language,
                "status": status,
                "unverified_reason": reason,
            }

        entries = [
            item("Russian", "Новости", "rus"),
            item("Foreign", "Documentary", "English"),
            item("Adult", builder.ADULT_GROUP, "Spanish"),
            item("Unknown", "Общие", ""),
            item("Dead", "Общие", "rus", status="dead"),
            item(
                "Discovery", "Познавательные", "rus",
                reason="permission not confirmed",
            ),
        ]

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            output_paths = {
                "OUT": root / "playlist.m3u",
                "RUSSIAN_OUT": root / "playlist_russian.m3u",
                "ADULT_OUT": root / "playlist_adult.m3u",
                "UNVERIFIED_OUT": root / "playlist_unverified.m3u",
            }
            with patch.multiple(builder, **output_paths):
                counts = builder.write_playlist_outputs(entries)

            def titles(path):
                parsed = builder.parse_m3u(path.read_text(encoding="utf-8"))
                return {builder.split_title(info)[0] for info, _, _ in parsed}

            self.assertEqual(counts["main"], 2)
            self.assertEqual(counts["russian"], 1)
            self.assertEqual(counts["adult"], 1)
            self.assertEqual(counts["unverified"], 4)
            self.assertEqual(titles(output_paths["OUT"]), {"Russian", "Adult"})
            self.assertEqual(titles(output_paths["RUSSIAN_OUT"]), {"Russian"})
            self.assertEqual(titles(output_paths["ADULT_OUT"]), {"Adult"})
            self.assertEqual(
                titles(output_paths["UNVERIFIED_OUT"]),
                {"Foreign", "Unknown", "Dead", "Discovery"},
            )

    def test_m3u_validator_rejects_signed_urls(self):
        with self.assertRaises(ValueError):
            builder.validate_m3u([
                "#EXTM3U",
                '#EXTINF:-1 group-title="Новости",Channel',
                "#EXTGRP:Новости",
                "https://example.invalid/live.m3u8?token=secret",
            ])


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
