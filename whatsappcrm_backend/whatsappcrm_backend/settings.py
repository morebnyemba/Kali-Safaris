# whatsappcrm_backend/whatsappcrm_backend/settings.py

import os
from pathlib import Path
from datetime import timedelta
import dotenv # For loading .env file
from celery.schedules import crontab

try:
    import csp as csp_package
except Exception:
    csp_package = None

# Build paths inside the project like this: BASE_DIR / 'subdir'.
BASE_DIR = Path(__file__).resolve().parent.parent

# --- Environment Variables ---
# Load .env file from the project root
dotenv_file = BASE_DIR / '.env'
if os.path.isfile(dotenv_file):
    dotenv.load_dotenv(dotenv_file)

# Quick-start development settings - unsuitable for production
# See https://docs.djangoproject.com/en/5.1/howto/deployment/checklist/

# SECURITY WARNING: keep the secret key used in production secret!
SECRET_KEY = os.getenv('DJANGO_SECRET_KEY', 'django-insecure-fallback-key-for-dev-only-replace-me-in-env') # Ensure this is in your .env

# SECURITY WARNING: don't run with debug turned on in production!
DEBUG = os.getenv('DJANGO_DEBUG', 'True') == 'True' # Default to True for dev if not set

# --- Allowed Hosts ---
# Add your backend domain here. For WebSocket connections to work with
# AllowedHostsOriginValidator, you must also include your frontend domain.
ALLOWED_HOSTS_STRING = os.getenv(
    'DJANGO_ALLOWED_HOSTS',
    'localhost,127.0.0.1,backend.kalaisafaris.com,dashboard.kalaisafaris.com,testbackend.worldbet2.com,www.testbackend.worldbet2.com,kalaisafaris.com'
)
ALLOWED_HOSTS = [host.strip() for host in ALLOWED_HOSTS_STRING.split(',') if host.strip()]

# Internal service-to-service requests (e.g., Next.js proxy -> Django in Docker)
# may use container DNS names rather than public domains.
for internal_host in ('backend',):
    if internal_host not in ALLOWED_HOSTS:
        ALLOWED_HOSTS.append(internal_host)

# --- Request size ---
# Website checkout posts passenger ID photos/PDFs as base64 inside the JSON body.
# Django's 2.5 MB default rejected a single phone photo (surfacing as "Invalid JSON").
DATA_UPLOAD_MAX_MEMORY_SIZE = int(os.getenv('DJANGO_DATA_UPLOAD_MAX_MB', '20')) * 1024 * 1024

# --- CSRF Trusted Origins ---
# Add your frontend domains that will make state-changing requests (POST, PUT, etc.).
# This is crucial for your React frontend to be able to log in and submit data.

# Ensure backend.kalaisafaris.com is included for CSRF
CSRF_TRUSTED_ORIGINS_STRING = os.getenv(
    'CSRF_TRUSTED_ORIGINS',
    'http://localhost:5173,http://127.0.0.1:5173,https://dashboard.kalaisafaris.com,http://dashboard.kalaisafaris.com,https://backend.kalaisafaris.com,http://backend.kalaisafaris.com,https://testbackend.worldbet2.com,https://www.testbackend.worldbet2.com,https://kalaisafaris.com,http://kalaisafaris.com'
)
if 'https://backend.kalaisafaris.com' not in CSRF_TRUSTED_ORIGINS_STRING:
    CSRF_TRUSTED_ORIGINS_STRING += ',https://backend.kalaisafaris.com'
if 'http://backend.kalaisafaris.com' not in CSRF_TRUSTED_ORIGINS_STRING:
    CSRF_TRUSTED_ORIGINS_STRING += ',http://backend.kalaisafaris.com'
CSRF_TRUSTED_ORIGINS = [origin.strip() for origin in CSRF_TRUSTED_ORIGINS_STRING.split(',') if origin.strip()]


# Application definition
INSTALLED_APPS = [
    'channels', # Channels must be listed first
    'jazzmin', # Jazzmin must be before django.contrib.admin
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',

    # Third-party apps
    'rest_framework',
    'rest_framework_simplejwt',
    'rest_framework_simplejwt.token_blacklist', 
    'csp', # For Content Security Policy
    'corsheaders',
    'django_filters',
    'django_celery_results',
    'django_celery_beat',
    'media_manager.apps.MediaManagerConfig',
    'django_extensions', # Useful for development, optional
    'drf_spectacular', # For OpenAPI schema generation
    'django_prometheus', # For metrics collection

    # Our apps
    "paynow_integration.apps.PaynowIntegrationConfig",
    "stats",
    'meta_integration.apps.MetaIntegrationConfig',
    'conversations.apps.ConversationsConfig',
    'flows.apps.FlowsConfig',
    'products_and_services.apps.ProductsAndServicesConfig',
    'notifications.apps.NotificationsConfig',
    'customer_data.apps.CustomerDataConfig',
    'ai_integration.apps.AiIntegrationConfig',
    'pdfs.apps.PdfsConfig',
    
]
INSTALLED_APPS.insert(0, 'email_integration.apps.EmailIntegrationConfig') # Add our new app
INSTALLED_APPS.append('omari_integration.apps.OmariIntegrationConfig')
INSTALLED_APPS.append('cbz_integration.apps.CBZIntegrationConfig')

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware', # WhiteNoise middleware
    'django.contrib.sessions.middleware.SessionMiddleware', 
    'corsheaders.middleware.CorsMiddleware', # Should be placed high
    'csp.middleware.CSPMiddleware', # Should be placed after security/cors middleware
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware', 
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'whatsappcrm_backend.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'], # Optional project-level templates
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'whatsappcrm_backend.wsgi.application'
ASGI_APPLICATION = 'whatsappcrm_backend.asgi.application' # Crucial for Django Channels


# Database
DATABASES = {
    'default': {
        'ENGINE': os.getenv('DB_ENGINE', 'django.db.backends.postgresql'),
        'NAME': os.getenv('DB_NAME', 'whatsapp_crm_dev'),
        'USER': os.getenv('DB_USER', 'crm_user'),
        'PASSWORD': os.getenv('DB_PASSWORD', ''),
        'HOST': os.getenv('DB_HOST', 'db'),
        'PORT': os.getenv('DB_PORT', '5432'),
    }
}

# Password validation
AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

# Internationalization
LANGUAGE_CODE = 'en-us'
TIME_ZONE = 'Africa/Harare' 
USE_I18N = True
USE_TZ = True 

# Static files
# Static files
STATIC_URL = '/static/' 
STATIC_ROOT = BASE_DIR / 'staticfiles' # For production `collectstatic`

# Media files (user-uploaded content)
MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'mediafiles' # Path where user-uploaded files will be stored.

# --- Email Settings ---
# For sending emails (e.g., confirmations, notifications).
# These should be configured in your .env file for production.
EMAIL_BACKEND = os.getenv('EMAIL_BACKEND', 'django.core.mail.backends.smtp.EmailBackend')
EMAIL_HOST = os.getenv('EMAIL_HOST', 'mail.kalaisafaris.com')
EMAIL_PORT = int(os.getenv('EMAIL_PORT', 587))
EMAIL_USE_TLS = os.getenv('EMAIL_USE_TLS', 'True') == 'True'
EMAIL_HOST_USER = os.getenv('EMAIL_HOST_USER', 'bookings@kalaisafaris.com')
# SECURITY WARNING: Do not hardcode passwords. This should be in your .env file.
EMAIL_HOST_PASSWORD = os.getenv('EMAIL_HOST_PASSWORD', 'your-email-password')

DEFAULT_FROM_EMAIL = os.getenv('DEFAULT_FROM_EMAIL', 'Kalai Safaris <bookings@kalaisafaris.com>')
# Without a timeout a stalled mail server would hang the worker sending booking emails.
EMAIL_TIMEOUT = int(os.getenv('EMAIL_TIMEOUT', 20))

# Customer-facing website, used to build secure 'manage booking' links.
PUBLIC_SITE_URL = os.getenv('PUBLIC_SITE_URL', 'https://kalaisafaris.com').rstrip('/')
# Staff dashboard, linked from staff alert emails.
DASHBOARD_URL = os.getenv('DASHBOARD_URL', 'https://dashboard.kalaisafaris.com').rstrip('/')
# Staff alerts (payments, booking changes): emailed to these addresses (the reliable channel;
# the default is the reservation@ mailbox from deploy/mailcow/README.md)
# and sent on WhatsApp to these user groups (needs Meta-approved templates + linked contacts).
STAFF_ALERT_EMAILS = [e.strip() for e in os.getenv('STAFF_ALERT_EMAILS', 'reservation@kalaisafaris.com').split(',') if e.strip()]
STAFF_ALERT_GROUPS = [g.strip() for g in os.getenv('STAFF_ALERT_GROUPS', 'System Admins,Sales Team,Finance Team').split(',') if g.strip()]

# Default primary key field type
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# --- Django REST Framework Settings ---
REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': (
        'rest_framework_simplejwt.authentication.JWTAuthentication',
        'rest_framework.authentication.SessionAuthentication', # For browsable API & Django Admin
    ),
    'DEFAULT_PERMISSION_CLASSES': (
        'rest_framework.permissions.IsAuthenticated', # Default to requiring authentication
    ),
    'DEFAULT_PAGINATION_CLASS': 'whatsappcrm_backend.pagination.StandardPagination',
    'PAGE_SIZE': 20,
    # Without these, every viewset's filterset_fields / search_fields /
    # ordering_fields was silently ignored.
    'DEFAULT_FILTER_BACKENDS': (
        'django_filters.rest_framework.DjangoFilterBackend',
        'rest_framework.filters.SearchFilter',
        'rest_framework.filters.OrderingFilter',
    ),
}

# --- Simple JWT Settings ---
SIMPLE_JWT = {
    'ACCESS_TOKEN_LIFETIME': timedelta(minutes=int(os.getenv('JWT_ACCESS_TOKEN_LIFETIME_MINUTES', '60'))),
    'REFRESH_TOKEN_LIFETIME': timedelta(days=int(os.getenv('JWT_REFRESH_TOKEN_LIFETIME_DAYS', '7'))),
    'ROTATE_REFRESH_TOKENS': os.getenv('JWT_ROTATE_REFRESH_TOKENS', 'True') == 'True',
    'BLACKLIST_AFTER_ROTATION': os.getenv('JWT_BLACKLIST_AFTER_ROTATION', 'True') == 'True',
    'UPDATE_LAST_LOGIN': os.getenv('JWT_UPDATE_LAST_LOGIN', 'False') == 'True',
    'ALGORITHM': 'HS256',
    'SIGNING_KEY': SECRET_KEY, 
    'VERIFYING_KEY': None, 
    'AUDIENCE': None, 'ISSUER': None, 'JWK_URL': None, 'LEEWAY': timedelta(seconds=0),
    'AUTH_HEADER_TYPES': ('Bearer',), 
    'AUTH_HEADER_NAME': 'HTTP_AUTHORIZATION',
    'USER_ID_FIELD': 'id', 'USER_ID_CLAIM': 'user_id',
    'USER_AUTHENTICATION_RULE': 'rest_framework_simplejwt.authentication.default_user_authentication_rule',
    'AUTH_TOKEN_CLASSES': ('rest_framework_simplejwt.tokens.AccessToken',),
    'TOKEN_TYPE_CLAIM': 'token_type', 'JTI_CLAIM': 'jti',
    'SLIDING_TOKEN_REFRESH_EXP_CLAIM': 'refresh_exp',
    'SLIDING_TOKEN_LIFETIME': timedelta(minutes=int(os.getenv('JWT_SLIDING_TOKEN_LIFETIME_MINUTES', '5'))),
    'SLIDING_TOKEN_REFRESH_LIFETIME': timedelta(days=int(os.getenv('JWT_SLIDING_TOKEN_REFRESH_LIFETIME_DAYS', '1'))),
}

# --- CORS Settings ---
# This tells the browser that it's safe to accept cross-origin requests from your frontend.
CORS_ALLOWED_ORIGINS_STRING = os.getenv(
    'CORS_ALLOWED_ORIGINS',
    'http://localhost:5173,http://127.0.0.1:5173,https://dashboard.kalaisafaris.com,http://dashboard.kalaisafaris.com,https://testbackend.worldbet2.com,https://www.testbackend.worldbet2.com,https://kalaisafaris.com,http://kalaisafaris.com'
)
CORS_ALLOWED_ORIGINS = [origin.strip() for origin in CORS_ALLOWED_ORIGINS_STRING.split(',') if origin.strip()]
CORS_ALLOWED_ORIGIN_REGEXES = [
    r'^https?://([a-z0-9-]+\.)*kalaisafaris\.com$',
    r'^https?://localhost(:\d+)?$',
    r'^https?://127\.0\.0\.1(:\d+)?$',
]
CORS_ALLOW_CREDENTIALS = True

# --- Celery Configuration ---
# Ensure your Redis server is running and accessible at this URL.
CELERY_BROKER_URL = os.getenv('CELERY_BROKER_URL', 'redis://localhost:6379/0')
CELERY_RESULT_BACKEND = 'django-db' # Use a different DB for results
CELERY_ACCEPT_CONTENT = ['json'] # Content types to accept
CELERY_TASK_SERIALIZER = 'json'  # How tasks are serialized
CELERY_RESULT_SERIALIZER = 'json'# How results are serialized
CELERY_TIMEZONE = TIME_ZONE # Use Django's timezone (should be 'UTC')
CELERY_TASK_TRACK_STARTED = True # Optional: To track if a task has started
CELERY_TASK_TIME_LIMIT = int(os.getenv('CELERY_TASK_TIME_LIMIT_SECONDS', '1800')) # Optional: Hard time limit for tasks (e.g., 30 minutes)
CELERY_RESULT_EXTENDED = True
CELERY_CACHE_BACKEND = 'django-cache'

# --- NEW: Celery Task Queues and Routing ---
# Define queues for different types of workloads.
from kombu import Queue
CELERY_TASK_DEFAULT_QUEUE = 'celery'

CELERY_TASK_QUEUES = (
    Queue('celery', routing_key='celery'), # Default queue for I/O-bound tasks
    Queue('flow', routing_key='flow'),
    Queue('message_sending', routing_key='message_sending'),
    Queue('cpu_heavy', routing_key='cpu_heavy'),
)

# Route tasks to specific queues.
# By default, tasks go to the 'celery' queue.
# Add any CPU-intensive tasks to the 'cpu_heavy' queue.
CELERY_TASK_ROUTES = {
    # Flow engine and conversation progression tasks.
    'flows.tasks.process_flow_for_message_task': {'queue': 'flow'},
    'flows.tasks.handle_ai_conversation_task': {'queue': 'flow'},
    'flows.tasks.cleanup_idle_conversations_task': {'queue': 'flow'},

    # Outbound messaging tasks.
    'meta_integration.tasks.send_whatsapp_message_task': {'queue': 'message_sending'},
    'meta_integration.tasks.send_read_receipt_task': {'queue': 'message_sending'},

    # Example: Route a hypothetical report generation task to the CPU-heavy queue.
    # 'reports.tasks.generate_monthly_report': {'queue': 'cpu_heavy'},
    'media_manager.tasks.trigger_media_asset_sync_task': {'queue': 'cpu_heavy'},
    # Route the consolidated Gemini processing task to the CPU-heavy queue.
    'email_integration.process_attachment_with_gemini': {'queue': 'cpu_heavy'},
}


# --- Channels (WebSocket) Configuration ---
# For development, you can use the in-memory backend.
# For production, Redis is strongly recommended.
CHANNEL_LAYERS = {
    "default": {
        # Use Redis in production for a robust, scalable channel layer
        "BACKEND": "channels_redis.core.RedisChannelLayer",
        "CONFIG": {
            # In a Docker environment, 'localhost' refers to the container itself.
            # You must use the service name of the Redis container (e.g., 'redis') and password
            # as defined in your docker-compose.yml file.
            "hosts": [os.getenv('REDIS_URL', 'redis://redis:6379/1')],
        },
        # Use in-memory for local development if you don't have Redis running
        # "BACKEND": "channels.layers.InMemoryChannelLayer"
    },
}

# For Celery Beat (scheduled tasks)
CELERY_BEAT_SCHEDULER = 'django_celery_beat.schedulers:DatabaseScheduler'
# Celery Beat schedule can be configured here. It is currently empty.
CELERY_BEAT_SCHEDULE = {
    'check-24h-window-reminders': {
        'task': 'notifications.tasks.check_and_send_24h_window_reminders',
        # Runs every hour at the top of the hour.
        'schedule': crontab(minute=0, hour='*'),
    },
    'cancel-stale-website-drafts': {
        'task': 'customer_data.cancel_stale_website_drafts',
        # Nightly at 02:17 (CELERY_TIMEZONE): unpaid website checkout drafts older than 48h.
        'schedule': crontab(minute=17, hour=2),
    },
    'send-balance-reminders': {
        'task': 'customer_data.send_balance_reminders',
        # Daily at 09:07 Harare time: balance notices, and unpaid bookings past their grace period moved to hold.
        'schedule': crontab(minute=7, hour=9),
    },
    'cleanup-idle-conversations': {
        'task': 'flows.cleanup_idle_conversations_task',
        # Runs every 5 minutes to check for idle sessions.
        'schedule': crontab(minute='*/5'),
    },
    # 'fetch-mailu-attachments-periodically': {
    #     'task': 'email_integration.fetch_email_attachments_task',
    #     'schedule': 5.0,  # This is now replaced by the idle_email_fetcher service
    # },
}

# --- Application-Specific Settings ---
CONVERSATION_EXPIRY_DAYS = int(os.getenv('CONVERSATION_EXPIRY_DAYS', '60'))
ADMIN_WHATSAPP_NUMBER = os.getenv('ADMIN_WHATSAPP_NUMBER', None) # e.g., '15551234567'
ADMIN_NOTIFICATION_FALLBACK_TEMPLATE_NAME = os.getenv('ADMIN_NOTIFICATION_FALLBACK_TEMPLATE_NAME', 'admin_notification_alert')


# --- Logging Configuration ---
_LOGS_DIR = BASE_DIR / 'logs'
_LOGS_DIR.mkdir(exist_ok=True)

LOGGING = {
    'version': 1, 'disable_existing_loggers': False,
    'formatters': {
        'verbose': {'format': '{levelname} {asctime} {module} {process:d} {thread:d} {message}', 'style': '{'},
        'simple': {'format': '[{asctime}] {levelname} {module} {message}', 'style': '{', 'datefmt': '%Y-%m-%d %H:%M:%S'},
        # Audit formatter: full ISO timestamp + logger name for traceability
        'audit': {
            'format': '[{asctime}] {levelname} {name} {message}',
            'style': '{',
            'datefmt': '%Y-%m-%dT%H:%M:%S',
        },
    },
    'handlers': {
        'console': {'class': 'logging.StreamHandler', 'formatter': 'simple'},
        # Rotating file handler — writes all iVeri request/response audit events.
        # Max 10 MB per file, 5 backups kept (iveri_audit.log, .1, .2 … .5).
        'iveri_audit_file': {
            'class': 'logging.handlers.RotatingFileHandler',
            'filename': str(_LOGS_DIR / 'iveri_audit.log'),
            'maxBytes': 10 * 1024 * 1024,  # 10 MB
            'backupCount': 5,
            'formatter': 'audit',
            'encoding': 'utf-8',
        },
    },
    'root': {'handlers': ['console'], 'level': 'INFO'},
    'loggers': {
        'django': {'handlers': ['console'], 'level': os.getenv('DJANGO_LOG_LEVEL', 'INFO'), 'propagate': False},
        'django.request': {'handlers': ['console'], 'level': 'ERROR', 'propagate': False},
        'celery': {'handlers': ['console'], 'level': 'INFO', 'propagate': True},
        'meta_integration': {'handlers': ['console'], 'level': 'DEBUG', 'propagate': False},
        'conversations': {'handlers': ['console'], 'level': 'DEBUG', 'propagate': False},
        'flows': {'handlers': ['console'], 'level': 'DEBUG', 'propagate': False},
        'customer_data': {'handlers': ['console'], 'level': 'DEBUG', 'propagate': False},
        'cbz_integration': {'handlers': ['console'], 'level': 'DEBUG', 'propagate': False},
        'omari_integration': {'handlers': ['console'], 'level': 'DEBUG', 'propagate': False},
        # Dedicated audit trail for every iVeri API call — written to iveri_audit.log
        # and also echoed to console so Docker/systemd log capture picks it up too.
        'cbz_integration.audit': {
            'handlers': ['iveri_audit_file', 'console'],
            'level': 'DEBUG',
            'propagate': False,
        },
    },
}

WHATSAPP_APP_SECRET = os.getenv('WHATSAPP_APP_SECRET', None)
# --- Jazzmin Admin Theme Settings ---
JAZZMIN_SETTINGS = {
    "site_title": "Kalai Safaris",
    "site_header": os.getenv('SITE_HEADER', 'Kalai Safaris CRM'),
    "site_brand": "KS",
    "site_logo_classes": "img-circle",
    # Path to logo, relative to static files.
    # It should not include /static/ in the path.
    "site_logo": "admin/img/kalai_safaris_logo.png", # You will need to add this logo
    "welcome_sign": "Welcome to the Kalai Safaris Admin",
    "copyright": "Slyker Tech Web Services and Partners.",
    "search_model": [
        "auth.User", 
        "customer_data.CustomerProfile", 
        "products_and_services.Tour", 
        "customer_data.Booking"
    ],
    "user_avatar": None,
    "topmenu_links": [
        {"name": "Home", "url": "admin:index", "permissions": ["auth.view_user"]},
        {"model": "auth.User"},
    ],
    "show_sidebar": True,
    "navigation_expanded": True,
    "hide_apps": [],
    "hide_models": [],
    "icons": {
        "auth": "fas fa-users-cog", "auth.user": "fas fa-user", "auth.Group": "fas fa-users",
        "meta_integration": "fab fa-whatsapp-square",
        "meta_integration.MetaAppConfig": "fas fa-cogs", "meta_integration.WebhookEventLog": "fas fa-history",
        "conversations": "fas fa-comments",
        "conversations.Contact": "fas fa-address-book", "conversations.Message": "fas fa-envelope",
        "flows": "fas fa-project-diagram",
        "flows.Flow": "fas fa-bezier-curve", "flows.FlowStep": "fas fa-shoe-prints",
        "flows.FlowTransition": "fas fa-route", "flows.ContactFlowState": "fas fa-map-signs",
        "customer_data": "fas fa-id-card",
        "customer_data.CustomerProfile": "fas fa-user-tie",
        "customer_data.Interaction": "fas fa-handshake",
        "customer_data.Booking": "fas fa-calendar-check",
        "products_and_services": "fas fa-map-marked-alt",
        "customer_data.TourInquiry": "fas fa-question-circle", # Added icon for TourInquiry
        "products_and_services.SpecialOffer": "fas fa-tags", # Added icon for SpecialOffer
        "products_and_services.Tour": "fas fa-route",
    },
    "default_icon_parents": "fas fa-chevron-circle-right",
    "default_icon_children": "fas fa-circle",
    "related_modal_active": False,
    "show_ui_builder": False, # Set to True in dev to customize Jazzmin theme via UI
    "changeform_format": "horizontal_tabs",
}

JAZZMIN_UI_TWEAKS = {
    "navbar_small_text": False, "footer_small_text": False, "body_small_text": False,
    "brand_small_text": False, "brand_colour": "navbar-success", "accent": "accent-teal",
    "navbar": "navbar-dark navbar-success", "no_navbar_border": False, "navbar_fixed": True,
    "layout_boxed": False, "footer_fixed": False, "sidebar_fixed": True,
    "sidebar": "sidebar-dark-success", "sidebar_nav_small_text": False,
    "sidebar_disable_expand": False, "sidebar_nav_child_indent": False,
    "sidebar_nav_compact_style": False, "sidebar_nav_flat_style": False,
    "sidebar_nav_legacy_style": False, "sidebar_nav_accordion": True,
    "actions_sticky_top": True
}

# Ensure your .env file has DJANGO_SECRET_KEY and other sensitive variables.
# Example .env content (should be in a separate .env file at project root):
# DJANGO_SECRET_KEY="your-actual-strong-secret-key-here"
# DJANGO_DEBUG="False" # Set to "False" for production
# DJANGO_ALLOWED_HOSTS="autochats.havano.online,crmbackend.lifeinternationalministries.com,localhost,127.0.0.1"
# CSRF_TRUSTED_ORIGINS="https://autochats.havano.online,http://localhost:5173"
# CORS_ALLOWED_ORIGINS="https://autochats.havano.online,http://localhost:5173"
# BACKEND_DOMAIN_FOR_CSP="crmbackend.lifeinternationalministries.com"
# FRONTEND_DOMAIN_FOR_CSP="autochats.havano.online"

# --- Content Security Policy (CSP) ---
# This is to address browser errors blocking API calls from the frontend due to CSP.
# This configuration uses the `django-csp` package, which you will need to install.

# The domain of your backend API that the frontend needs to connect to.
# It's best to set this in your .env file.
BACKEND_DOMAIN_FOR_CSP = os.getenv('BACKEND_DOMAIN_FOR_CSP', 'backend.kalaisafaris.com') # Default to Kalai Safaris
FRONTEND_DOMAIN_FOR_CSP = os.getenv('FRONTEND_DOMAIN_FOR_CSP', 'dashboard.kalaisafaris.com') # Default to Kalai Safaris

# Base directives for production
connect_src_list = [
    "'self'",
    f"https://{BACKEND_DOMAIN_FOR_CSP}",
    f"wss://{BACKEND_DOMAIN_FOR_CSP}",
    f"https://{FRONTEND_DOMAIN_FOR_CSP}",
    f"wss://{FRONTEND_DOMAIN_FOR_CSP}",
    f"https://kalaisafaris.com",
    f"wss://kalaisafaris.com",
]

# Add local development sources if in DEBUG mode
if DEBUG:
    connect_src_list.extend([
        'http://localhost:8000',
        'ws://localhost:8000',
        'http://127.0.0.1:8000',
        'ws://127.0.0.1:8000',
        'http://localhost:5173', # Vite dev server
        'ws://localhost:5173',   # Vite HMR WebSocket
    ])

CSP_DEFAULT_SRC_VALUE = ("'self'",)
CSP_CONNECT_SRC_VALUE = tuple(connect_src_list)
# Allow inline admin scripts/styles used by Django admin and Jazzmin.
CSP_SCRIPT_SRC_VALUE = ("'self'", "'unsafe-inline'", "'unsafe-eval'")
CSP_STYLE_SRC_VALUE = ("'self'", "'unsafe-inline'", "https://fonts.googleapis.com")
CSP_IMG_SRC_VALUE = ("'self'", "data:", "blob:", f"https://{BACKEND_DOMAIN_FOR_CSP}")
CSP_FONT_SRC_VALUE = ("'self'", "https://fonts.gstatic.com")
CSP_OBJECT_SRC_VALUE = ("'none'",)
CSP_FRAME_ANCESTORS_VALUE = ("'none'",)

CONTENT_SECURITY_POLICY = {
    'DIRECTIVES': {
        'default-src': CSP_DEFAULT_SRC_VALUE,
        'connect-src': CSP_CONNECT_SRC_VALUE,
        'script-src': CSP_SCRIPT_SRC_VALUE,
        'style-src': CSP_STYLE_SRC_VALUE,
        'img-src': CSP_IMG_SRC_VALUE,
        'font-src': CSP_FONT_SRC_VALUE,
        'object-src': CSP_OBJECT_SRC_VALUE,
        'frame-ancestors': CSP_FRAME_ANCESTORS_VALUE,
    }
}

# django-csp v4 rejects CSP_* settings; only define them for v3 compatibility.
_csp_major_version = 4
if csp_package is not None:
    _version_value = str(getattr(csp_package, '__version__', '4'))
    _major_token = ''.join(ch for ch in _version_value.split('.')[0] if ch.isdigit())
    if _major_token:
        _csp_major_version = int(_major_token)

if _csp_major_version < 4:
    CSP_DEFAULT_SRC = CSP_DEFAULT_SRC_VALUE
    CSP_CONNECT_SRC = CSP_CONNECT_SRC_VALUE
    CSP_SCRIPT_SRC = CSP_SCRIPT_SRC_VALUE
    CSP_STYLE_SRC = CSP_STYLE_SRC_VALUE
    CSP_IMG_SRC = CSP_IMG_SRC_VALUE
    CSP_FONT_SRC = CSP_FONT_SRC_VALUE
    CSP_OBJECT_SRC = CSP_OBJECT_SRC_VALUE
    CSP_FRAME_ANCESTORS = CSP_FRAME_ANCESTORS_VALUE

# --- Custom Application Settings ---
INVOICE_PROCESSED_NOTIFICATION_GROUPS = os.getenv('INVOICE_PROCESSED_NOTIFICATION_GROUPS', 'System Admins,Sales Team').split(',')

# --- NEW: Company Details for PDFs and Emails ---
COMPANY_DETAILS = {
    'NAME': 'Kalai Safaris',
    'ADDRESS_LINE_1': '123 Adventure Lane',
    'ADDRESS_LINE_2': 'Victoria Falls, Zimbabwe',
    'CONTACT_PHONE': '+263 123 456 789',
    'CONTACT_EMAIL': 'bookings@kalaisafaris.com',
    'WEBSITE': 'www.kalaisafaris.com',
}


# --- Google Cloud Document AI Settings ---
GCP_PROJECT_ID = os.getenv('GCP_PROJECT_ID')
GCP_PROCESSOR_LOCATION = os.getenv('GCP_PROCESSOR_LOCATION')
GCP_INVOICE_PROCESSOR_ID = os.getenv('GCP_INVOICE_PROCESSOR_ID')

# --- Omari Payments Configuration (v1.2.0) ---
# Production: https://omari.v.co.zw/vsuite/omari/api/merchant/api/payment
# Sandbox: https://omari.v.co.zw/uat/vsuite/omari/api/merchant/api/payment
OMARI_API_BASE_URL = os.getenv('OMARI_API_BASE_URL', 'https://omari.v.co.zw/vsuite/omari/api/merchant/api/payment')
OMARI_MERCHANT_KEY = os.getenv('OMARI_MERCHANT_KEY', '')  # X-Merchant-Key header

# --- CBZ/iVeri Payments Configuration ---
# This section configures the iVeri payment gateway integration for card and EcoCash transactions.
#
# Credentials Provided by iVeri and CBZ:
# ──────────────────────────────────────
# 1. Application ID (GUID)
#    - Test: 79a854ac-37a6-44a2-9e87-76d1f127db97 (for development)
#    - Live: ffea2d49-2b32-40c3-bc9d-2d82e42fd04d (for production)
#    - Obtained from: iVeri backoffice portal after account provisioning
#
# 2. Certificate ID (GUID)
#    - Example: df09b961-8d62-4fde-a83c-855f933f5bcd
#    - Used for: Signing REST API requests to iVeri
#    - Can be generated via SOAP certificate lifecycle if not yet available
#
# 3. Merchant Profile ID
#    - Example: 617614
#    - Identifies your merchant account within iVeri
#    - Used for transaction reconciliation and reporting
#
# 4. Portal URL
#    - Same for test and live; the Mode field in requests controls which environment is used
#    - Typically: https://portal.host.iveri.com
#
# Configuration Methods (in order of preference):
# 1. Django Admin: Go to /admin/cbz_integration/cbzconfig/ and create a CBZConfig entry (recommended for production)
# 2. Environment Variables: Set in .env file (good for development/containerized deployments)
#
# Note: If CBZConfig record exists and is_active=True, it takes precedence over environment variables.
#
CBZ_PORTAL_URL = os.getenv('CBZ_PORTAL_URL', 'https://portal.host.iveri.com')
CBZ_CERTIFICATE_ID = os.getenv('CBZ_CERTIFICATE_ID', '')  # GUID used in REST transaction payloads
CBZ_APPLICATION_ID = os.getenv('CBZ_APPLICATION_ID', '')  # GUID from acquiring bank (CBZ)
CBZ_MERCHANT_PROFILE_ID = os.getenv('CBZ_MERCHANT_PROFILE_ID', '')  # Merchant profile ID for iVeri
CBZ_MODE = os.getenv('CBZ_MODE', 'Test')  # 'Test' or 'LIVE'
# Legacy 3DS v1 TermUrl (no longer used — iVeri uses 3DS 2)
CBZ_3DS_TERM_URL = os.getenv('CBZ_3DS_TERM_URL', '')

# 3DS 2: public URL of the Django /crm-api/payments/cbz/card/3ds/return/ endpoint.
# iVeri POSTs the authentication result here after the cardholder completes enrollment.
CBZ_3DS_RETURN_URL = os.getenv('CBZ_3DS_RETURN_URL', '')

# 3DS 2: base URL of the frontend (Next.js) app — used to redirect the browser
# after 3DS completes (e.g. https://kalaisafaris.com).
CBZ_3DS_FRONTEND_BASE = os.getenv('CBZ_3DS_FRONTEND_BASE', '')

# Optional SOAP certificate lifecycle configuration.
CBZ_CERTIFICATE_SOAP_URL = os.getenv('CBZ_CERTIFICATE_SOAP_URL', '')
CBZ_CERTIFICATE_SOAP_NAMESPACE = os.getenv('CBZ_CERTIFICATE_SOAP_NAMESPACE', '')
CBZ_CERTIFICATE_SOAP_ACTION_BASE = os.getenv('CBZ_CERTIFICATE_SOAP_ACTION_BASE', '')
CBZ_CERTIFICATE_SOAP_USERNAME = os.getenv('CBZ_CERTIFICATE_SOAP_USERNAME', '')
CBZ_CERTIFICATE_SOAP_PASSWORD = os.getenv('CBZ_CERTIFICATE_SOAP_PASSWORD', '')
CBZ_CERTIFICATE_MERCHANT_ID = os.getenv('CBZ_CERTIFICATE_MERCHANT_ID', '')
CBZ_CERTIFICATE_TERMINAL_ID = os.getenv('CBZ_CERTIFICATE_TERMINAL_ID', '')

