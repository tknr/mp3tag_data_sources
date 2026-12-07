"""Offline authentication regressions; no real accounts, tokens or network calls."""
import contextlib
import io
import json
import socket
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from argparse import Namespace
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "helper"), str(ROOT / "tools")]
import beatport_helper as h
import manage_install as m


class FakeKeyring:
    def __init__(self):
        self.values = {}
    def get(self, service, user):
        return self.values.get((service, user))
    def set(self, service, user, secret):
        self.values[service, user] = secret
    def delete(self, service, user):
        self.values.pop((service, user), None)


def http_error(status, body=b"", headers=None):
    return urllib.error.HTTPError(h.API_BASE + "/auth/login/", status, "fixture", headers or {}, io.BytesIO(body))


def response(data, headers=None):
    r = io.BytesIO(json.dumps(data).encode())
    r.headers = headers or {}
    return r


class AuthTests(unittest.TestCase):
    def setUp(self):
        self.stack = contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        self.temp = self.stack.enter_context(tempfile.TemporaryDirectory())
        self.stack.enter_context(patch.object(h, "APP_DIR", self.temp))
        self.stack.enter_context(patch.object(h, "CONFIG_PATH", self.temp + "/config.json"))
        self.kc = FakeKeyring()
        self.client = h.BeatportClient(self.kc)
        self.data = {"access_token": "fixture.access", "refresh_token": "fixture.refresh", "expires_in": 600, "token_type": "Bearer"}

    def import_token(self, result=None):
        with patch.object(self.client, "_catalog_get", return_value=result if result is not None else {"tracks": []}) as catalog:
            self.client.import_token("fixture-user", self.data, client_id="fixture-client")
            catalog.assert_called_once_with("/catalog/search", "fixture.access", q="house", type="tracks", per_page=1)

    def test_403_error_classification_no_sensitive_body(self):
        msg = h.login_error_message(http_error(403, b'{"detail":"Incorrect username or password.","secret":"not-for-output"}'))
        self.assertIn("server rejected credentials", msg)
        self.assertNotIn("not-for-output", msg)
        self.assertIn("web security challenge", h.login_error_message(http_error(403, headers={"cf-mitigated": "challenge"})))
        self.assertIn("access refused", h.login_error_message(http_error(403, b"private body")))
        self.assertIn("rate limited", h.login_error_message(http_error(429)))

    def test_password_http_403_is_reported_at_login_stage(self):
        opener = Mock()
        opener.open.side_effect = http_error(403, b'{"detail":"Incorrect username or password."}')
        with patch.object(h.urllib.request, "build_opener", return_value=opener), patch.object(self.client, "_client_id", return_value="fixture-client"):
            with self.assertRaises(h.BeatportError) as e:
                self.client.login("fixture-user", "fixture-password", persist=False)
            self.assertEqual(e.exception.status, 403)
            self.assertIn("/auth/login/", str(e.exception))
            self.assertEqual(opener.open.call_count, 1)
            self.assertEqual(self.kc.values, {})

    def test_password_exchange_uses_form_not_query(self):
        redirect = h.API_BASE + "/auth/o/post-message/?code=fixture-code"
        opener = Mock()
        opener.open.side_effect = [response({"username": "fixture-user"}),
                                   http_error(302, headers={"Location": redirect}), response(self.data)]
        with patch.object(h.urllib.request, "build_opener", return_value=opener), patch.object(self.client, "_client_id", return_value="fixture-client"):
            token = self.client.login("fixture-user", "fixture-password", persist=False)
        req = opener.open.call_args.args[0]
        self.assertEqual(req.full_url, h.API_BASE + "/auth/o/token/")
        self.assertEqual(urllib.parse.parse_qs(req.data.decode())["code"], ["fixture-code"])
        self.assertEqual(req.get_header("Content-type"), "application/x-www-form-urlencoded")
        self.assertEqual(token, self.data)

    def test_import_token_storage_mode_and_password_removed(self):
        self.client.store_credentials("fixture-user", "old-password")
        self.import_token()
        cfg = h.load_config()
        self.assertEqual(cfg, {"username": "fixture-user", "auth_mode": "token", "client_id": "fixture-client"})
        self.assertIsNone(self.kc.get(h.KEYCHAIN_SERVICE, "fixture-user"))
        saved = json.loads(self.kc.get(h.KEYCHAIN_TOKEN_SERVICE, "fixture-user"))
        self.assertEqual(saved["access_token"], self.data["access_token"])
        self.assertGreater(saved["expires_at"], time.time())
        self.assertEqual(h.BeatportClient(self.kc).access_token(), "fixture.access")

    def test_import_rejects_invalid_token_without_replacing_old_login(self):
        self.client.store_credentials("fixture-user", "old-password")
        self.client._save_token(self.data)
        before = dict(self.kc.values)
        with patch.object(self.client, "_catalog_get", side_effect=h.BeatportError("forbidden", 403)):
            with self.assertRaises(h.BeatportError):
                self.client.import_token("another-user", {**self.data, "access_token": "bad-token"})
        self.assertEqual(self.kc.values, before)
        self.assertEqual(h.load_config()["auth_mode"], "password")

    def test_import_accepts_results_or_typed_list_and_rejects_html_error(self):
        for data in ({"results": []}, {"tracks": []}, []):
            self.import_token(result=data)
        with patch.object(self.client, "_catalog_get", return_value={"error": "forbidden"}):
            with self.assertRaises(h.BeatportError):
                self.client.import_token("fixture-user", self.data)

    def test_invalid_token_values_redacted(self):
        for data in ([], {}, {"access_token": "sensitive\r\nvalue"}, {**self.data, "expires_in": -1}, {**self.data, "token_type": "Basic"}):
            with self.assertRaises(h.BeatportError) as err:
                h.normalized_token(data)
            self.assertNotIn("sensitive", str(err.exception))

    def test_refresh_preserves_refresh_token_if_not_rotated(self):
        self.import_token()
        self.client._token["expires_at"] = 0
        with patch.object(h, "authenticated_urlopen", return_value=response({"access_token": "new.access", "expires_in": 600})) as fetch:
            self.assertEqual(self.client.access_token(), "new.access")
            form = urllib.parse.parse_qs(fetch.call_args.args[0].data.decode())
            self.assertEqual(form["client_id"], ["fixture-client"])
            self.assertEqual(form["refresh_token"], ["fixture.refresh"])
        self.assertEqual(self.client._token["refresh_token"], "fixture.refresh")

    def test_token_mode_expiry_never_uses_password_login(self):
        self.import_token()
        self.client._token["expires_at"] = 0
        with patch.object(h, "authenticated_urlopen", side_effect=http_error(401)), patch.object(self.client, "login") as login:
            with self.assertRaisesRegex(h.BeatportError, "login --token"):
                self.client.access_token()
            login.assert_not_called()

    def test_401_from_catalog_refreshes_token_then_retries(self):
        self.import_token()
        with patch.object(self.client, "_catalog_get", side_effect=[h.BeatportError("expired", 401), {"tracks": []}]) as catalog, patch.object(h, "authenticated_urlopen", return_value=response({"access_token": "fresh.access", "refresh_token": "fresh.refresh"})):
            self.assertEqual(self.client.get("/catalog/search", q="fixture"), {"tracks": []})
        self.assertEqual([c.args[1] for c in catalog.call_args_list], ["fixture.access", "fresh.access"])

    def test_no_refresh_or_retry_on_catalog_403(self):
        self.import_token()
        with patch.object(self.client, "_catalog_get", side_effect=h.BeatportError("forbidden", 403)) as catalog, patch.object(self.client, "_refresh") as refresh:
            with self.assertRaises(h.BeatportError):
                self.client.get("/catalog/search")
        self.assertEqual(catalog.call_count, 1)
        refresh.assert_not_called()

    def test_password_403_offers_token_import(self):
        with patch.object(h, "BeatportClient", return_value=self.client), patch.object(self.client, "login", side_effect=h.BeatportError("HTTP 403 at /auth/login/", 403)), patch("builtins.input", side_effect=["fixture-user", ""]), patch.object(h, "hidden_input", side_effect=["fixture-password", json.dumps(self.data)]), patch.object(self.client, "_catalog_get", return_value={"tracks": []}), contextlib.redirect_stdout(io.StringIO()) as stdout:
            self.assertEqual(h.cmd_login(Namespace(token=False)), 0)
        self.assertEqual(self.client.cfg["auth_mode"], "token")
        self.assertNotIn("fixture-password", stdout.getvalue())
        self.assertNotIn("fixture.access", stdout.getvalue())

    def test_explicit_token_login_with_separate_fields(self):
        with patch.object(h, "BeatportClient", return_value=self.client), patch("builtins.input", side_effect=["fixture-user", "600"]), patch.object(h, "hidden_input", side_effect=["fixture.access", "fixture.refresh"]), patch.object(self.client, "_catalog_get", return_value={"tracks": []}), patch.object(self.client, "login") as login, contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(h.cmd_login(Namespace(token=True, client_id="fixture-client")), 0)
            login.assert_not_called()
        self.assertEqual(self.client.cfg["auth_mode"], "token")

    def test_logout_clears_token_mode(self):
        self.import_token()
        self.client.forget()
        self.assertEqual(h.load_config(), {})
        self.assertEqual(self.kc.values, {})

    def test_cross_origin_redirect_disallowed(self):
        handler = h._SameOriginRedirect()
        req = urllib.request.Request(h.API_BASE + "/catalog/search", headers={"Authorization": "Bearer fixture.access"})
        self.assertIsNone(handler.redirect_request(req, None, 302, "", {}, "https://example.invalid/"))


class InstallerAuthTests(unittest.TestCase):
    def test_explicit_token_login_works_with_symlink_and_existing_account(self):
        self.check_install(0)
    def test_failed_auth_does_not_install_sources(self):
        self.check_install(1)
    def check_install(self, rc):
        with tempfile.TemporaryDirectory() as td, contextlib.ExitStack() as stack, contextlib.redirect_stdout(io.StringIO()):
            base = Path(td)
            alias = base / "prefix/data/sources"; alias.parent.mkdir(parents=True)
            target = base / "actual-sources"; target.mkdir(); alias.symlink_to(target, target_is_directory=True)
            app = base / "app"; cfg = base / "config"; cfg.mkdir()
            (cfg / "config.json").write_text('{"username":"fixture-user"}')
            for key, value in {"APP": app, "CONFIG": cfg, "STATE": cfg / "installation.json", "UNITS": base / "units", "HELPER": app / "beatport_helper.py"}.items():
                stack.enter_context(patch.object(m, key, value))
            for name in ("require_session", "require_dependencies", "ctl", "health"):
                stack.enter_context(patch.object(m, name))
            run = stack.enter_context(patch.object(m, "run", return_value=Namespace(returncode=rc)))
            with socket.socket() as probe:
                probe.bind(("127.0.0.1", 0)); port = probe.getsockname()[1]
            args = Namespace(sources_dir=str(alias), wine_prefix=None, port=port, skip_login=False, relogin=False, token_login=True, client_id="fixture-client")
            if rc:
                with self.assertRaisesRegex(RuntimeError, "--token-login"):
                    m.install(args)
                self.assertFalse(m.STATE.exists())
                self.assertEqual(list(target.iterdir()), [])
            else:
                m.install(args)
                self.assertTrue(m.HELPER.is_file())
                self.assertEqual(len(list(target.iterdir())), 18)
            self.assertTrue(alias.is_symlink())
            self.assertEqual(run.call_args.args[-4:], ("login", "--token", "--client-id", "fixture-client"))
            self.assertFalse(run.call_args.kwargs["check"])


if __name__ == "__main__":
    unittest.main()
