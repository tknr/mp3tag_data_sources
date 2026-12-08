#!/usr/bin/env python3
"""Per-user installation for Ubuntu Desktop / Wine. No root actions."""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import urllib.request

import build_sources
import build_bandcamp
import build_extra

ROOT = Path(__file__).resolve().parent.parent
HOME = Path.home()
APP = HOME / ".local/share/beatport-helper"
CONFIG = HOME / ".config/beatport-helper"
STATE = CONFIG / "installation.json"
UNITS = HOME / ".config/systemd/user"
HELPER = APP / "beatport_helper.py"
PYTHON = "/usr/bin/python3"
SOCKET = "beatport-helper.socket"
SERVICE = "beatport-helper.service"
VERSION = build_sources.VERSION


def run(*args, check=True, **kwargs):
    return subprocess.run(args, check=check, **kwargs)


def ctl(*args, check=True):
    return run("systemctl", "--user", *args, check=check)


def read_json(path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {} if default is None else default


def atomic_write(path, content, mode=0o644):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".beatport-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(content)
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def child_ci(parent, name, *, directory_only=True):
    if not parent.is_dir():
        return None
    matches = [p for p in parent.iterdir() if p.name.casefold() == name.casefold()
               and (not directory_only or p.is_dir())]
    if len(matches) > 1:
        raise RuntimeError(f"Ambiguous directory under {parent}: {name}; use --sources-dir")
    return matches[0] if matches else None


def has_sources_layout(path):
    return path.name.casefold() == "sources" and path.parent.name.casefold() == "data"


def resolve_sources(path, *, registered=None):
    """Validate the logical Mp3tag path, then use the real directory.

    data and/or sources may be symlinks to directories with different names.
    A previously registered canonical path is also valid for reinstalling.
    """
    path = Path(path).expanduser()
    target = path.resolve()
    if not (has_sources_layout(path) or has_sources_layout(target) or target == registered):
        raise RuntimeError("--sources-dir must point to Mp3tag's data/sources folder (symlinks are supported)")
    if not path.parent.is_dir():
        raise RuntimeError(f"Mp3tag data folder does not exist or is not a directory: {path.parent}")
    if path.is_symlink() and not path.is_dir():
        raise RuntimeError(f"Sources symlink is broken or does not point to a directory: {path} -> {target}")
    if target.exists() and not target.is_dir():
        raise RuntimeError(f"Mp3tag sources path is not a directory: {target}")
    if not target.parent.is_dir():
        raise RuntimeError(f"Sources target parent does not exist: {target.parent}")
    return target


def detect_sources(prefix):
    users = prefix / "drive_c/users"
    matches = set()
    if users.is_dir():
        for user in users.iterdir():
            parent = user
            for name in ("AppData", "Roaming", "Mp3tag", "data"):
                parent = child_ci(parent, name)
                if parent is None:
                    break
            if parent:
                # Validate before losing the logical data/sources names.
                matches.add(resolve_sources(child_ci(parent, "sources", directory_only=False) or parent / "sources"))
    if len(matches) == 1:
        return matches.pop()
    if len(matches) > 1:
        raise RuntimeError("Multiple Mp3tag installations found:\n  " + "\n  ".join(map(str, sorted(matches)))
                           + "\nChoose the correct one with --sources-dir.")
    raise RuntimeError(f"No standard Mp3tag configuration found in {prefix}.\n"
                       "Start Mp3tag once, or use --wine-prefix / --sources-dir.\n"
                       "In Mp3tag, File > Open configuration folder; select its data/sources directory.")


def sources_path(args, old):
    registered = Path(old["sources_dir"]).resolve() if old.get("sources_dir") else None
    if args.sources_dir:
        target = resolve_sources(args.sources_dir, registered=registered)
    elif args.wine_prefix:
        target = detect_sources(Path(args.wine_prefix).expanduser().resolve())
    elif registered is not None:
        # Stored paths are canonical and need not end with data/sources.
        target = resolve_sources(registered, registered=registered)
    else:
        target = detect_sources(Path(os.environ.get("WINEPREFIX", str(HOME / ".wine"))).expanduser().resolve())
    if registered is not None and target != registered:
        raise RuntimeError("A different Sources folder is already registered; uninstall first, then install again.")
    return target


def units_for(port):
    return {
        SOCKET: f"""[Unit]
Description=Beatport Helper loopback socket

[Socket]
ListenStream=127.0.0.1:{port}
Accept=no

[Install]
WantedBy=sockets.target
""",
        SERVICE: f"""[Unit]
Description=Beatport Helper for Mp3tag (Ubuntu/Wine)
Requires=beatport-helper.socket
After=beatport-helper.socket

[Service]
Type=simple
ExecStart=/usr/bin/python3 "%h/.local/share/beatport-helper/beatport_helper.py" --port {port} serve --with-mp3tag
Environment=PYTHONUNBUFFERED=1
UMask=0077
NoNewPrivileges=true
Restart=no
TimeoutStopSec=30s
""",
    }


def require_session():
    if os.geteuid() == 0:
        raise RuntimeError("Do not use sudo. Run this as the same desktop user who runs Mp3tag.")
    if not shutil.which("systemctl"):
        raise RuntimeError("systemd is required")
    result = run("systemctl", "--user", "show-environment", check=False, stdout=subprocess.DEVNULL)
    if result.returncode:
        raise RuntimeError("systemd user session unavailable. Run from a terminal in your Ubuntu desktop session.")


def health(port):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(f"http://127.0.0.1:{port}/health", timeout=10) as r:
        data = json.load(r)
    if not data.get("ok") or data.get("version") != VERSION:
        raise RuntimeError(f"Unexpected helper response on port {port}")
    return data


def require_dependencies():
    if not Path("/usr/bin/secret-tool").is_file():
        raise RuntimeError("Missing secret-tool. Install dependencies with:\n"
                           "  sudo apt install python3 ca-certificates libsecret-tools gnome-keyring")


def install(args):
    require_session()
    require_dependencies()
    old = read_json(STATE)
    port = args.port if args.port is not None else int(os.environ.get("BEATPORT_HELPER_PORT", old.get("port", 9787)))
    if not 1024 <= port <= 65535:
        raise RuntimeError("Port must be between 1024 and 65535")
    target = sources_path(args, old)
    print(f"Mp3tag sources: {target}\nLocal port: {port}\nClose Mp3tag before continuing.", flush=True)
    if not old and any((UNITS / n).exists() for n in (SOCKET, SERVICE)):
        raise RuntimeError("Existing Beatport Helper unit files without installation metadata; inspect them first.")
    APP.mkdir(parents=True, exist_ok=True, mode=0o700)
    CONFIG.mkdir(parents=True, exist_ok=True, mode=0o700)
    APP.chmod(0o700)
    CONFIG.chmod(0o700)
    if old:
        ctl("stop", SOCKET, SERVICE)
    try:
        # Before writing anything, detect a conflicting listener.
        with socket.socket() as probe:
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            probe.bind(("127.0.0.1", port))
        cfg = read_json(CONFIG / "config.json")
        token_login = getattr(args, "token_login", False)
        if not args.skip_login and (token_login or args.relogin or not cfg.get("username")):
            login_cmd = [PYTHON, str(ROOT / "helper/beatport_helper.py"), "login"]
            if token_login:
                login_cmd.append("--token")
            client_id = getattr(args, "client_id", None)
            if client_id:
                login_cmd.extend(["--client-id", client_id])
            if run(*login_cmd, check=False).returncode:
                raise RuntimeError("Beatport authentication failed. Use --token-login for an authorized API token, "
                                   "or --skip-login to install without authentication. See README.md.")
        elif not args.skip_login:
            print(f"Keeping saved Beatport account: {cfg['username']}")
        else:
            print("Login skipped; saved Beatport credentials are unchanged." if cfg.get("username")
                  else "Login skipped; Beatport requires an account. Bandcamp, SoundCloud and Traxsource do not.")
    except BaseException:
        if old:
            ctl("start", SOCKET, check=False)
        raise
    target.mkdir(exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    backup = APP / "backups" / stamp
    manifest = {}
    # Generate into a staging folder: do not mutate the supplied ZIP files.
    with tempfile.TemporaryDirectory(prefix="beatport-sources-") as tmp:
        build_sources.build(port, tmp)
        build_bandcamp.build(port, tmp)
        build_extra.build(port, tmp)
        for src in sorted(Path(tmp).iterdir()):
            dst = target / src.name
            data = src.read_bytes()
            # Upgrading the working Beatport installation on the same port:
            # preserve existing Beatport sources including user customizations.
            if (src.name.startswith(("Beatport Helper", "&Bandcamp#", "&SoundCloud WS V2.28#", "SoundCloud WS V2.28", "&Traxsource by Jordi & Claude#", "Traxsource by Jordi & Claude#")) and old.get("port") == port
                    and src.name in old.get("files", {}) and dst.is_file()):
                manifest[src.name] = old["files"][src.name]
                continue
            if dst.is_file() and dst.read_bytes() != data:
                backup.mkdir(parents=True, exist_ok=True, mode=0o700)
                shutil.copy2(dst, backup / src.name)
            atomic_write(dst, data)
            manifest[src.name] = digest(data)
    if backup.exists():
        print(f"Previous source files backed up to: {backup}")
    for module in ("bandcamp_helper.py", "public_music.py", "soundcloud_helper.py", "traxsource_helper.py"):
        atomic_write(HELPER.parent / module, (ROOT / "helper" / module).read_bytes(), 0o600)
    atomic_write(HELPER, (ROOT / "helper/beatport_helper.py").read_bytes(), 0o700)
    for name, contents in units_for(port).items():
        atomic_write(UNITS / name, contents.encode())
    state = {"version": VERSION, "port": port, "sources_dir": str(target), "files": manifest}
    atomic_write(STATE, (json.dumps(state, indent=2, ensure_ascii=False) + "\n").encode(), 0o600)
    ctl("daemon-reload")
    ctl("enable", "--now", SOCKET)
    print("Local health:", health(port))
    print("Installation complete. Restart Mp3tag and choose Tag Sources > Beatport Helper, Bandcamp, SoundCloud or Traxsource.")
    print(f'Check: {PYTHON} "{HELPER}" status')
    print(f'Test:  {PYTHON} "{HELPER}" test "Lane 8 Brightest Lights"')


def uninstall(args):
    require_session()
    state = read_json(STATE)
    if not state:
        raise RuntimeError("No installation metadata found; nothing removed. See README for manual recovery.")
    ctl("disable", "--now", SOCKET)
    ctl("stop", SERVICE)
    if args.purge_credentials:
        purge = True
    elif args.keep_credentials:
        purge = False
    else:
        purge = input("Delete saved Beatport password and token? [y/N] ").strip().lower() in ("y", "yes")
    if purge:
        login_helper = HELPER if HELPER.exists() else ROOT / "helper/beatport_helper.py"
        run(PYTHON, str(login_helper), "logout")
        (CONFIG / "config.json").unlink(missing_ok=True)
    target = Path(state["sources_dir"])
    for name, expected in state.get("files", {}).items():
        if Path(name).name != name or not name.startswith(("Beatport Helper", "&Bandcamp#", "&SoundCloud WS V2.28#", "SoundCloud WS V2.28", "&Traxsource by Jordi & Claude#", "Traxsource by Jordi & Claude#")):
            continue
        path = target / name
        if path.is_file() and digest(path.read_bytes()) == expected:
            path.unlink()
        elif path.exists():
            print(f"Preserved changed file: {path}")
    for name in (SOCKET, SERVICE):
        (UNITS / name).unlink(missing_ok=True)
    ctl("daemon-reload")
    HELPER.unlink(missing_ok=True)
    for module in ("bandcamp_helper.py", "public_music.py", "soundcloud_helper.py", "traxsource_helper.py"):
        (HELPER.parent / module).unlink(missing_ok=True)
    STATE.unlink(missing_ok=True)
    (CONFIG / "traxsource-browser-token").unlink(missing_ok=True)
    for folder in (APP, CONFIG):
        try:
            folder.rmdir()  # Never delete backups or retained credentials/config.
        except OSError:
            pass
    print("Uninstalled. Backups, modified sources and other Mp3tag settings are preserved.")


def main():
    parser = argparse.ArgumentParser(description="Install Beatport Helper for Ubuntu / Wine")
    commands = parser.add_subparsers(dest="action", required=True)
    ins = commands.add_parser("install")
    paths = ins.add_mutually_exclusive_group()
    paths.add_argument("--sources-dir", help="Linux path to Mp3tag data/sources (symlinks supported)")
    paths.add_argument("--wine-prefix", help="Wine prefix for standard installation")
    ins.add_argument("--port", type=int)
    login = ins.add_mutually_exclusive_group()
    login.add_argument("--skip-login", action="store_true", help="install offline; log in later")
    login.add_argument("--relogin", action="store_true", help="replace saved credentials")
    login.add_argument("--token-login", action="store_true", help="import an authorized API token instead of password login")
    ins.add_argument("--client-id", help="OAuth client ID of your approved API token (requires --token-login)")
    rem = commands.add_parser("uninstall")
    secrets = rem.add_mutually_exclusive_group()
    secrets.add_argument("--purge-credentials", action="store_true")
    secrets.add_argument("--keep-credentials", action="store_true")
    args = parser.parse_args()
    if getattr(args, "client_id", None) and not getattr(args, "token_login", False):
        parser.error("--client-id requires --token-login")
    try:
        (install if args.action == "install" else uninstall)(args)
        return 0
    except (RuntimeError, ValueError, OSError, subprocess.CalledProcessError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        print("For recovery, see README.md; rerun install after correcting the error.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
