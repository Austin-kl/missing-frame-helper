from __future__ import annotations
import httpx
from pathlib import Path
from app.config import Settings

class SupabaseStorageClient:
    def __init__(self, settings: Settings):
        self.settings = settings

    async def upload_file(self, local_path: str, storage_path: str, content_type: str) -> str | None:
        if not self.settings.SUPABASE_URL or not self.settings.SUPABASE_SERVICE_ROLE_KEY:
            return None
        url=f'{self.settings.SUPABASE_URL.rstrip("/")}/storage/v1/object/{self.settings.SUPABASE_STORAGE_BUCKET}/{storage_path.lstrip("/")}'
        headers={
            'Authorization': f'Bearer {self.settings.SUPABASE_SERVICE_ROLE_KEY}',
            'apikey': self.settings.SUPABASE_SERVICE_ROLE_KEY,
            'Content-Type': content_type,
            'x-upsert': 'true',
        }
        data=Path(local_path).read_bytes()
        async with httpx.AsyncClient(timeout=90) as client:
            r=await client.post(url, headers=headers, content=data)
            if r.status_code >= 300:
                print(f'Supabase upload failed {r.status_code}: {r.text[:500]}')
                return None
        if self.settings.SUPABASE_STORAGE_PUBLIC:
            return f'{self.settings.SUPABASE_URL.rstrip("/")}/storage/v1/object/public/{self.settings.SUPABASE_STORAGE_BUCKET}/{storage_path.lstrip("/")}'
        return storage_path

    async def upload_docx(self, local_path: str, storage_path: str) -> str | None:
        return await self.upload_file(
            local_path,
            storage_path,
            'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
        )

    async def upload_pdf(self, local_path: str, storage_path: str) -> str | None:
        return await self.upload_file(local_path, storage_path, 'application/pdf')
