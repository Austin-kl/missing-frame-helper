from __future__ import annotations
import os, uuid
from pathlib import Path
import httpx
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
from app.config import Settings
from app.services.supabase_storage import SupabaseStorageClient


class PDFService:
    def __init__(self, settings: Settings):
        self.settings = settings

    async def _upload_to_storage(self, local_path: str, storage_path: str) -> str | None:
        return await SupabaseStorageClient(self.settings).upload_pdf(local_path, storage_path)

    async def _download_pdf(self, pdf_url: str, local_path: str) -> bool:
        try:
            async with httpx.AsyncClient(timeout=60) as client:
                r = await client.get(pdf_url)
                if r.status_code >= 300:
                    return False
                Path(local_path).write_bytes(r.content)
                return True
        except Exception:
            return False

    async def generate_passport_pdf(self, project_id: int, project_title: str, fields: dict, version: int, created_by: int):
        """Generate passport PDF.

        Priority:
        1. CraftMyPDF template API.
        2. Download generated PDF and store it in Supabase Storage when configured.
        3. Fall back to local generated PDF.
        """
        os.makedirs(self.settings.GENERATED_DIR, exist_ok=True)
        storage_path = f'generated/passports/{project_id}/passport_v{version}.pdf'
        local_path = str(Path(self.settings.GENERATED_DIR) / f'passport_project_{project_id}_v{version}.pdf')

        if self.settings.PDF_PROVIDER == 'craftmypdf' and self.settings.CRAFTMYPDF_API_KEY and self.settings.CRAFTMYPDF_TEMPLATE_ID:
            payload = {
                'template_id': self.settings.CRAFTMYPDF_TEMPLATE_ID,
                'export_type': 'json',
                'expiration': 60,
                'data': {
                    'project_id': project_id,
                    'project_title': project_title,
                    'version': version,
                    **fields,
                },
            }
            try:
                async with httpx.AsyncClient(timeout=90) as client:
                    r = await client.post(
                        'https://api.craftmypdf.com/v1/create',
                        headers={'X-API-KEY': self.settings.CRAFTMYPDF_API_KEY},
                        json=payload,
                    )
                    r.raise_for_status()
                    data = r.json()
                    pdf_url = data.get('file') or data.get('download_url') or data.get('url')
                    provider_id = str(data.get('transaction_ref') or data.get('id') or uuid.uuid4())
                    if pdf_url:
                        # Persist generated PDF in Supabase Storage when configured,
                        # because provider links can expire depending on account settings.
                        if await self._download_pdf(pdf_url, local_path):
                            stored_url = await self._upload_to_storage(local_path, storage_path)
                            if stored_url:
                                return stored_url, provider_id
                        return pdf_url, provider_id
            except Exception as exc:
                print(f'CraftMyPDF generation failed, using local fallback: {exc}')

        # Local fallback PDF for tests or when CraftMyPDF is not configured.
        path = Path(local_path)
        c = canvas.Canvas(str(path), pagesize=A4)
        w, h = A4
        c.setFont('Helvetica-Bold', 18)
        c.drawString(40, h - 50, 'Missing Frame - Project Passport')
        c.setFont('Helvetica', 12)
        c.drawString(40, h - 80, f'Project: {project_title}')
        c.drawString(40, h - 100, f'Version: {version}')
        y = h - 140
        for k, v in fields.items():
            text = f'{k}: {v}'[:130]
            if y < 60:
                c.showPage()
                y = h - 50
                c.setFont('Helvetica', 11)
            c.drawString(40, y, text)
            y -= 18
        c.save()

        stored_url = await self._upload_to_storage(str(path), storage_path)
        if stored_url:
            return stored_url, 'local'
        return f'/generated/{path.name}', 'local'
