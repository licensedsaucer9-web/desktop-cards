"""Renewal of the Grok CLI's login key: the OAuth ``refresh_token`` grant the CLI itself uses.

The refresh token rotates: each renewal ends the old one, so a new one that is not saved means signing in again.
Hence the CLI's own file locks, a backup before each request, atomic writes and, if the write still fails, a rescue
file. Errors carry only types, HTTP statuses and OAuth error codes: never values or response bodies.
"""

from __future__ import annotations

import contextlib
import fcntl
import hashlib
import json
import os
import re
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator

from ai_usage.cache import cache_path
from ai_usage.models import parse_iso_or_epoch

ISSUER = "https://auth.x.ai"
TOKEN_URL = "https://auth.x.ai/oauth2/token"  # from the issuer's /.well-known/openid-configuration
BACKUP_NAME = "auth.json.bak-ai-usage"
RESCUE_NAME = "auth.json.rescue-ai-usage"

LOCK_WAIT_SECONDS = 5.0
RETRY_SECONDS = 300  # after a failure that may pass by itself
REJECTED_AGAIN_SECONDS = 1800  # a key this new that is still refused is not a matter of renewing it


class RenewError(Exception):
    """Why the key was not renewed. Safe to show."""


class LoginChanged(RenewError):
    """Signed out or signed in again meanwhile: the answer is for a login that is gone."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: Any) -> None:
        return None


def _open(request: urllib.request.Request) -> Any:
    """The token request; the refresh token in its body never follows a redirect."""
    return urllib.request.build_opener(_NoRedirect).open(request, timeout=20)


def enabled() -> bool:
    if os.environ.get("AI_USAGE_GROK_RENEW", "").strip().lower() in ("0", "false", "no", "off"):
        return False
    config = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    return not (config / "ai-usage" / "grok-no-renew").exists()


def _read_login(path: Path) -> tuple[bytes, dict[str, Any], dict[str, Any]]:
    """auth.json as bytes, parsed, and its single entry."""
    raw = path.read_bytes()
    data = json.loads(raw)
    [entry] = data.values()
    if not isinstance(entry, dict):
        raise ValueError("unexpected login entry")
    return raw, data, entry


def _text(entry: dict[str, Any], field: str) -> str | None:
    value = entry.get(field)
    return value if isinstance(value, str) and value else None


def _past(expires_at: Any) -> bool:
    when = parse_iso_or_epoch(expires_at) if isinstance(expires_at, str) else None
    return when is not None and when <= datetime.now(timezone.utc)


def expired(grok_dir: Path) -> bool:
    try:
        return _past(_read_login(grok_dir / "auth.json")[2].get("expires_at"))
    except (OSError, AttributeError, TypeError, ValueError):
        return False


@contextlib.contextmanager
def _locked(path: Path, wait: float) -> Iterator[None]:
    """The CLI's flock on ``path``. The file is never replaced or removed: the CLI checks it stays the same one."""
    fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o644)
    try:
        deadline = time.monotonic() + wait
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise RenewError("the login is locked by another process") from None
                time.sleep(0.1)
        if os.fstat(fd).st_ino != os.stat(path).st_ino:
            raise RenewError("the login lock file was replaced")
        yield
    finally:
        os.close(fd)


def _write_private(path: Path, payload: bytes) -> None:
    """Atomic replacement, mode 600."""
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")  # mkstemp creates 600
    try:
        with os.fdopen(fd, "wb") as f:
            os.fchmod(f.fileno(), 0o600)
            f.write(payload)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        with contextlib.suppress(OSError):
            os.unlink(tmp)


# What happened last time, so that a card asking every minute does not hammer the token endpoint.


def _state_path() -> Path:
    return cache_path().with_name("grok-renew.json")


def _load_state() -> dict[str, Any]:
    try:
        state = json.loads(_state_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return state if isinstance(state, dict) else {}


def _save_state(**state: Any) -> None:
    with contextlib.suppress(OSError):
        path = _state_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        _write_private(path, json.dumps(state).encode())


def _fingerprint(refresh_token: str) -> str:
    return hashlib.sha256(refresh_token.encode()).hexdigest()


def _check_backoff(refresh_token: str, rejected: str | None) -> None:
    state = _load_state()
    now = time.time()
    renewed = state.get("renewed")
    if rejected is not None and isinstance(renewed, (int, float)) and now - renewed < REJECTED_AGAIN_SECONDS:
        raise RenewError("the key was renewed recently and is still refused")
    if state.get("token") != _fingerprint(refresh_token):
        return
    if state.get("final"):
        raise RenewError("this login cannot be renewed; sign in with the Grok CLI")
    failed = state.get("failed")
    if isinstance(failed, (int, float)) and now - failed < RETRY_SECONDS:
        raise RenewError("a renewal failed recently")


def _request_tokens(entry: dict[str, Any], refresh_token: str) -> bytes:
    form = {"grant_type": "refresh_token", "refresh_token": refresh_token, "client_id": entry["oidc_client_id"]}
    form.update({f: v for f in ("principal_type", "principal_id") if (v := _text(entry, f))})  # as the CLI sends
    request = urllib.request.Request(
        TOKEN_URL,
        data=urllib.parse.urlencode(form).encode(),
        headers={"Accept": "application/json", "User-Agent": "desktop-cards-ai-usage"},
    )
    try:
        with _open(request) as response:
            return response.read()
    except urllib.error.HTTPError as exc:
        try:
            code = json.loads(exc.read())["error"]
        except Exception:  # noqa: BLE001 - whatever the body is, it is not repeated
            code = None
        safe = f" {code}" if isinstance(code, str) and re.fullmatch(r"[a-z_]{1,40}", code) else ""
        _save_state(token=_fingerprint(refresh_token), failed=time.time(), final=exc.code in (400, 401, 403))
        raise RenewError(f"HTTP {exc.code}{safe} from the token endpoint") from None
    except Exception as exc:  # noqa: BLE001
        _save_state(token=_fingerprint(refresh_token), failed=time.time())
        raise RenewError(f"token request failed ({type(exc).__name__})") from None


def _store(path: Path, sent: str, body: bytes) -> str:
    """Put the issuer's answer into auth.json, leaving every other field as it is. Returns the new key."""
    answer = json.loads(body)
    key = _text(answer, "access_token")
    if key is None:
        raise ValueError("no access_token")
    with _locked(path.with_name("auth.json.commit.lock"), 2 * LOCK_WAIT_SECONDS):
        try:
            _, data, entry = _read_login(path)  # as it is now, not as it was before the request
        except FileNotFoundError:
            data = entry = {}
        if entry.get("refresh_token") != sent:
            raise LoginChanged("the login changed during the renewal; left as it is")
        entry["key"] = key
        if rotated := _text(answer, "refresh_token"):
            entry["refresh_token"] = rotated
        lifetime = answer.get("expires_in")
        if not isinstance(lifetime, (int, float)) or lifetime <= 0:
            lifetime = 3600  # not said; an early 401 is handled anyway
        expires = datetime.now(timezone.utc) + timedelta(seconds=lifetime)
        entry["expires_at"] = expires.strftime("%Y-%m-%dT%H:%M:%S.%fZ")
        _write_private(path, json.dumps(data, indent=2, ensure_ascii=False).encode())
    return key


def _renew_locked(path: Path, rejected: str | None) -> str:
    raw, _, entry = _read_login(path)
    current = _text(entry, "key")
    # Someone else (the CLI, another card) may have renewed while we waited for the lock.
    if current and (current != rejected if rejected is not None else not _past(entry.get("expires_at"))):
        return current
    refresh_token = _text(entry, "refresh_token")
    if refresh_token is None or _text(entry, "oidc_client_id") is None or entry.get("oidc_issuer") != ISSUER:
        raise RenewError("the login has nothing to renew it with")
    _check_backoff(refresh_token, rejected)
    _write_private(path.with_name(BACKUP_NAME), raw)  # also shows the folder is writable before a token is spent
    body = _request_tokens(entry, refresh_token)
    try:
        key = _store(path, refresh_token, body)
    except Exception as exc:  # the old refresh token is spent: keep the answer, never send that one again
        _save_state(token=_fingerprint(refresh_token), failed=time.time(), final=True)
        if isinstance(exc, LoginChanged):
            raise
        with contextlib.suppress(OSError):
            _write_private(path.with_name(RESCUE_NAME), body)
        raise RenewError(f"the new key could not be saved ({type(exc).__name__}); see {RESCUE_NAME}") from None
    _save_state(renewed=time.time())
    return key


def renew(grok_dir: Path, rejected: str | None = None) -> str:
    """A usable key: renewed, or already renewed by someone else. ``rejected`` is a key the API answered 401 to;
    without it, the key is renewed because it has expired."""
    path = grok_dir / "auth.json"
    try:
        if path.is_symlink():
            raise RenewError("auth.json is a link")
        with _locked(grok_dir / "auth.json.lock", LOCK_WAIT_SECONDS):
            # The CLI notes the holder in the lock file as pid:time.
            with contextlib.suppress(OSError):
                (grok_dir / "auth.json.lock").write_text(f"{os.getpid()}:{int(time.time())}")
            return _renew_locked(path, rejected)
    except RenewError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise RenewError(f"renewal failed ({type(exc).__name__})") from None
