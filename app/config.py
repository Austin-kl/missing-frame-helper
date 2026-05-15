from __future__ import annotations
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file='.env', env_file_encoding='utf-8', extra='ignore')
    APP_NAME: str = 'Missing Frame Project Bot v6.5 Access Meeting Optimized'
    ENV: str = 'local'
    TIMEZONE: str = 'Europe/Moscow'
    BOT_TOKEN: str = ''
    PUBLIC_BASE_URL: str = 'http://127.0.0.1:8000'
    WEBHOOK_SECRET: str = 'mf_secret_12345'
    ADMIN_TELEGRAM_IDS: str = ''
    DB_DRIVER: str = 'sqlite'
    DATABASE_URL: str = 'sqlite+aiosqlite:///./data/bot.sqlite3'
    BITRIX_PORTAL_URL: str = ''
    BITRIX_WEBHOOK_URL: str = ''
    BITRIX_TELEGRAM_FIELD: str = 'UF_USR_TELEGRAM_USERNAME'
    BITRIX_SYNC_ENABLED: bool = True
    BITRIX_SYNC_INTERVAL_MINUTES: int = 10
    BITRIX_EVENT_SECRET: str = 'bitrix_event_secret_change_me'
    BITRIX_EVENT_SYNC_ENABLED: bool = True
    PASSPORT_CREATION_DEADLINE_HOURS: int = 24
    PDF_PROVIDER: str = 'craftmypdf'
    CRAFTMYPDF_API_KEY: str = ''
    CRAFTMYPDF_TEMPLATE_ID: str = ''
    GENERATED_DIR: str = './generated'
    SUPABASE_URL: str = ''
    SUPABASE_SERVICE_ROLE_KEY: str = ''
    SUPABASE_STORAGE_BUCKET: str = 'mf-bot-files'
    SUPABASE_STORAGE_PUBLIC: bool = True

    GOOGLE_CLIENT_ID: str = ''
    GOOGLE_CLIENT_SECRET: str = ''
    GOOGLE_REDIRECT_URI: str = ''
    GOOGLE_CALENDAR_DEFAULT_ID: str = 'primary'

    @property
    def admin_ids(self) -> set[int]:
        result: set[int] = set()
        for x in (self.ADMIN_TELEGRAM_IDS or '').split(','):
            x = x.strip()
            if x.isdigit(): result.add(int(x))
        return result
