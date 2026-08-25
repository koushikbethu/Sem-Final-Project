from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    environment: str = "development"
    database_url: str = "sqlite:///./finops-dev.db"
    jwt_secret: str = "development-only-change-me"
    aws_external_id: str = "development-external-id"
    setup_key: str = "development-setup-key"
    aws_regions: str = "ap-south-1"
    auto_actions_enabled: bool = False
    approval_ttl_hours: int = 72
    slack_webhook_url: str | None = None
    notification_email_from: str | None = None
    notification_email_to: str | None = None

    @property
    def regions(self) -> list[str]:
        return [x.strip() for x in self.aws_regions.split(",") if x.strip()]


settings = Settings()
if settings.environment == "production" and ("sqlite" in settings.database_url or settings.jwt_secret == "development-only-change-me" or settings.setup_key == "development-setup-key"):
    raise RuntimeError("Production requires PostgreSQL, JWT_SECRET, and SETUP_KEY")
