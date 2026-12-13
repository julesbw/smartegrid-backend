
import os


APP_NAME = "SmartEGrid Backend"

APP_VERSION = "0.1.0"

API_PREFIX = "/api/v1"

ENVIRONMENT = os.getenv(
    "ENVIRONMENT",
    "development"
)

CORS_ORIGINS = [
    origin.strip()
    for origin in os.getenv(
        "CORS_ORIGINS",
        "http://localhost:5173,http://127.0.0.1:5173"
    ).split(",")
    if origin.strip()
]
