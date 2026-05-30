from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from sqlalchemy import create_engine, text
from cryptography.fernet import Fernet
from datetime import datetime, timezone
from dotenv import load_dotenv
import requests
import os

load_dotenv()

SUPABASE_URL = os.getenv("SUPABASE_URL", "")
SUPABASE_SERVICE_KEY = os.getenv("SUPABASE_SERVICE_KEY", "")
SECRET_KEY = os.getenv("SECRET_KEY", "")

fernet = Fernet(SECRET_KEY.encode()) if SECRET_KEY else None

app = FastAPI(title="db-ingestor-service")


class Conexion(BaseModel):
    db_type: str  # postgresql | mysql | sqlserver
    host: str
    port: int
    database: str
    username: str
    password: str  # puede estar cifrado con Fernet


class RunRequest(BaseModel):
    db_ingestor_id: str
    connection: Conexion
    query: str


def descifrar_password(password: str) -> str:
    if fernet is None:
        return password
    try:
        return fernet.decrypt(password.encode()).decode()
    except Exception:
        return password  # asume texto plano si falla el descifrado


def build_url(conn: Conexion, password: str) -> str:
    user = conn.username
    host = conn.host
    port = conn.port
    db = conn.database
    if conn.db_type == "postgresql":
        return f"postgresql+psycopg2://{user}:{password}@{host}:{port}/{db}"
    if conn.db_type == "mysql":
        return f"mysql+pymysql://{user}:{password}@{host}:{port}/{db}"
    if conn.db_type == "sqlserver":
        driver = "ODBC+Driver+17+for+SQL+Server"
        return f"mssql+pyodbc://{user}:{password}@{host}:{port}/{db}?driver={driver}"
    raise ValueError(f"db_type no soportado: {conn.db_type}")


def supabase_headers() -> dict:
    return {
        "apikey": SUPABASE_SERVICE_KEY,
        "Authorization": f"Bearer {SUPABASE_SERVICE_KEY}",
        "Content-Type": "application/json",
    }


def guardar_raw_data(db_ingestor_id: str, rows: list, now: str) -> None:
    try:
        requests.post(
            f"{SUPABASE_URL}/rest/v1/raw_data",
            headers=supabase_headers(),
            json={"db_ingestor_id": db_ingestor_id, "data": rows, "created_at": now},
            timeout=10,
        )
    except Exception:
        pass  # best-effort


def actualizar_db_ingestor(db_ingestor_id: str, payload: dict) -> None:
    try:
        requests.patch(
            f"{SUPABASE_URL}/rest/v1/db_ingestors?id=eq.{db_ingestor_id}",
            headers={**supabase_headers(), "Prefer": "return=minimal"},
            json=payload,
            timeout=10,
        )
    except Exception:
        pass  # best-effort


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/run")
def run(req: RunRequest):
    password = descifrar_password(req.connection.password)
    try:
        url = build_url(req.connection, password)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    rows = []
    status = "success"
    error_msg = None

    try:
        engine = create_engine(url, pool_pre_ping=True)
        with engine.connect() as conn:
            result = conn.execute(text(req.query))
            columns = list(result.keys())
            rows = [dict(zip(columns, row)) for row in result.fetchall()]
    except Exception as e:
        status = "error"
        error_msg = str(e)

    now = datetime.now(timezone.utc).isoformat()

    if rows:
        guardar_raw_data(req.db_ingestor_id, rows, now)

    patch = {
        "last_run_at": now,
        "last_run_status": status,
        "last_rows_ingested": len(rows),
    }
    if error_msg:
        patch["last_error"] = error_msg

    actualizar_db_ingestor(req.db_ingestor_id, patch)

    if status == "error":
        raise HTTPException(status_code=500, detail=error_msg)

    return {"rows_ingested": len(rows), "status": status}
