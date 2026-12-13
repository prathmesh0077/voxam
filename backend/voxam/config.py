from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore")
    db_url: str = Field("jdbc:postgresql://127.0.0.1:5432/voxam", validation_alias="VOXAM_DB_URL")
    db_user: str = Field("voxam", validation_alias="VOXAM_DB_USER")
    db_password: str = Field("", validation_alias="VOXAM_DB_PASSWORD")
    data_dir: Path = Field(Path(".voxam"), validation_alias="VOXAM_DATA_DIR")
    frontend_dist: Path = Field(Path("frontend/dist"), validation_alias="VOXAM_FRONTEND_DIST")
    admin_email: str = Field("", validation_alias="VOXAM_ADMIN_EMAIL")
    admin_password: str = Field("", validation_alias="VOXAM_ADMIN_PASSWORD")
    secure_cookie: bool = Field(False, validation_alias="SERVER_SERVLET_SESSION_COOKIE_SECURE")
    fake_providers: bool = Field(False, validation_alias="VOXAM_FAKE_PROVIDERS")
    groq_api_key: str = Field("", validation_alias="GROQ_API_KEY")
    groq_model: str = Field("", validation_alias="GROQ_MODEL")
    sarvam_api_key: str = Field("", validation_alias="SARVAM_API_KEY")
    sarvam_stt_model: str = Field("saaras:v4", validation_alias="SARVAM_STT_MODEL")
    sarvam_tts_model: str = Field("bulbul:v3", validation_alias="SARVAM_TTS_MODEL")

    def database_url(self):
        url = make_url(self.db_url.removeprefix("jdbc:").replace("postgres://", "postgresql://", 1))
        if url.get_backend_name() != "postgresql":
            raise ValueError("Voxam requires a PostgreSQL database.")
        url = url.set(drivername="postgresql+psycopg", username=url.username or self.db_user,
                      password=url.password if url.password is not None else self.db_password)
        search_path = url.query.get("currentSchema")
        if not search_path:
            return url
        options = url.query.get("options", "")
        return url.difference_update_query(["currentSchema"]).update_query_dict(
            {"options": f"{options} -csearch_path={search_path}".strip()}
        )

    def configured_schema(self):
        query = parse_qs(urlsplit(self.db_url.removeprefix("jdbc:")).query)
        return query.get("currentSchema", [""])[0].split(",")[0] or None
