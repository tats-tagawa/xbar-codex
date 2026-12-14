"""Read Codex ChatGPT session credentials from ~/.codex/auth.json."""

from __future__ import annotations

import base64
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path

DEFAULT_CLIENT_ID = "app_EMoamEEZ73f0CkXaXp7hrann"
OAUTH_TOKEN_URL = "https://auth.openai.com/oauth/token"
REFRESH_SKEW_SECONDS = 120


@dataclass
class AuthSession:
    access_token: str
    refresh_token: str | None = None
    account_id: str | None = None
    email: str | None = None
    plan_type: str | None = None
    client_id: str = DEFAULT_CLIENT_ID
    source: str = "unknown"


def codex_home() -> Path:
    env = os.environ.get("CODEX_HOME")
    if env:
        return Path(env).expanduser()
    return Path.home() / ".codex"


def auth_json_candidates() -> list[Path]:
    home = Path.home()
    env = os.environ.get("CODEX_AUTH_PATH")
    paths: list[Path] = []
    if env:
        paths.append(Path(env).expanduser())
    paths.extend(
        [
            codex_home() / "auth.json",
            home / ".codex" / "auth.json",
        ]
    )
    return _unique_paths(paths)


def sessions_dir_candidates() -> list[Path]:
    env = os.environ.get("CODEX_SESSIONS_DIR")
    paths: list[Path] = []
    if env:
        paths.append(Path(env).expanduser())
    paths.extend(
        [
            codex_home() / "sessions",
            Path.home() / ".codex" / "sessions",
        ]
    )
    return _unique_paths(paths)


def find_auth_json() -> Path | None:
    for path in auth_json_candidates():
        if path.is_file():
            return path
    return None


def find_sessions_dir() -> Path | None:
    for path in sessions_dir_candidates():
        if path.is_dir():
            return path
    return None


def _unique_paths(paths: list[Path]) -> list[Path]:
    seen: set[str] = set()
    unique: list[Path] = []
    for path in paths:
        key = str(path)
        if not key or key in seen:
            continue
        seen.add(key)
        unique.append(path)
    return unique


def _normalize_secret(value: str | None) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    if (text.startswith('"') and text.endswith('"')) or (
        text.startswith("'") and text.endswith("'")
    ):
        text = text[1:-1].strip()
    return text or None


def _jwt_payload(token: str) -> dict | None:
    token = _normalize_secret(token) or ""
    parts = token.split(".")
    if len(parts) < 2:
        return None
    payload = parts[1]
    for decoder in (base64.urlsafe_b64decode, base64.b64decode):
        try:
            padded = payload + "=" * (-len(payload) % 4)
            data = json.loads(decoder(padded.encode("ascii")))
            return data if isinstance(data, dict) else None
        except (ValueError, json.JSONDecodeError, OSError):
            continue
    return None


def jwt_expiry(token: str) -> int | None:
    data = _jwt_payload(token)
    if not data or "exp" not in data:
        return None
    try:
        return int(data["exp"])
    except (TypeError, ValueError):
        return None


def jwt_shape(token: str) -> str:
    token = _normalize_secret(token) or ""
    parts = token.split(".")
    if len(parts) == 3 and all(parts):
        return "jwt"
    if len(token) > 20:
        return f"opaque({len(token)} chars)"
    return "empty/short"


def token_needs_refresh(token: str, skew_seconds: int = REFRESH_SKEW_SECONDS) -> bool:
    exp = jwt_expiry(token)
    if exp is None:
        return False
    return exp - int(time.time()) <= skew_seconds


def _claim_dict(payload: dict, key: str) -> dict:
    value = payload.get(key)
    return value if isinstance(value, dict) else {}


def identity_from_tokens(id_token: str | None, access_token: str | None) -> tuple[str | None, str | None, str | None]:
    """Return (email, account_id, plan_type) from JWT claims. Never returns tokens."""
    email = None
    account_id = None
    plan_type = None
    for token in (access_token, id_token):
        payload = _jwt_payload(token or "")
        if not payload:
            continue
        profile = _claim_dict(payload, "https://api.openai.com/profile")
        auth = _claim_dict(payload, "https://api.openai.com/auth")
        if email is None:
            raw_email = payload.get("email") or profile.get("email")
            if isinstance(raw_email, str) and raw_email.strip():
                email = raw_email.strip()
        if account_id is None:
            raw_account = auth.get("chatgpt_account_id")
            if isinstance(raw_account, str) and raw_account.strip():
                account_id = raw_account.strip()
        if plan_type is None:
            raw_plan = auth.get("chatgpt_plan_type")
            if isinstance(raw_plan, str) and raw_plan.strip():
                plan_type = raw_plan.strip()
    return email, account_id, plan_type


def _read_auth_json(path: Path) -> AuthSession | None:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(payload, dict):
        return None

    tokens = payload.get("tokens") if isinstance(payload.get("tokens"), dict) else {}
    access = _normalize_secret(
        str(
            tokens.get("access_token")
            or payload.get("access_token")
            or payload.get("accessToken")
            or ""
        )
    )
    if not access:
        return None
    refresh = _normalize_secret(
        str(tokens.get("refresh_token") or payload.get("refresh_token") or "")
    )
    account_id = _normalize_secret(str(tokens.get("account_id") or payload.get("account_id") or ""))
    provenance = tokens.get("oauth_provenance") if isinstance(tokens.get("oauth_provenance"), dict) else {}
    client_id = _normalize_secret(str(provenance.get("client_id") or "")) or DEFAULT_CLIENT_ID
    email, jwt_account, plan_type = identity_from_tokens(
        _normalize_secret(str(tokens.get("id_token") or "")),
        access,
    )
    return AuthSession(
        access_token=access,
        refresh_token=refresh,
        account_id=account_id or jwt_account,
        email=email,
        plan_type=plan_type,
        client_id=client_id,
        source=f"auth.json:{path}",
    )


def refresh_access_token(refresh_token: str, client_id: str = DEFAULT_CLIENT_ID) -> str | None:
    refresh_token = _normalize_secret(refresh_token) or ""
    if not refresh_token:
        return None
    body = urllib.parse.urlencode(
        {
            "grant_type": "refresh_token",
            "client_id": client_id or DEFAULT_CLIENT_ID,
            "refresh_token": refresh_token,
        }
    ).encode("utf-8")
    request = urllib.request.Request(
        OAUTH_TOKEN_URL,
        data=body,
        method="POST",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, urllib.error.HTTPError, json.JSONDecodeError, OSError):
        return None
    if not isinstance(payload, dict):
        return None
    return _normalize_secret(str(payload.get("access_token") or ""))


def load_auth_session() -> AuthSession | None:
    env_token = _normalize_secret(
        os.environ.get("CODEX_ACCESS_TOKEN") or os.environ.get("CHATGPT_ACCESS_TOKEN")
    )
    if env_token:
        email, account_id, plan_type = identity_from_tokens(None, env_token)
        return AuthSession(
            access_token=env_token,
            refresh_token=_normalize_secret(os.environ.get("CODEX_REFRESH_TOKEN")),
            account_id=_normalize_secret(os.environ.get("CODEX_ACCOUNT_ID")) or account_id,
            email=os.environ.get("CODEX_EMAIL") or email,
            plan_type=plan_type,
            source="env",
        )

    path = find_auth_json()
    if path is None:
        return None
    return _read_auth_json(path)


def ensure_fresh_session(session: AuthSession) -> AuthSession:
    """Refresh the access token in-memory when it is expired or near expiry."""
    if not token_needs_refresh(session.access_token):
        return session
    if not session.refresh_token:
        return session
    refreshed = refresh_access_token(session.refresh_token, session.client_id)
    if not refreshed:
        return session
    email, account_id, plan_type = identity_from_tokens(None, refreshed)
    return AuthSession(
        access_token=refreshed,
        refresh_token=session.refresh_token,
        account_id=session.account_id or account_id,
        email=session.email or email,
        plan_type=session.plan_type or plan_type,
        client_id=session.client_id,
        source=session.source + "+refresh",
    )


def doctor_report() -> list[str]:
    """Human-readable auth diagnostics (never prints the token itself)."""
    from .client import CodexAPIError, CodexClient
    from .sessions import latest_rate_limits, session_file_count

    lines: list[str] = ["Codex usage auth doctor", ""]
    lines.append(f"CODEX_HOME: {codex_home()}")

    env_set = bool(
        _normalize_secret(
            os.environ.get("CODEX_ACCESS_TOKEN") or os.environ.get("CHATGPT_ACCESS_TOKEN")
        )
    )
    lines.append(f"CODEX_ACCESS_TOKEN env: {'set' if env_set else 'not set'}")

    auth_path = find_auth_json()
    if auth_path is None:
        lines.append("auth.json: not found")
        for candidate in auth_json_candidates()[:3]:
            lines.append(f"  checked {candidate}")
    else:
        session = _read_auth_json(auth_path)
        lines.append(f"auth.json: {auth_path}")
        if session is None:
            lines.append("  accessToken: missing/unreadable")
        else:
            lines.append(f"  accessToken: yes ({jwt_shape(session.access_token)})")
            lines.append(f"  refreshToken: {'yes' if session.refresh_token else 'missing'}")
            lines.append(f"  accountId: {'yes' if session.account_id else 'missing'}")
            lines.append(f"  email: {session.email or 'missing'}")
            lines.append(f"  plan: {session.plan_type or 'unknown'}")
            exp = jwt_expiry(session.access_token)
            if exp is None:
                lines.append("  accessToken exp: unknown")
            else:
                lines.append(f"  accessToken exp in: {exp - int(time.time())}s")

    sessions = find_sessions_dir()
    if sessions is None:
        lines.append("sessions: not found")
    else:
        lines.append(f"sessions: {sessions}")
        lines.append(f"  rollout files: {session_file_count(sessions)}")
        snapshot = latest_rate_limits(sessions)
        if snapshot is None:
            lines.append("  latest rate_limits: none (run a Codex prompt)")
        else:
            lines.append(f"  latest rate_limits: {snapshot.observed_at}")
            if snapshot.primary:
                lines.append(
                    f"    primary: {snapshot.primary.used_percent:.0f}% "
                    f"({snapshot.primary.kind})"
                )
            if snapshot.secondary:
                lines.append(
                    f"    secondary: {snapshot.secondary.used_percent:.0f}% "
                    f"({snapshot.secondary.kind})"
                )

    session = load_auth_session()
    lines.append("")
    if session is None:
        lines.append("RESULT: no ChatGPT session found")
        lines.append("Fix: run `codex login`, then re-run doctor.")
        return lines

    candidate = ensure_fresh_session(session)
    try:
        payload = CodexClient(candidate.access_token, candidate.account_id).usage()
        plan = payload.get("plan_type") or candidate.plan_type or "unknown"
        rate = payload.get("rate_limit") if isinstance(payload.get("rate_limit"), dict) else {}
        primary = rate.get("primary_window") if isinstance(rate.get("primary_window"), dict) else {}
        used = primary.get("used_percent")
        lines.append(f"API probe: ok (plan={plan}, primary used_percent={used})")
        lines.append(f"RESULT: live API ok via {candidate.source}")
        if candidate.email:
            lines.append(f"email: {candidate.email}")
    except CodexAPIError as exc:
        lines.append(f"API probe: {exc}")
        if snapshot := (latest_rate_limits(sessions) if sessions else None):
            lines.append("RESULT: live API failed; local session rate limits are available")
            lines.append(f"session snapshot: {snapshot.observed_at}")
        else:
            lines.append("RESULT: session found but usage API rejected it")
            lines.append("Fix: run `codex login` again, then re-run doctor.")
    return lines
