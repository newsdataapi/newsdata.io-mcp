"""Runtime configuration read from environment variables.

Loaded once at import time. Restart the server after changing env vars.
"""
import os
import warnings

from dotenv import load_dotenv

load_dotenv()

NEWSDATA_API_KEY = os.getenv("NEWSDATA_API_KEY")
# API root, version segment included. The tools are written for the
# parameter names and response layout served under this root.
NEWSDATA_BASE_URL = os.getenv("NEWSDATA_BASE_URL", "https://newsdata.io/api/2")

try:
    REQUEST_TIMEOUT = int(os.getenv("REQUEST_TIMEOUT", "30"))
except (ValueError, TypeError):
    warnings.warn(
        "REQUEST_TIMEOUT must be an integer; falling back to 30",
        stacklevel=2,
    )
    REQUEST_TIMEOUT = 30

# Retry policy (network errors, 5xx, 429). Defaults sleep about a minute
# total across all attempts (2s → 4s → 8s → 16s → 32s, capped at 60s).
try:
    MAX_RETRIES = int(os.getenv("NEWSDATA_MAX_RETRIES", "5"))
except (ValueError, TypeError):
    warnings.warn(
        "NEWSDATA_MAX_RETRIES must be an integer; falling back to 5",
        stacklevel=2,
    )
    MAX_RETRIES = 5

try:
    RETRY_BACKOFF = float(os.getenv("NEWSDATA_RETRY_BACKOFF", "2.0"))
except (ValueError, TypeError):
    warnings.warn(
        "NEWSDATA_RETRY_BACKOFF must be a number; falling back to 2.0",
        stacklevel=2,
    )
    RETRY_BACKOFF = 2.0

try:
    RETRY_BACKOFF_MAX = float(os.getenv("NEWSDATA_RETRY_BACKOFF_MAX", "60.0"))
except (ValueError, TypeError):
    warnings.warn(
        "NEWSDATA_RETRY_BACKOFF_MAX must be a number; falling back to 60.0",
        stacklevel=2,
    )
    RETRY_BACKOFF_MAX = 60.0

# Error codes on a 429 meaning the account's API credits are exhausted rather
# than a transient rate limit. These are never retried — waiting out the
# backoff cannot conjure more credits.
#
# `ApiLimitExceeded` is the documented code (see the ErrorCode enum in
# https://newsdata.io/openapi.json); `ApiKeyLimitExceeded` is accepted too
# because the API has been observed to send it and the spec is not exhaustive.
#
# `RegistrationLimitExceeded` is the same kind of answer from the real-time
# registration endpoint: the account already holds as many registered queries
# as its plan allows. Only deleting one changes that, so it is not retried.
QUOTA_EXHAUSTED_CODES = frozenset({"ApiLimitExceeded", "ApiKeyLimitExceeded", "RegistrationLimitExceeded"})

# Root of the API that manages real-time registrations (register, list,
# delete). The same root as `NEWSDATA_BASE_URL` by default; set it on its own
# to send the real-time tools somewhere else.
NEWSDATA_WS_API_URL = os.getenv("NEWSDATA_WS_API_URL", "https://newsdata.io/api/2")

# Real-time WebSocket endpoint used by the `stream_news` tool.
NEWSDATA_WS_URL = os.getenv("NEWSDATA_WS_URL", "wss://ws.newsdata.io/ws/event")

# The feed a registered query matches against. `news` is the only feed the
# registration endpoint accepts for now (market and crypto will follow).
WS_NEWS_TYPE = "news"

# Close code the server uses for a permanent connection rejection.
WS_POLICY_VIOLATION = 1008

# Close code the server uses when it failed itself (it could not check the
# credentials, or a delivery broke). The request was not judged invalid.
WS_INTERNAL_ERROR = 1011

# Hard ceilings for `stream_news`, which must return within a tool call.
try:
    WS_MAX_WAIT_SECONDS = float(os.getenv("NEWSDATA_WS_MAX_WAIT", "120"))
except (ValueError, TypeError):
    warnings.warn(
        "NEWSDATA_WS_MAX_WAIT must be a number; falling back to 120",
        stacklevel=2,
    )
    WS_MAX_WAIT_SECONDS = 120.0

WS_MAX_ARTICLES = 50


def auth_token_problem(raw: str | None) -> str | None:
    """Why ``raw`` cannot serve as the HTTP bearer token, or None when it can
    (or is unset). Surrounding whitespace is ignored. The token is limited to
    printable ASCII without spaces, which every client sends unchanged in a
    header: clients encode non-ASCII characters in different ways (the server
    decodes header bytes as latin-1), and spaces are easily trimmed or mangled
    in client configs."""
    if raw is None:
        return None
    token = raw.strip()
    if not token:
        return "NEWSDATA_MCP_AUTH_TOKEN is set but empty"
    if not all(" " < char <= "~" for char in token):
        return "NEWSDATA_MCP_AUTH_TOKEN must be printable ASCII without spaces (for example: openssl rand -hex 32)"
    return None


def usable_auth_token(raw: str | None) -> str | None:
    """The bearer token to require, or None when ``raw`` is unset or unusable."""
    if raw is None or auth_token_problem(raw) is not None:
        return None
    return raw.strip()


# Optional shared secret for the streamable-http transport. When set, every
# request to the endpoint must carry `Authorization: Bearer <token>`; when
# unset, the endpoint has no access control. The raw value is kept so the CLI
# can tell "unset" (None) from "set but unusable" and refuse to start an HTTP
# server without the access control the operator asked for.
MCP_AUTH_TOKEN_RAW = os.getenv("NEWSDATA_MCP_AUTH_TOKEN")
MCP_AUTH_TOKEN = usable_auth_token(MCP_AUTH_TOKEN_RAW)

if not NEWSDATA_API_KEY:
    warnings.warn("NEWSDATA_API_KEY is not set", stacklevel=2)
