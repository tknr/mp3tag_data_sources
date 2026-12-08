import contextlib
from argparse import Namespace
import io
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
import urllib.error
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "helper"), str(ROOT / "tools")]
import beatport_helper as h
import build_sources as b
import manage_install as m


class FakeClient:
    username = "fixture-user"
    def __init__(self):
        self.calls = []
        self.release = {"id": 10001, "slug": "fixture-release", "name": "日本語 Release", "artists": [{"name": "Test Artist"}],
                        "label": {"name": "Perlon", "id": 5}, "catalog_number": "PERLON037", "new_release_date": "2025-01-02",
                        "track_count": 1, "upc": "1234", "image": {"uri": "https://example.invalid/art.jpg", "dynamic_uri": "https://example.invalid/{w}x{h}.jpg"}}
        self.track = {"id": 20001, "slug": "fixture-track", "name": "Fixture (feat. Guest)", "mix_name": "Original Mix", "artists": [{"name": "Test Artist"}],
                      "genre": {"name": "House"}, "sub_genre": {"name": "Deep House"}, "bpm": 124, "key": {"name": "A Minor"}, "length_ms": 360000,
                      "number": 1, "release": self.release, "isrc": "TEST00000001"}
    def get(self, path, **params):
        self.calls.append((path, params))
        return {"/catalog/search": {"results": [self.release if params.get("type") == "releases" else self.track]},
                "/catalog/releases/10001/": self.release,
                "/catalog/releases/10001/tracks/": {"results": [{"id": 20001}]},
                "/catalog/tracks/20001/": self.track}[path]


class HTTPTests(unittest.TestCase):
    def setUp(self):
        self.client = FakeClient()
        self.server = h.LocalHTTPServer(("127.0.0.1", 0), h.make_handler(h.Service(self.client)))
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    def tearDown(self):
        self.server.shutdown(); self.server.server_close(); self.thread.join(2)
    def get(self, path, headers=None):
        req = urllib.request.Request(self.url + path, headers=headers or {})
        with self.opener.open(req, timeout=3) as response:
            return json.load(response)
    def test_health(self):
        self.assertEqual(self.get("/health"), {"ok": True, "version": h.VERSION, "logged_in": True})
    def test_search_release_and_cache(self):
        path = "/search/releases?q=Test+Artist"
        result = self.get(path)
        self.assertEqual(result["results"][0]["name"], "日本語 Release")
        self.assertEqual(result["query"], "Test Artist")
        self.assertEqual(self.get(path), result)
        self.assertEqual(len(self.client.calls), 1)
    def test_track_search(self):
        row = self.get("/search/tracks?q=Fixture")["results"][0]
        self.assertEqual((row["bpm"], row["key_camelot_padded"], row["genre_full"]), ("124", "08A", "House / Deep House"))
    def test_release_and_artwork(self):
        data = self.get("/release/10001")
        self.assertEqual(data["release"]["catalog_nolabel"], "037")
        self.assertEqual(data["release"]["cover_1400"], "https://example.invalid/1400x1400.jpg")
        self.assertEqual(data["tracks"][0]["number_padded"], "01")
        self.assertEqual(data["tracks"][0]["title_no_original"], "Fixture (feat. Guest)")
        self.assertEqual(data["tracks"][0]["artists_comma"], "Test Artist, Guest")
        self.assertEqual(data["tracks"][0]["isrc"], "TEST00000001")
    def test_direct_track_and_urls(self):
        self.assertEqual(self.get("/track/20001"), self.get("/lookup?url=https%3A%2F%2Fwww.beatport.com%2Ftrack%2Ffixture-track%2F20001"))
        self.assertEqual(self.get("/release/10001"), self.get("/lookup?url=https%3A%2F%2Fwww.beatport.com%2Frelease%2Ffixture-release%2F10001"))
    def test_unknown_endpoint(self):
        with self.assertRaises(urllib.error.HTTPError) as e:
            self.get("/invalid")
        self.assertEqual(e.exception.code, 404)
    def test_host_and_origin_rejected(self):
        for headers in ({"Host": "example.invalid"}, {"Origin": "https://example.invalid"}, {"Sec-Fetch-Site": "cross-site"}):
            with self.assertRaises(urllib.error.HTTPError) as e:
                self.get("/health", headers)
            self.assertEqual(e.exception.code, 403)
    def test_idle_does_not_stop_active_work(self):
        with patch.object(h, "mp3tag_running", return_value=False):
            with self.server.activity_lock:
                self.server.active = 1
                self.server.last_activity = time.monotonic() - 10
            watcher = threading.Thread(target=h._watch_mp3tag, args=(self.server, .02, .02), daemon=True)
            watcher.start(); time.sleep(.08)
            self.assertTrue(self.thread.is_alive())
            with self.server.activity_lock:
                self.server.active = 0
            watcher.join(2); self.thread.join(2)
            self.assertFalse(self.thread.is_alive())


class PortTests(unittest.TestCase):
    def test_settings_and_parser_unchanged(self):
        source = ROOT / "beatport-scripts"
        with tempfile.TemporaryDirectory() as td, contextlib.redirect_stdout(io.StringIO()):
            b.build(19876, td)
            generated = Path(td)
            self.assertEqual(sorted(p.name for p in source.iterdir()), sorted(p.name for p in generated.iterdir()))
            self.assertEqual(len(list(generated.glob("*.src"))), 13)
            self.assertEqual(len(list(generated.glob("*.inc"))), 4)
            for p in generated.iterdir():
                text = p.read_text(encoding="utf-8")
                self.assertNotIn("https://127.0.0.1", text)
                self.assertEqual(text.replace(":19876/", ":9787/"), (source / p.name).read_text(encoding="utf-8"))
                if p.suffix == ".src":
                    inc = next(line.partition("=")[2] for line in text.splitlines() if line.startswith("[Include]="))
                    self.assertTrue((generated / inc).is_file())
                if p.suffix == ".settings":
                    self.assertEqual(json.loads(text)["key"], "SettingBeatportHelper")
    def test_secret_passed_stdin_not_argv(self):
        with patch.object(h.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, "", "")) as run:
            h.SecretStore().set("example", "account", "fake-password")
            self.assertNotIn("fake-password", run.call_args.args[0])
            self.assertEqual(run.call_args.kwargs["input"], "fake-password")
    def test_secret_lookup_and_clear(self):
        with patch.object(h.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, "dummy-token\n", "")):
            self.assertEqual(h.SecretStore().get("example", "account"), "dummy-token")
            h.SecretStore().delete("example", "account")
        with patch.object(h.subprocess, "run", return_value=subprocess.CompletedProcess([], 1, "", "")):
            self.assertIsNone(h.SecretStore().get("example", "missing"))
    def test_config_mode(self):
        with tempfile.TemporaryDirectory() as td, patch.object(h, "APP_DIR", td), patch.object(h, "CONFIG_PATH", td + "/config.json"):
            h.save_config({"username": "fixture"})
            self.assertEqual(h.load_config(), {"username": "fixture"})
            self.assertEqual(os.stat(h.CONFIG_PATH).st_mode & 0o777, 0o600)
    def test_detect_wine_prefix(self):
        with tempfile.TemporaryDirectory() as td:
            prefix = Path(td)
            expected = prefix / "drive_c/users/test/AppData/Roaming/Mp3tag/data/sources"
            expected.mkdir(parents=True)
            self.assertEqual(m.detect_sources(prefix), expected)
            (prefix / "drive_c/users/other/AppData/Roaming/mp3tag/data").mkdir(parents=True)
            with self.assertRaises(RuntimeError):
                m.detect_sources(prefix)
    def test_explicit_sources_symlink(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            alias = base / ".wine64/drive_c/users/tknr/AppData/Roaming/Mp3tag/data/sources"
            alias.parent.mkdir(parents=True)
            target = base / "src/git/mp3tag_data_sources"
            target.mkdir(parents=True)
            alias.symlink_to(os.path.relpath(target, alias.parent), target_is_directory=True)
            args = Namespace(sources_dir=str(alias), wine_prefix=None)
            self.assertEqual(m.sources_path(args, {}), target.resolve())
            self.assertTrue(alias.is_symlink())

    def test_data_and_sources_symlinks(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            data = base / "portable/data"
            data.parent.mkdir()
            real_data = base / "config-folder"
            real_data.mkdir()
            data.symlink_to(real_data, target_is_directory=True)
            args = Namespace(sources_dir=str(data / "sources"), wine_prefix=None)
            self.assertEqual(m.sources_path(args, {}), real_data / "sources")
            target = base / "actual-tag-sources"
            target.mkdir()
            (real_data / "sources").symlink_to(target, target_is_directory=True)
            self.assertEqual(m.sources_path(args, {}), target)

    def test_detect_sources_symlink_and_deduplicate(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            prefix = base / ".wine64"
            target = base / "shared-tag-sources"
            target.mkdir()
            for name in ("tknr", "other"):
                data = prefix / f"drive_c/users/{name}/AppData/Roaming/Mp3tag/Data"
                data.mkdir(parents=True)
                (data / "Sources").symlink_to(target, target_is_directory=True)
            self.assertEqual(m.detect_sources(prefix), target)
            self.assertEqual(m.sources_path(Namespace(sources_dir=None, wine_prefix=str(prefix)), {}), target)
            with patch.dict(os.environ, {"WINEPREFIX": str(prefix)}):
                self.assertEqual(m.sources_path(Namespace(sources_dir=None, wine_prefix=None), {}), target)

    def test_registered_symlink_target_can_be_reused(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            target = base / "shared-tag-sources"
            target.mkdir()
            alias = base / "data/sources"
            alias.parent.mkdir()
            alias.symlink_to(target, target_is_directory=True)
            state = {"sources_dir": str(target)}
            for path in (None, str(alias), str(target)):
                self.assertEqual(m.sources_path(Namespace(sources_dir=path, wine_prefix=None), state), target)
            other = base / "other-sources"
            other.mkdir()
            alias.unlink()
            alias.symlink_to(other, target_is_directory=True)
            with self.assertRaisesRegex(RuntimeError, "different Sources folder"):
                m.sources_path(Namespace(sources_dir=str(alias), wine_prefix=None), state)
            self.assertEqual(m.sources_path(Namespace(sources_dir=None, wine_prefix=None), state), target)

    def test_alias_to_standard_layout(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            target = base / "data/sources"
            target.mkdir(parents=True)
            alias = base / "my-tag-sources"
            alias.symlink_to(target, target_is_directory=True)
            self.assertEqual(m.sources_path(Namespace(sources_dir=str(alias), wine_prefix=None), {}), target)

    def test_invalid_sources_destinations(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            alias = base / "data/sources"
            alias.parent.mkdir()
            unrelated = base / "unrelated"
            unrelated.mkdir()
            with self.assertRaisesRegex(RuntimeError, "data/sources"):
                m.sources_path(Namespace(sources_dir=str(unrelated), wine_prefix=None), {})
            args = Namespace(sources_dir=str(alias), wine_prefix=None)
            self.assertEqual(m.sources_path(args, {}), alias)
            alias.symlink_to(base / "missing", target_is_directory=True)
            with self.assertRaisesRegex(RuntimeError, "symlink is broken"):
                m.sources_path(args, {})
            self.assertFalse((base / "missing").exists())
            alias.unlink()
            alias.write_text("not a directory")
            with self.assertRaisesRegex(RuntimeError, "not a directory"):
                m.sources_path(args, {})
            alias.unlink()
            alias.symlink_to(alias)
            with self.assertRaises((RuntimeError, OSError)):
                m.sources_path(args, {})

    def test_unit_config(self):
        units = m.units_for(19876)
        self.assertIn("ListenStream=127.0.0.1:19876", units[m.SOCKET])
        self.assertIn("--port 19876 serve --with-mp3tag", units[m.SERVICE])
        self.assertIn("WantedBy=sockets.target", units[m.SOCKET])
    def test_install_upgrade_uninstall_with_mock_user_manager(self):
        with tempfile.TemporaryDirectory() as td, contextlib.ExitStack() as stack, contextlib.redirect_stdout(io.StringIO()):
            base = Path(td)
            app = base / "app"; cfg = base / "config"; units = base / "units"
            target = base / "portable" / "data" / "sources"
            target.mkdir(parents=True)
            other = target / "Other.source"; other.write_text("keep")
            original = target / "Beatport Helper_Direct.inc"; original.write_text("old custom script")
            for key, value in {"APP": app, "CONFIG": cfg, "STATE": cfg / "installation.json", "UNITS": units, "HELPER": app / "beatport_helper.py"}.items():
                stack.enter_context(patch.object(m, key, value))
            for name in ("require_session", "require_dependencies", "ctl", "health"):
                stack.enter_context(patch.object(m, name))
            with socket.socket() as probe:
                probe.bind(("127.0.0.1", 0)); port = probe.getsockname()[1]
            args = Namespace(sources_dir=str(target), wine_prefix=None, port=port, skip_login=True, relogin=False)
            m.install(args)
            self.assertTrue(m.HELPER.is_file())
            self.assertEqual(m.read_json(m.STATE)["port"], port)
            self.assertEqual(len(m.read_json(m.STATE)["files"]), 45)
            self.assertEqual(list((app / "backups").glob("*/Beatport Helper_Direct.inc"))[0].read_text(), "old custom script")
            # Reinstall with the same path and port; then edit one file.
            m.install(args)
            original.write_text("new custom edit")
            m.uninstall(Namespace(purge_credentials=False, keep_credentials=True))
            self.assertFalse(m.STATE.exists())
            self.assertFalse(m.HELPER.exists())
            self.assertEqual(original.read_text(), "new custom edit")
            self.assertEqual(other.read_text(), "keep")
            self.assertEqual(set(p.name for p in target.iterdir()), {original.name, other.name})

    def test_install_reinstall_uninstall_through_sources_symlink(self):
        with tempfile.TemporaryDirectory() as td, contextlib.ExitStack() as stack, contextlib.redirect_stdout(io.StringIO()):
            base = Path(td)
            app = base / "app"; cfg = base / "config"; units = base / "units"
            alias = base / ".wine64/drive_c/users/tknr/AppData/Roaming/Mp3tag/data/sources"
            alias.parent.mkdir(parents=True)
            target = base / "mp3tag_data_sources"
            target.mkdir()
            alias.symlink_to(target, target_is_directory=True)
            unrelated = target / "Other.src"; unrelated.write_text("keep")
            original = target / "Beatport Helper_Direct.inc"; original.write_text("old custom script")
            for key, value in {"APP": app, "CONFIG": cfg, "STATE": cfg / "installation.json", "UNITS": units, "HELPER": app / "beatport_helper.py"}.items():
                stack.enter_context(patch.object(m, key, value))
            for name in ("require_session", "require_dependencies", "ctl", "health"):
                stack.enter_context(patch.object(m, name))
            with socket.socket() as probe:
                probe.bind(("127.0.0.1", 0)); port = probe.getsockname()[1]
            args = Namespace(sources_dir=str(alias), wine_prefix=None, port=port, skip_login=True, relogin=False)
            m.install(args)
            state = m.read_json(m.STATE)
            self.assertEqual(state["sources_dir"], str(target))
            self.assertEqual(len(state["files"]), 45)
            self.assertTrue(all((alias / name).is_file() for name in state["files"]))
            self.assertEqual(list((app / "backups").glob("*/Beatport Helper_Direct.inc"))[0].read_text(), "old custom script")
            args.sources_dir = None
            m.install(args)
            original.write_text("edited after install")
            # Retarget the alias: uninstall must still operate on the recorded directory.
            other = base / "other-target"; other.mkdir()
            alias.unlink(); alias.symlink_to(other, target_is_directory=True)
            sentinel = other / "Beatport Helper_Direct.inc"
            sentinel.write_bytes((target / "Beatport Helper#TRACK Search by Title.src").read_bytes())
            sentinel = sentinel.rename(other / "Beatport Helper#TRACK Search by Title.src")
            self.assertEqual(m.digest(sentinel.read_bytes()), state["files"][sentinel.name])
            m.uninstall(Namespace(purge_credentials=False, keep_credentials=True))
            self.assertTrue(alias.is_symlink())
            self.assertTrue(sentinel.is_file())
            self.assertFalse(m.STATE.exists())
            self.assertEqual(original.read_text(), "edited after install")
            self.assertEqual(unrelated.read_text(), "keep")
            self.assertEqual(set(p.name for p in target.iterdir()), {original.name, unrelated.name})

    def test_socket_activation_fd3(self):
        # Emulate the systemd LISTEN_PID / LISTEN_FDS contract, with an actual socket.
        with socket.socket() as parent:
            parent.bind(("127.0.0.1", 0)); parent.listen()
            port = parent.getsockname()[1]
            code = """import os, sys
fd = int(sys.argv[1]); os.dup2(fd, 3, inheritable=True)
if fd != 3: os.close(fd)
os.environ['LISTEN_PID'] = str(os.getpid()); os.environ['LISTEN_FDS'] = '1'
os.execv(sys.executable, [sys.executable, sys.argv[2], '--port', sys.argv[3], 'serve'])
"""
            with tempfile.TemporaryDirectory() as td:
                env = dict(os.environ, HOME=td)
                child = subprocess.Popen([sys.executable, "-c", code, str(parent.fileno()), str(ROOT / "helper/beatport_helper.py"), str(port)], pass_fds=(parent.fileno(),), env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
                try:
                    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
                    with opener.open(f"http://127.0.0.1:{port}/health", timeout=4) as response:
                        self.assertEqual(json.load(response)["version"], h.VERSION)
                finally:
                    child.terminate(); child.communicate(timeout=5)


if __name__ == "__main__":
    unittest.main(verbosity=2)
