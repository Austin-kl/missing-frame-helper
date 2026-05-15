from __future__ import annotations
import os
from pathlib import Path
from typing import Any

from app.config import Settings
from app.services.docx_passport import build_docx_payload, create_project_passport_docx
from app.services.supabase_storage import SupabaseStorageClient

class DocumentService:
    def __init__(self, settings: Settings):
        self.settings = settings

    async def generate_passport_docx(self, project: Any, fields: dict, team: list[dict[str, Any]], version: int, created_by: int):
        """Generate DOCX locally and optionally mirror it to Supabase.

        The bot must send the Word document to Telegram as a file, not as a
        public link. Therefore the canonical value stored in project_passports
        is always a local /generated/... path. Supabase upload is kept only as a
        best-effort backup and never blocks the user flow.
        """
        os.makedirs(self.settings.GENERATED_DIR, exist_ok=True)
        filename = f'passport_project_{project.bitrix_project_id}_v{version}.docx'
        local_path = str(Path(self.settings.GENERATED_DIR) / filename)
        payload = build_docx_payload(project, fields, team)
        create_project_passport_docx(local_path, payload)

        storage_path = f'generated/passports/{project.bitrix_project_id}/passport_v{version}.docx'
        remote_url = None
        try:
            remote_url = await SupabaseStorageClient(self.settings).upload_docx(local_path, storage_path)
        except Exception as exc:
            print(f'Supabase upload skipped/failed: {exc}')

        # Store local path for Telegram file sending. Provider id keeps optional
        # remote URL for diagnostics/backups.
        return f'/generated/{filename}', remote_url or 'local-docx'
