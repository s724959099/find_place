"""All runtime configuration comes from environment variables or the git-ignored .env file."""

from functools import lru_cache

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    openrouter_api_key: SecretStr = SecretStr("")
    google_maps_api_key: SecretStr = SecretStr("")
    jwt_secret: SecretStr = Field(min_length=32)
    demo_users: str = ""

    openrouter_caption_model: str = "typesafe/jev-router"
    openrouter_vision_model: str = "qwen/qwen3.7-flash"
    openrouter_audio_model: str = "google/gemini-2.5-flash-lite"

    database_url: str = "sqlite:///./data/find_place.db"
    token_minutes: int = 30
    lookup_rate_per_minute: int = 5
    login_rate_per_minute: int = 10
    cache_hours: int = 24

    frame_interval_seconds: float = 3.0
    max_frames: int = 20
    max_video_seconds: int = 300

    @field_validator("demo_users")
    @classmethod
    def _no_example_passwords(cls, value: str) -> str:
        # Placeholder passwords from .env.example are public on GitHub; never accept them.
        if TEMPLATE_PLACEHOLDER in value:
            raise ValueError(
                f"DEMO_USERS still uses the example passwords ({TEMPLATE_PLACEHOLDER}*); "
                "set your own in .env"
            )
        return value


# The marker in .env.example placeholder values, which are public on GitHub.
TEMPLATE_PLACEHOLDER = "change-me"


@lru_cache
def get_settings() -> Settings:
    # Every field comes from the environment or .env. model_validate({}) states that to the
    # type checker; Settings() would read as a call missing the required jwt_secret.
    return Settings.model_validate({})
