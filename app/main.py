from __future__ import annotations
import os, asyncio
from fastapi import FastAPI, Request, HTTPException
from fastapi.staticfiles import StaticFiles
from aiogram import Bot, Dispatcher
from aiogram.types import Update
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from app.config import Settings
from app.bot.handlers import build_router
from app.routers.api import router as api_router
from app.storage import create_storage
from app.services.bitrix_client import BitrixClient
from app.services.sync import SyncService
from app.services.notifications import NotificationService
from app.services.meeting_reminders import send_meeting_reminders

settings=Settings(); app=FastAPI(title=settings.APP_NAME)

def _clean_env_secret(value: str | None) -> str:
    """Normalize secrets copied from .env without forcing users to edit .env.

    Handles common cases: quotes, leading/trailing spaces, and placeholder values
    from .env.example. This is intentionally local to startup and does not mutate
    settings or the .env file.
    """
    v = (value or '').strip().strip('\"').strip("'").strip()
    if not v or v.lower() in {'replace_me', 'change_me', 'your_token', 'bot_token', 'token'}:
        return ''
    return v

def _drop_none_values(value):
    """Remove explicit null values from Telegram webhook payloads.

    Some Telegram clients/API combinations send optional fields as null.
    aiogram/Pydantic can reject a nested null when that field is typed as a string.
    Omitting the field is equivalent for optional Telegram payload data and keeps
    callbacks/buttons alive instead of returning 500.
    """
    if isinstance(value, dict):
        return {k: _drop_none_values(v) for k, v in value.items() if v is not None}
    if isinstance(value, list):
        return [_drop_none_values(v) for v in value]
    return value

os.makedirs(settings.GENERATED_DIR, exist_ok=True)
app.mount('/static', StaticFiles(directory='app/static'), name='static')
app.mount('/generated', StaticFiles(directory=settings.GENERATED_DIR), name='generated')
app.include_router(api_router)

@app.middleware("http")
async def no_cache_static_files(request: Request, call_next):
    response = await call_next(request)
    if request.url.path.startswith('/static/'):
        response.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
        response.headers['Pragma'] = 'no-cache'
        response.headers['Expires'] = '0'
    return response

@app.on_event('startup')
async def startup():
    storage=create_storage(settings)
    await storage.init()
    app.state.storage=storage
    app.state.settings=settings

    bot = None
    bot_token = _clean_env_secret(settings.BOT_TOKEN)
    if bot_token:
        try:
            bot = Bot(bot_token)
        except Exception as exc:
            # Aiogram validates token format during Bot() creation. A placeholder,
            # accidental spaces, or a broken copy from BotFather must not crash
            # the whole backend. Telegram features stay disabled until .env gets
            # a valid BOT_TOKEN, but API/Mini App and DB startup continue.
            print(f'BOT_TOKEN is invalid or cannot initialize aiogram Bot: {type(exc).__name__}: {exc}')
            bot = None
    else:
        print('BOT_TOKEN is empty or still contains a placeholder; Telegram bot is disabled for this run.')
    app.state.bot=bot

    bitrix=BitrixClient(settings)
    app.state.bitrix=bitrix
    app.state.sync_service=SyncService(settings,storage,bitrix)

    if bot:
        app.state.notifier=NotificationService(settings,storage,bot)
        dp=Dispatcher()
        dp.include_router(build_router(settings,storage))
        app.state.dp=dp
        try:
            await bot.set_webhook(f'{settings.PUBLIC_BASE_URL.rstrip("/")}/telegram/webhook/{settings.WEBHOOK_SECRET}')
        except Exception as exc:
            # Do not crash the whole backend because Telegram rejected webhook setup.
            # The old webhook may still be active; the exact error is printed for fixing PUBLIC_BASE_URL/TOKEN.
            print(f'Telegram webhook setup failed: {type(exc).__name__}: {exc}')

    scheduler=AsyncIOScheduler()

    async def safe_full_sync():
        try:
            await asyncio.wait_for(app.state.sync_service.full_sync(), timeout=180)
        except asyncio.TimeoutError:
            print('Bitrix sync failed: timeout after 180 seconds')
        except Exception as exc:
            print(f'Bitrix sync failed: {type(exc).__name__}: {exc}')

    if settings.BITRIX_SYNC_ENABLED:
        # First sync is launched in background so startup does not hang/fail for users.
        asyncio.create_task(safe_full_sync())
        scheduler.add_job(safe_full_sync, 'interval', minutes=settings.BITRIX_SYNC_INTERVAL_MINUTES, id='bitrix_sync', replace_existing=True, max_instances=1, coalesce=True)

    async def safe_meeting_reminders():
        try:
            if getattr(app.state, 'notifier', None):
                await send_meeting_reminders(settings, storage, app.state.notifier)
        except Exception as exc:
            print(f'Meeting reminders failed: {type(exc).__name__}: {exc}')

    if bot:
        scheduler.add_job(safe_meeting_reminders, 'interval', minutes=5, id='meeting_reminders', replace_existing=True, max_instances=1, coalesce=True)

    scheduler.start()
    app.state.scheduler=scheduler

@app.on_event('shutdown')
async def shutdown():
    if hasattr(app.state,'scheduler'): app.state.scheduler.shutdown(wait=False)
    if hasattr(app.state,'bot') and app.state.bot: await app.state.bot.session.close()
    if hasattr(app.state,'bitrix') and app.state.bitrix:
        try:
            await app.state.bitrix.close()
        except Exception:
            pass
    if hasattr(app.state,'storage'): await app.state.storage.close()

@app.post('/telegram/webhook/{secret}')
async def telegram_webhook(secret:str, request:Request):
    if secret != settings.WEBHOOK_SECRET: raise HTTPException(403,'Bad secret')
    if not app.state.bot: return {'ok':False,'error':'BOT_TOKEN not configured'}
    data=_drop_none_values(await request.json())
    try:
        update=Update.model_validate(data, context={'bot':app.state.bot})
    except Exception as exc:
        print(f'Telegram update validation failed: {type(exc).__name__}: {exc}')
        return {'ok':False,'error':'update_validation_failed'}
    await app.state.dp.feed_update(app.state.bot, update); return {'ok':True}
