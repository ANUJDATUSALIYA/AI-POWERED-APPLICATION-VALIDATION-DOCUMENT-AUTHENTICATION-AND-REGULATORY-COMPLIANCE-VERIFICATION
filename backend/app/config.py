from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "Verity KYC"
    database_url: str = "sqlite:///./verity.db"
    jwt_secret: str = "local-development-secret-change-me"
    jwt_expire_minutes: int = 480
    demo_username: str = "reviewer@verity.demo"
    demo_password: str = "demo1234!"
    tesseract_cmd: str = ""
    openai_api_key: str = ""
    openai_base_url: str = ""
    openai_model: str = "gpt-4o-mini"
    rag_backend: Literal["keyword", "semantic"] = "keyword"
    chroma_path: str = "./data/chroma"
    frontend_origins: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:5500,http://127.0.0.1:5500"

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()
