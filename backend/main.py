import os
from contextlib import asynccontextmanager
from datetime import datetime
from io import BytesIO
from pathlib import Path
from typing import Annotated
from urllib.parse import quote
from zoneinfo import ZoneInfo

from dotenv import load_dotenv
from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse

from . import db
from .doc_generator import ExportBlocked, edpms_packet, verified_si, xportpro_payload
from .generate_samples import sample_files
from .parser import ParseError, parse_document
from .rule_engine import SAMPLE_SHIPMENT_ID, audit_shipment
from .schema import Audit, AuditStatus, ExportRequest
from .seed_db import seed

ENGINE = "TradeGuard XportPRO Co-Pilot v1.0"
MAX_FILE_SIZE = 12 * 1024 * 1024
DOC_TYPES = {
    "purchase_order": "PURCHASE_ORDER",
    "commercial_invoice": "COMMERCIAL_INVOICE",
    "packing_list": "PACKING_LIST",
    "shipping_bill": "SHIPPING_BILL_OR_SI",
    "swift_advice": "SWIFT_ADVICE",
}


def create_app(db_path: Path | None = None) -> FastAPI:
    load_dotenv(db.ROOT / ".env")
    load_dotenv(db.ROOT.parent / ".env")
    path = Path(db_path or os.getenv("TRADEGUARD_DB") or db.DEFAULT_DB)
    origins = ["http://localhost:5173", "http://127.0.0.1:5173", "http://localhost:3000"]
    if (origin := os.getenv("FRONTEND_ORIGIN", "").strip().rstrip("/")) and origin not in origins:
        origins.append(origin)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        await run_in_threadpool(seed, path)
        yield

    api = FastAPI(title="TradeGuard XportPRO Co-Pilot", version="1.0", lifespan=lifespan)
    api.add_middleware(
        CORSMiddleware, allow_origins=origins, allow_credentials=True,
        allow_methods=["GET", "POST"], allow_headers=["*"],
    )

    def run_audit(files: dict, sample: bool = False) -> Audit:
        documents = {}
        for part, (name, data) in files.items():
            try:
                documents[part] = parse_document(name, data, DOC_TYPES[part])
            except ParseError as exc:
                raise HTTPException(status_code=422, detail={"file": part, "message": str(exc)}) from exc
        reference = documents["shipping_bill"].doc_number
        if not reference or not 1 <= len(reference) <= 120 or any(ord(char) < 32 for char in reference):
            raise HTTPException(422, "A shipping bill/SI reference of 1 to 120 characters is required.")
        if reference == SAMPLE_SHIPMENT_ID and not sample:
            raise HTTPException(409, "The sample shipment reference is reserved for the benchmark endpoint.")
        today = datetime.now(ZoneInfo("Asia/Kolkata")).date()
        with db.connect(path) as connection:
            connection.execute("BEGIN IMMEDIATE")
            result = audit_shipment(connection, documents, sample=sample, as_of=today)
            if not db.save_audit(connection, result, documents, sample):
                raise HTTPException(409, "This shipment reference is already in use.")
        return result

    @api.get("/api/health")
    def health():
        with db.connect(path) as connection:
            count = connection.execute("SELECT COUNT(*) FROM rodtep_schedule").fetchone()[0]
        return {"status": "ok", "engine": ENGINE, "db_hs_count": count}

    @api.post("/api/audit", response_model=Audit)
    async def audit(
        purchase_order: Annotated[UploadFile, File()],
        commercial_invoice: Annotated[UploadFile, File()],
        packing_list: Annotated[UploadFile, File()],
        shipping_bill: Annotated[UploadFile, File()],
        swift_advice: Annotated[UploadFile | None, File()] = None,
    ):
        files = {}
        for part, upload in (
            ("purchase_order", purchase_order), ("commercial_invoice", commercial_invoice),
            ("packing_list", packing_list), ("shipping_bill", shipping_bill), ("swift_advice", swift_advice),
        ):
            if upload is None:
                continue
            content = await upload.read(MAX_FILE_SIZE + 1)
            if len(content) > MAX_FILE_SIZE:
                raise HTTPException(413, detail={"file": part, "message": "Upload exceeds 12 MiB."})
            files[part] = (upload.filename or "", content)
        return await run_in_threadpool(run_audit, files)

    @api.post("/api/audit/sample", response_model=Audit)
    def audit_sample():
        return run_audit(sample_files(), sample=True)

    @api.get("/api/repository")
    def repository(
        q: Annotated[str, Query(max_length=200)] = "",
        status: AuditStatus | None = None,
        limit: Annotated[int, Query(ge=1, le=100)] = 50,
        offset: Annotated[int, Query(ge=0)] = 0,
    ):
        with db.connect(path) as connection:
            return db.search_audits(connection, q, status, limit, offset)

    def stored(request: ExportRequest):
        with db.connect(path) as connection:
            result = db.get_audit(connection, request.shipment_id)
        if result is None:
            raise HTTPException(404, "Shipment audit not found.")
        return result

    def stream_pdf(request: ExportRequest, generate, prefix: str):
        try:
            data = generate(*stored(request))
        except ExportBlocked as exc:
            raise HTTPException(409, str(exc)) from exc
        filename = quote(f"{prefix}-{request.shipment_id}.pdf", safe="")
        return StreamingResponse(
            BytesIO(data), media_type="application/pdf",
            headers={"Content-Disposition": f"attachment; filename*=UTF-8''{filename}"},
        )

    @api.post("/api/export/verified-si-pdf", response_class=StreamingResponse,
              responses={200: {"content": {"application/pdf": {}}}})
    def export_si(request: ExportRequest):
        return stream_pdf(request, verified_si, "verified-si")

    @api.post("/api/export/edpms-pdf", response_class=StreamingResponse,
              responses={200: {"content": {"application/pdf": {}}}})
    def export_edpms(request: ExportRequest):
        return stream_pdf(request, edpms_packet, "edpms")

    @api.post("/api/export/xportpro-payload")
    def export_xportpro(request: ExportRequest):
        return xportpro_payload(*stored(request))

    return api


app = create_app()
