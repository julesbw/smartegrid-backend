
import os
from pathlib import Path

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

BASE_DIR = Path(__file__).resolve().parents[2]

DATA_DIR = BASE_DIR / "data"

BUILDING_METADATA_PATH = (
    DATA_DIR / "building_metadata.csv"
)

MQTT_HOST = os.getenv(
    "MQTT_HOST",
    "127.0.0.1"
)

MQTT_PORT = int(
    os.getenv("MQTT_PORT", "1883")
)