"""
Django settings for the Coaching Institute CRM.

Database policy
---------------
This project **requires PostgreSQL**. There is deliberately no SQLite fallback: the
platform is built around PostgreSQL-specific features (``pgvector`` for the planned RAG
corpus, JSONB, full-text search). A misconfigured engine fails loudly at import time
rather than silently degrading, because a partially-working vector index is worse than a
refusal to boot. See ``institute_crm/checks.py`` for the runtime system checks and
``RAG_IMPLEMENTATION_PLAN.md`` for the wider design.

Configuration is read from the environment. A ``.env`` file at the Django project root is
loaded automatically for local development; see ``.env.example`` for the full list.
"""
from pathlib import Path
from datetime import timedelta
import importlib.util
import os
import sys

BASE_DIR = Path(__file__).resolve().parent.parent

from django.core.exceptions import ImproperlyConfigured  # noqa: E402


# ---------------------------------------------------------------------------
# Environment loading
# ---------------------------------------------------------------------------
# Intentionally dependency-free so a fresh checkout boots without `pip install`.
# Real values belong in `.env` (git-ignored), never in this file.
def _load_dotenv(path: Path) -> None:
    if not path.is_file():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        # Real environment variables always win over the file.
        os.environ.setdefault(key, value)


_load_dotenv(BASE_DIR / ".env")


def env_str(name: str, default: str | None = None, *, required: bool = False) -> str:
    value = os.environ.get(name, default)
    if required and not value:
        raise ImproperlyConfigured(
            f"Missing required environment variable {name!r}. "
            f"Copy .env.example to .env and fill it in."
        )
    return value or ""


def env_bool(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise ImproperlyConfigured(f"{name} must be an integer, got {raw!r}") from exc


def env_list(name: str, default: str = "") -> list[str]:
    raw = os.environ.get(name, default)
    return [item.strip() for item in raw.split(",") if item.strip()]


def _detect_test_process() -> bool:
    """Narrow detection of a test runner, per RAG_IMPLEMENTATION_PLAN.md 4.1.

    Deliberately *not* a ``DEBUG`` heuristic. Only used to relax RAG-specific
    readiness requirements; it never relaxes the PostgreSQL requirement.
    """
    argv = " ".join(sys.argv)
    return (
        "pytest" in argv
        or "py.test" in argv
        or ("manage.py" in argv and " test" in f" {argv} ")
        or bool(os.environ.get("PYTEST_CURRENT_TEST"))
    )


# ---------------------------------------------------------------------------
# Core
# ---------------------------------------------------------------------------
DEBUG = env_bool("DEBUG", default=True)
IS_TESTING = env_bool("IS_TESTING", default=_detect_test_process())

# Dev convenience: an insecure key is tolerated with DEBUG on, and reported by
# `manage.py check`. With DEBUG off it is a hard error.
_INSECURE_SECRET_KEY = "django-insecure-local-development-key-do-not-use-in-production"
SECRET_KEY = env_str("DJANGO_SECRET_KEY", default="") or _INSECURE_SECRET_KEY
if not DEBUG and SECRET_KEY == _INSECURE_SECRET_KEY:
    raise ImproperlyConfigured(
        "DJANGO_SECRET_KEY must be set to a unique secret value when DEBUG=False. "
        "Generate one with: python -c \"import secrets;print(secrets.token_urlsafe(64))\""
    )

def _instance_private_ip() -> str:
    """Best-effort private IPv4 of this host (Elastic Beanstalk health checks).

    EB's health checker requests the instance by private IP, so Django sees
    ``Host: 172.31.x.x`` and rejects it (``DisallowedHost``) unless that IP
    is in ``ALLOWED_HOSTS``. The IP changes whenever an instance is replaced,
    so hardcoding it in env config breaks on the next instance rotation.
    Only attempted when an EB/EC2 hint is present (``/opt/elasticbeanstalk``,
    EC2-style ``ip-*`` hostname, ``AWS_EXECUTION_ENV``, or the opt-in
    ``EB_INCLUDE_INSTANCE_IP=true``), so local dev pays no network timeout.
    Tries local hostname resolution first (on EB it resolves to the private
    IP), then the EC2 metadata service (IMDSv2 token, v1 fallback). Every
    failure returns ``""`` — startup must never block or fail on this.
    """
    import socket
    import urllib.request

    try:
        hostname = socket.gethostname()
    except Exception:  # noqa: BLE001 - best-effort only
        hostname = ""
    on_eb = (
        os.path.isdir("/opt/elasticbeanstalk")
        or hostname.startswith("ip-")
        or "elasticbeanstalk" in os.environ.get("AWS_EXECUTION_ENV", "").lower()
        or os.environ.get("EB_INCLUDE_INSTANCE_IP", "").strip().lower()
        in {"1", "true", "yes", "on"}
    )
    if not on_eb:
        return ""

    def _valid_ipv4(value: str) -> str:
        parts = value.split(".")
        if len(parts) == 4 and all(p.isdigit() and 0 <= int(p) <= 255 for p in parts):
            return value
        return ""

    try:
        ip = _valid_ipv4(socket.gethostbyname(hostname).strip())
        if ip:
            return ip
    except Exception:  # noqa: BLE001 - fall through to metadata service
        pass

    base = "http://169.254.169.254/latest"
    headers: dict[str, str] = {}
    try:
        token_request = urllib.request.Request(
            f"{base}/api/token",
            method="PUT",
            headers={"X-aws-ec2-metadata-token-ttl-seconds": "60"},
        )
        with urllib.request.urlopen(token_request, timeout=1) as response:
            headers["X-aws-ec2-metadata-token"] = (
                response.read().decode("utf-8", "replace").strip()
            )
    except Exception:  # noqa: BLE001 - IMDSv1 fallback below
        pass
    try:
        request = urllib.request.Request(f"{base}/meta-data/local-ipv4", headers=headers)
        with urllib.request.urlopen(request, timeout=1) as response:
            return _valid_ipv4(response.read().decode("utf-8", "replace").strip())
    except Exception:  # noqa: BLE001 - best-effort only
        return ""


ALLOWED_HOSTS = env_list("ALLOWED_HOSTS", "localhost,127.0.0.1,[::1]")
# Render provides RENDER_EXTERNAL_HOSTNAME automatically — include it without manual env edit
_render_host = env_str("RENDER_EXTERNAL_HOSTNAME", default="")
if _render_host and _render_host not in ALLOWED_HOSTS:
    ALLOWED_HOSTS.append(_render_host)
# EB health checks hit the instance by private IP (changes on instance
# replacement) — include this instance's IP dynamically; see helper above.
_instance_ip = _instance_private_ip()
if _instance_ip and _instance_ip not in ALLOWED_HOSTS:
    ALLOWED_HOSTS.append(_instance_ip)
if not DEBUG and ("*" in ALLOWED_HOSTS or not ALLOWED_HOSTS):
    raise ImproperlyConfigured(
        "ALLOWED_HOSTS must list explicit hostnames when DEBUG=False; wildcards are not allowed."
    )

CSRF_TRUSTED_ORIGINS = env_list("CSRF_TRUSTED_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173")
# Auto-add Render host to CSRF trusted origins (https) if present
if _render_host and f"https://{_render_host}" not in CSRF_TRUSTED_ORIGINS:
    CSRF_TRUSTED_ORIGINS.append(f"https://{_render_host}")
# Auto-add Vercel frontend URL to CSRF/CORS if provided via FRONTEND_URL
_frontend_url = env_str("FRONTEND_URL", default="") or env_str("CORS_ALLOWED_ORIGINS", default="")
if _frontend_url:
    # FRONTEND_URL is expected to be single origin like https://xxx.vercel.app
    if _frontend_url.startswith("http") and _frontend_url not in CSRF_TRUSTED_ORIGINS:
        # If CORS_ALLOWED_ORIGINS contains comma list, split
        for origin in env_list("CORS_ALLOWED_ORIGINS", _frontend_url):
            if origin not in CSRF_TRUSTED_ORIGINS and origin.startswith("http"):
                CSRF_TRUSTED_ORIGINS.append(origin)


# ---------------------------------------------------------------------------
# Applications
# ---------------------------------------------------------------------------
INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",

    # Third Party
    "rest_framework",
    "rest_framework_simplejwt",
    "corsheaders",

    # Local Apps
    "accounts",
    "users_profiles",
    "crm_leads",
    "academics",
    "assignments_exams",
    "finance",
    "communications",
    "placements",
    "rag",
]

#: Whether refresh-token rotation retires the token it replaces.
#:
#: Turning this on is what makes a session terminable: without it, every superseded
#: refresh token stays valid until it expires on its own, so a token lifted off a
#: handset could never be revoked.
#:
#: The cost is real and is the reason it is a switch rather than a constant. With
#: ``rest_framework_simplejwt.token_blacklist`` installed, SimpleJWT writes an
#: ``OutstandingToken`` row for *every* refresh token it issues — including on
#: plain login — and login then cannot complete at all if that table is missing.
#: A deploy that ships the code without the migration turns every sign-in into a
#: 500, which is exactly that failure.
#:
#: Three things keep that combination out of production, and they must agree:
#: ``build.sh`` runs ``manage.py migrate`` then ``check --deploy`` (Django runs
#: ``deploy=True`` checks such as ``crm.E004`` *only* under that flag), ``/readyz``
#: reports the missing tables as not-ready, and every worker creates them at boot if
#: they are still absent (``institute_crm.token_revocation``). While the tables are
#: missing, tokens are still issued and rotated — revocation alone is suspended.
#: Set ``JWT_BLACKLIST=false`` to run without the per-login write permanently
#: (sessions are then revoked by expiry only).
JWT_BLACKLIST = env_bool("JWT_BLACKLIST", True)

if JWT_BLACKLIST:
    # Ships its own OutstandingToken/BlacklistedToken tables.
    INSTALLED_APPS.append("rest_framework_simplejwt.token_blacklist")

# drf_spectacular is optional; the API works without it.
HAS_SPECTACULAR = importlib.util.find_spec("drf_spectacular") is not None
if HAS_SPECTACULAR:
    INSTALLED_APPS.append("drf_spectacular")

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "accounts.middleware.AuditLogMiddleware",
]

AUTH_USER_MODEL = "accounts.User"
ROOT_URLCONF = "institute_crm.urls"
WSGI_APPLICATION = "institute_crm.wsgi.application"
ASGI_APPLICATION = "institute_crm.asgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]


# ---------------------------------------------------------------------------
# Database - PostgreSQL only, enforced
# ---------------------------------------------------------------------------
POSTGRES_ENGINE = "django.db.backends.postgresql"

# The project's own PostgreSQL backend: the stock engine plus a single transparent
# retry when a pooled/TLS connection dies mid-statement, which is what turns
# "SSL error: decryption failed or bad record mac" into a 500 for every authenticated
# request. Still PostgreSQL - same driver, same schema, same engine API. See
# institute_crm/postgresql_backend/.
PROJECT_POSTGRES_ENGINE = "institute_crm.postgresql_backend"
SUPPORTED_POSTGRES_ENGINES = frozenset({POSTGRES_ENGINE, PROJECT_POSTGRES_ENGINE})

DB_ENGINE = env_str("DB_ENGINE", default=PROJECT_POSTGRES_ENGINE)
if DB_ENGINE not in SUPPORTED_POSTGRES_ENGINES:
    raise ImproperlyConfigured(
        f"This project requires PostgreSQL. DB_ENGINE was {DB_ENGINE!r}, expected one of "
        f"{sorted(SUPPORTED_POSTGRES_ENGINES)}. SQLite and other backends are not supported: "
        f"the schema relies on PostgreSQL features and the planned RAG corpus requires the "
        f"pgvector extension. Start PostgreSQL (see SETUP.md or `docker compose up db`) "
        f"instead of changing this value."
    )

if importlib.util.find_spec("psycopg2") is None and importlib.util.find_spec("psycopg") is None:
    raise ImproperlyConfigured(
        "No PostgreSQL driver found. Install dependencies with: "
        "pip install -r requirements.txt"
    )


def _tune_persistent_connection(config: dict) -> None:
    """Harden a connection that is reused across requests.

    A worker holds its connection open for ``CONN_MAX_AGE`` seconds, so a connection
    the database has already dropped can be handed to a request as if it were healthy.
    ``CONN_HEALTH_CHECKS`` makes Django ping a reused connection and replace it when
    the ping fails; libpq's TCP keepalives spot the same dead socket from the other
    direction, before a query ever waits on it. Neither changes behaviour for a
    healthy connection - they only make a dropped one cheap to notice.
    """
    config["CONN_HEALTH_CHECKS"] = env_bool("DB_CONN_HEALTH_CHECKS", True)
    options = config.setdefault("OPTIONS", {})
    options.setdefault("connect_timeout", env_int("DB_CONNECT_TIMEOUT", 10))
    options.setdefault("keepalives", 1)
    options.setdefault("keepalives_idle", env_int("DB_KEEPALIVES_IDLE", 30))
    options.setdefault("keepalives_interval", env_int("DB_KEEPALIVES_INTERVAL", 10))
    options.setdefault("keepalives_count", env_int("DB_KEEPALIVES_COUNT", 3))


# Render provides DATABASE_URL; parse it if present (takes precedence over DB_* split vars)
_DATABASE_URL = env_str("DATABASE_URL", default="")
if _DATABASE_URL:
    try:
        import dj_database_url  # type: ignore

        DATABASES = {
            "default": dj_database_url.parse(
                _DATABASE_URL,
                # 30s (not 60s): managed Postgres drops idle TLS sockets aggressively;
                # a shorter reuse window plus CONN_HEALTH_CHECKS + keepalives keeps a
                # "SSL error: bad record mac" from spanning a full minute of 500s.
                conn_max_age=env_int("DB_CONN_MAX_AGE", 30),
                ssl_require=env_bool("DB_SSL_REQUIRE", default=not DEBUG),
            )
        }
        # dj-database-url may return the bare "postgres" alias; force this project's
        # backend so a Render worker gets the reconnect-on-dead-socket behaviour too.
        DATABASES["default"]["ENGINE"] = PROJECT_POSTGRES_ENGINE
    except ImportError as exc:
        raise ImproperlyConfigured(
            "DATABASE_URL is set but dj-database-url is not installed. "
            "Add dj-database-url to requirements.txt or unset DATABASE_URL."
        ) from exc
    _tune_persistent_connection(DATABASES["default"])
else:
    DATABASES = {
        "default": {
            "ENGINE": DB_ENGINE,
            "NAME": env_str("DB_NAME", "Institute_CRM"),
            "USER": env_str("DB_USER", "postgres"),
            "PASSWORD": env_str("DB_PASSWORD", required=True),
            "HOST": env_str("DB_HOST", "127.0.0.1"),
            "PORT": env_str("DB_PORT", "5432"),
            "CONN_MAX_AGE": env_int("DB_CONN_MAX_AGE", 30),
        }
    }
    _tune_persistent_connection(DATABASES["default"])


# ---------------------------------------------------------------------------
# Authentication
# ---------------------------------------------------------------------------
# Argon2id is the preferred hasher: ~5-10x faster to verify than PBKDF2-870k
# on shared cloud CPUs (the dominant cost on the login path) and stronger.
# Existing PBKDF2 hashes keep verifying untouched and are transparently
# re-hashed to Argon2 on the user's next login (see
# `AuthService._authenticate`'s upgrade setter). Requires `argon2-cffi`.
PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.Argon2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2SHA1PasswordHasher",
    "django.contrib.auth.hashers.BCryptSHA256PasswordHasher",
    "django.contrib.auth.hashers.ScryptPasswordHasher",
]
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
     "OPTIONS": {"min_length": 8}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=env_int("JWT_ACCESS_MINUTES", 480)),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=env_int("JWT_REFRESH_DAYS", 7)),
    "ROTATE_REFRESH_TOKENS": True,
    # Tied to JWT_BLACKLIST: rotation without blacklisting leaves every superseded
    # refresh token valid forever, and blacklisting without the app installed is
    # silently inert.
    "BLACKLIST_AFTER_ROTATION": JWT_BLACKLIST,
    "AUTH_HEADER_TYPES": ("Bearer",),
    "UPDATE_LAST_LOGIN": True,
}


# ---------------------------------------------------------------------------
# Internationalisation
# ---------------------------------------------------------------------------
LANGUAGE_CODE = "en-us"
TIME_ZONE = env_str("TIME_ZONE", "Asia/Kolkata")
USE_I18N = True
USE_TZ = True


# ---------------------------------------------------------------------------
# Static & media
# ---------------------------------------------------------------------------
STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
# WhiteNoise compressed + hashed static for Render without nginx
STATICFILES_STORAGE = "whitenoise.storage.CompressedManifestStaticFilesStorage"
WHITENOISE_USE_FINDERS = True

MEDIA_URL = env_str("MEDIA_URL", "/media/")
MEDIA_ROOT = Path(env_str("MEDIA_ROOT", str(BASE_DIR / "media")))

# Upload guardrails for user-supplied images (profile photos, documents).
MAX_UPLOAD_SIZE_BYTES = env_int("MAX_UPLOAD_SIZE_BYTES", 5 * 1024 * 1024)  # 5 MB
ALLOWED_IMAGE_EXTENSIONS = env_list("ALLOWED_IMAGE_EXTENSIONS", "jpg,jpeg,png,webp")

# When credentials are present, user uploads are mirrored to S3 and the object URL is
# stored alongside the local file. Absent credentials, local media is authoritative.
AWS_STORAGE_BUCKET_NAME = env_str("AWS_STORAGE_BUCKET_NAME", "")
AWS_REGION = env_str("AWS_REGION", "ap-south-1")
USE_S3_FOR_UPLOADS = env_bool("USE_S3_FOR_UPLOADS", default=bool(AWS_STORAGE_BUCKET_NAME))

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"


# ---------------------------------------------------------------------------
# CORS
# ---------------------------------------------------------------------------
CORS_ALLOWED_ORIGINS = env_list(
    "CORS_ALLOWED_ORIGINS",
    # :8081 covers `expo start --web`; native builds ignore CORS but web builds fail
    # closed without it.
    "http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000,"
    "http://localhost:8081,http://127.0.0.1:8081",
)
CORS_ALLOW_ALL_ORIGINS = env_bool("CORS_ALLOW_ALL_ORIGINS", default=False)
CORS_ALLOW_CREDENTIALS = True
# Auto-add FRONTEND_URL (Vercel) to CORS if provided
_frontend_for_cors = env_str("FRONTEND_URL", default="")
if _frontend_for_cors and _frontend_for_cors not in CORS_ALLOWED_ORIGINS:
    # Support single origin or comma list
    for _o in [o.strip() for o in _frontend_for_cors.split(",") if o.strip()]:
        if _o not in CORS_ALLOWED_ORIGINS:
            CORS_ALLOWED_ORIGINS.append(_o)
if not DEBUG and CORS_ALLOW_ALL_ORIGINS:
    raise ImproperlyConfigured(
        "CORS_ALLOW_ALL_ORIGINS cannot be enabled when DEBUG=False. "
        "List explicit origins in CORS_ALLOWED_ORIGINS instead."
    )


# ---------------------------------------------------------------------------
# Django REST Framework
# ---------------------------------------------------------------------------
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": (
        # JWT + first-login gate: a provisioned account with a pending temporary
        # password change can only reach me/change-password/recovery/logout.
        "accounts.authentication.PasswordChangeGateJWTAuthentication",
    ),
    "DEFAULT_PERMISSION_CLASSES": (
        "rest_framework.permissions.IsAuthenticated",
    ),
    "DEFAULT_RENDERER_CLASSES": (
        "institute_crm.renderers.StandardResponseRenderer",
        "rest_framework.renderers.BrowsableAPIRenderer",
    ),
    "EXCEPTION_HANDLER": "institute_crm.renderers.custom_exception_handler",
    "DEFAULT_THROTTLE_RATES": {
        "anon": env_str("THROTTLE_ANON", "60/min"),
        "user": env_str("THROTTLE_USER", "1000/hour"),
        # Reserved for the future public assistant endpoint.
        "assistant_anon": env_str("THROTTLE_ASSISTANT_ANON", "10/min"),
        "assistant_user": env_str("THROTTLE_ASSISTANT_USER", "60/min"),
    },
}

if HAS_SPECTACULAR:
    REST_FRAMEWORK["DEFAULT_SCHEMA_CLASS"] = "drf_spectacular.openapi.AutoSchema"
    SPECTACULAR_SETTINGS = {
        "TITLE": "Coaching Institute CRM & ERP API",
        "DESCRIPTION": (
            "Multi-branch coaching institute CRM backend: RBAC via JWT, AWS-backed "
            "notifications and storage, PostgreSQL persistence."
        ),
        "VERSION": "1.0.0",
        "SERVE_INCLUDE_SCHEMA": False,
        "ENUM_NAME_OVERRIDES": {
            "CourseEnrolmentStatusEnum": "academics.models.CourseEnrolment.STATUS_CHOICES",
            "AttendanceStatusEnum": "academics.models.Attendance.STATUS_CHOICES",
            "FollowUpStatusEnum": "crm_leads.models.FollowUp.STATUS_CHOICES",
            "InstallmentStatusEnum": "finance.models.Installment.STATUS_CHOICES",
            "RefundStatusEnum": "finance.models.Refund.STATUS_CHOICES",
        },
    }


# ---------------------------------------------------------------------------
# RAG platform flags (see RAG_IMPLEMENTATION_PLAN.md)
# ---------------------------------------------------------------------------
# The `rag` app exists and mounts at `/api/v1/rag/`. These flags keep the vector
# pipeline disabled unless explicitly enabled, so nothing can run a
# half-configured embedding index.
RAG_ENABLED = env_bool("RAG_ENABLED", default=False)
RAG_VECTOR_REPOSITORY = "fake" if IS_TESTING else env_str("RAG_VECTOR_REPOSITORY", "pgvector")
RAG_EMBEDDING_MODEL = env_str("RAG_EMBEDDING_MODEL", "text-embedding-3-small")
RAG_EMBEDDING_DIMENSIONS = env_int("RAG_EMBEDDING_DIMENSIONS", 1536)


# ---------------------------------------------------------------------------
# Celery / Redis (WhatsApp dispatch queue - see WHATSAPP_NOTIFICATION_IMPLEMENTATION_PLAN.md)
# ---------------------------------------------------------------------------
CELERY_BROKER_URL = env_str(
    "CELERY_BROKER_URL",
    default="",
)
# Allow deriving a Upstash TLS broker URL from the REST credentials when no explicit
# broker URL is set. Upstash exposes the same host over TLS TCP on 6379.
if not CELERY_BROKER_URL:
    _upstash_rest = env_str("UPSTASH_REDIS_REST_URL", "")
    _upstash_token = env_str("UPSTASH_REDIS_REST_TOKEN", "")
    if _upstash_rest and _upstash_token:
        _host = _upstash_rest.replace("https://", "").replace("http://", "").strip("/")
        CELERY_BROKER_URL = f"rediss://default:{_upstash_token}@{_host}:6379?ssl_cert_reqs=CERT_NONE"
CELERY_RESULT_BACKEND = env_str("CELERY_RESULT_BACKEND", CELERY_BROKER_URL)
CELERY_TASK_ALWAYS_EAGER = env_bool("CELERY_TASK_ALWAYS_EAGER", default=IS_TESTING)
CELERY_TASK_EAGER_PROPAGATES = True
CELERY_BROKER_CONNECTION_RETRY_ON_STARTUP = True
CELERY_TASK_DEFAULT_QUEUE = "default"
CELERY_ACCEPT_CONTENT = ["json"]
CELERY_TASK_SERIALIZER = "json"
CELERY_RESULT_SERIALIZER = "json"
CELERY_TIMEZONE = TIME_ZONE
# Stay under Meta's 80 msg/s ceiling with headroom.
CELERY_TASK_ANNOTATIONS = {}

# ---------------------------------------------------------------------------
# WhatsApp Business Platform (Meta Cloud API)
# ---------------------------------------------------------------------------
WHATSAPP_ENABLED = env_bool("WHATSAPP_ENABLED", default=True)
WHATSAPP_PROVIDER = env_str("WHATSAPP_PROVIDER", "MOCK")  # META_CLOUD | AWS_EUM | MOCK
WHATSAPP_PHONE_NUMBER_ID = env_str("WHATSAPP_PHONE_NUMBER_ID", "")
WHATSAPP_ACCESS_TOKEN = env_str("WHATSAPP_ACCESS_TOKEN", "")
WHATSAPP_APP_SECRET = env_str("WHATSAPP_APP_SECRET", "")
WHATSAPP_WEBHOOK_VERIFY_TOKEN = env_str("WHATSAPP_WEBHOOK_VERIFY_TOKEN", "")
WHATSAPP_BUSINESS_ACCOUNT_ID = env_str("WHATSAPP_BUSINESS_ACCOUNT_ID", "")
WHATSAPP_GRAPH_API_VERSION = env_str("WHATSAPP_GRAPH_API_VERSION", "v19.0")
# Monthly conversation spend cap in USD; 0 disables enforcement.
WHATSAPP_MONTHLY_BUDGET_USD = env_str("WHATSAPP_MONTHLY_BUDGET_USD", "0")


# ---------------------------------------------------------------------------
# Security headers (applied when running without DEBUG)
# ---------------------------------------------------------------------------
# TLS is terminated at the load balancer (Elastic Beanstalk/ALB HTTPS listener,
# Render edge): it forwards to this app over plain HTTP on port 80/8000. Without
# trusting its header Django sees an insecure request and, with
# SECURE_SSL_REDIRECT on, answers 301 to https://<host>/... - which the load
# balancer hands straight back to the same target, looping ("Network error:
# Could not reach the API") and failing ELB health checks with a 301 instead of
# 200. The load balancer sets X-Forwarded-Proto: https on HTTPS requests, so
# trust it: Django then treats those requests as secure and does not redirect.
# This must not live inside `if not DEBUG` - the block below is skipped entirely
# when DEBUG=True in the EB environment, silently dropping the trust.
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
# ELB/EB health checks are plain-HTTP probes sent directly to the target; they
# carry no X-Forwarded-Proto: https, so the proxy header alone never stops them
# being 301'd. Exempt the probe paths (and "/" - Elastic Beanstalk's default
# health-check URL) from the HTTPS redirect so they answer 200/503 directly.
# Patterns are matched against the path with the leading "/" stripped.
SECURE_REDIRECT_EXEMPT = [
    r"^healthz/?$",
    r"^health/?$",
    r"^readyz/?$",
    r"^ready/?$",
    r"^$",
]
if not DEBUG:
    SECURE_SSL_REDIRECT = env_bool("SECURE_SSL_REDIRECT", default=True)
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_CONTENT_TYPE_NOSNIFF = True
    X_FRAME_OPTIONS = "DENY"

# ---------------------------------------------------------------------------
# HSTS - explicit and visible to `manage.py check --deploy`.
#
# `SECURE_HSTS_SECONDS` is defined *unconditionally* (not only inside `if not
# DEBUG`) so the deploy check always inspects a concrete integer and cannot emit
# `security.W004`. It is **disabled in local development** (0 when DEBUG) and
# enabled in production with a conservative 1-year default. Only enable HSTS
# when HTTPS is guaranteed end-to-end at the public edge (e.g. Render terminates
# TLS and forwards `X-Forwarded-Proto: https`, see `SECURE_PROXY_SSL_HEADER`
# above). `SECURE_SSL_REDIRECT` is independent; on Render TLS is terminated at
# the proxy, so it stays disabled there to avoid redirect loops.
SECURE_HSTS_SECONDS = env_int("SECURE_HSTS_SECONDS", 31536000 if not DEBUG else 0)
# `includeSubDomains` commits *every* subdomain to HTTPS-only; `preload` is an
# effectively irreversible list submission. Both default OFF and require an
# explicit, informed opt-in env var.
SECURE_HSTS_INCLUDE_SUBDOMAINS = env_bool("SECURE_HSTS_INCLUDE_SUBDOMAINS", default=False)
SECURE_HSTS_PRELOAD = env_bool("SECURE_HSTS_PRELOAD", default=False)


# ---------------------------------------------------------------------------
# Transactional email - Amazon SES (production) via accounts.services.email_provider
# (see accounts.services.welcome_email)
# ---------------------------------------------------------------------------
# Production delivery is the SES API provider (EMAIL_PROVIDER=ses): boto3
# ses:SendEmail, credentials from the host chain (Elastic Beanstalk instance
# role needs ses:SendEmail). The sender must be on an SES-verified domain in
# AWS_SES_REGION. UNTIL SES production access is granted, EMAIL_PROVIDER=resend
# sends via the Resend HTTP API instead (sender on a Resend-verified domain;
# RESEND_API_KEY below) - flip EMAIL_PROVIDER back to "ses" when SES is approved,
# no code change needed. Django's SMTP backend below is only used by the legacy
# EMAIL_PROVIDER=smtp path (local dev / Gmail / SES SMTP credentials).
EMAIL_BACKEND = env_str("EMAIL_BACKEND", "django.core.mail.backends.smtp.EmailBackend")
EMAIL_HOST = env_str("EMAIL_HOST", "")
EMAIL_PORT = env_int("EMAIL_PORT", 587)
EMAIL_USE_TLS = env_bool("EMAIL_USE_TLS", default=True)
# Seconds to wait on the SMTP socket before giving up; email errors never block
# admission, but this keeps the HTTP response inside the frontend timeout.
EMAIL_TIMEOUT = env_int("EMAIL_TIMEOUT", 10)
# SECRET (smtp provider only): SMTP username/password; read ONLY from the
# backend environment; never commit, log, or expose. The SES API provider
# needs no env credentials. (GMAIL_USERNAME/GMAIL_APP_PASSWORD remain as
# fallback aliases for an existing Gmail SMTP setup during migration.)
EMAIL_HOST_USER = env_str("EMAIL_HOST_USER", "") or env_str("GMAIL_USERNAME", "")
EMAIL_HOST_PASSWORD = env_str("EMAIL_HOST_PASSWORD", "") or env_str("GMAIL_APP_PASSWORD", "")
# SES: region where the sending domain identity is verified. Falls back to
# AWS_REGION (above); set explicitly on Elastic Beanstalk to the SES region.
AWS_SES_REGION = env_str("AWS_SES_REGION", "") or AWS_REGION
# Resend (interim provider, EMAIL_PROVIDER=resend): RESEND_API_KEY is a SECRET
# (``re_...``) - read ONLY from the backend environment; never commit, log, or
# expose it. RESEND_FROM_EMAIL must be on a domain verified in Resend (or
# onboarding@resend.dev for owner-only test sends). When switching back to SES,
# clear RESEND_FROM_EMAIL (or point it at the SES-verified sender).
RESEND_API_KEY = env_str("RESEND_API_KEY", "")
RESEND_FROM_EMAIL = env_str("RESEND_FROM_EMAIL", "").strip()
# Sender address for outgoing mail; read from the environment. For SES this
# must be an address on the verified domain, e.g. no-reply@verified-domain;
# for Resend, an address on a Resend-verified domain.
# Precedence: RESEND_FROM_EMAIL > SES_FROM_EMAIL > AWS_SES_SENDER_EMAIL (also
# read by aws_services notification service) > DEFAULT_FROM_EMAIL >
# GMAIL_FROM_EMAIL.
DEFAULT_FROM_EMAIL = (
    RESEND_FROM_EMAIL
    or env_str("SES_FROM_EMAIL", "").strip()
    or env_str("AWS_SES_SENDER_EMAIL", "").strip()
    or env_str("DEFAULT_FROM_EMAIL", "").strip()
    or env_str("GMAIL_FROM_EMAIL", "").strip()
    or EMAIL_HOST_USER.strip()
)
# Optional sender display name; defaults to institute name when empty.
EMAIL_FROM_NAME = env_str("EMAIL_FROM_NAME", "")
#
# NOTHING sends by default. A welcome email goes out only when WELCOME_EMAIL_ENABLED=true
# AND a provider is configured. EMAIL_PROVIDER=console (default) does sanitized local
# logging with no network and no secrets; EMAIL_PROVIDER=ses sends via the SES API
# (production, once SES access is granted); EMAIL_PROVIDER=resend sends via the
# Resend HTTP API (interim, until SES production access); EMAIL_PROVIDER=smtp
# sends through the Django SMTP backend above.
EMAIL_PROVIDER = env_str("EMAIL_PROVIDER", "console").strip().lower() or "console"
WELCOME_EMAIL_ENABLED = env_bool("WELCOME_EMAIL_ENABLED", default=False)
# Test mode (default ON) is fail closed: mail goes ONLY to explicit allowlisted test
# recipients, never silently to a student's real address.
WELCOME_EMAIL_TEST_MODE = env_bool("WELCOME_EMAIL_TEST_MODE", default=True)
WELCOME_EMAIL_TEST_RECIPIENTS = env_list("WELCOME_EMAIL_TEST_RECIPIENTS", "")
STUDENT_PORTAL_LOGIN_URL = env_str("STUDENT_PORTAL_LOGIN_URL", "")
INSTITUTE_NAME = env_str("INSTITUTE_NAME", "Infinite Graphix Technologies Private Limited")


# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
# The codebase logs under the `institute_crm.*` namespace (per-app children such as
# `institute_crm.finance`). Without this config those records were discarded.
LOG_LEVEL = env_str("LOG_LEVEL", "INFO" if not DEBUG else "DEBUG")

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "verbose": {
            "format": "{asctime} {levelname:<8} {name} {message}",
            "style": "{",
        },
        "simple": {"format": "{levelname} {message}", "style": "{"},
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "verbose",
        },
    },
    "root": {"handlers": ["console"], "level": "WARNING"},
    "loggers": {
        "django": {"handlers": ["console"], "level": "INFO", "propagate": False},
        "django.db.backends": {
            "handlers": ["console"],
            "level": env_str("SQL_LOG_LEVEL", "WARNING"),
            "propagate": False,
        },
        "institute_crm": {"handlers": ["console"], "level": LOG_LEVEL, "propagate": False},
    },
}
