import io, os, datetime as dt
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Depends, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from sqlalchemy import create_engine, Column, Integer, String, Text, DateTime
from sqlalchemy.orm import declarative_base, sessionmaker, Session
from starlette.concurrency import run_in_threadpool

# ---------- Database (SQLite locally, PostgreSQL/MySQL in the cloud via DATABASE_URL) ----------
DB_URL = os.getenv("DATABASE_URL", "sqlite:///./app.db").replace("postgres://", "postgresql://", 1)
if DB_URL.startswith("postgresql://"):   # force the psycopg2 driver that is in requirements.txt
    DB_URL = DB_URL.replace("postgresql://", "postgresql+psycopg2://", 1)
engine = create_engine(DB_URL, connect_args={"check_same_thread": False} if DB_URL.startswith("sqlite") else {})
SessionLocal = sessionmaker(bind=engine, autoflush=False)
Base = declarative_base()

class Transcription(Base):
    __tablename__ = "transcriptions"
    id = Column(Integer, primary_key=True)
    text = Column(Text, nullable=False)
    language = Column(String(16))
    created_at = Column(DateTime, default=dt.datetime.utcnow)
    updated_at = Column(DateTime, default=dt.datetime.utcnow, onupdate=dt.datetime.utcnow)

Base.metadata.create_all(engine)

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

class TIn(BaseModel):
    text: str
    language: str | None = None

def out(t: Transcription):
    return {"id": t.id, "text": t.text, "language": t.language,
            "created_at": t.created_at.isoformat() + "Z", "updated_at": t.updated_at.isoformat() + "Z"}

# ---------- Speech to text: faster-whisper (open source, multilingual) ----------
MODEL_SIZE = os.getenv("WHISPER_MODEL", "small")      # tiny / base / small / medium
FORCE_LANG = os.getenv("WHISPER_LANG") or None         # e.g. "hi" to stop language flip-flopping
# A Hinglish prompt nudges Whisper to write Hindi words in Roman script next to English.
PROMPT = "Hello, aap kaise hain? Main theek hoon. Let's start, mujhe kuch important batana hai."
_model = None

def model():
    global _model
    if _model is None:
        from faster_whisper import WhisperModel
        _model = WhisperModel(MODEL_SIZE, device="cpu", compute_type="int8")
    return _model

def transcribe(audio: bytes, task: str = "transcribe", lang: str | None = None):
    lang = lang or FORCE_LANG
    prompt = PROMPT if lang in (None, "hi", "en") else None
    segs, info = model().transcribe(io.BytesIO(audio), language=lang, task=task,
                                    initial_prompt=prompt, vad_filter=True, beam_size=1)
    return " ".join(s.text.strip() for s in segs).strip(), info.language

app = FastAPI(title="Speech to Text")

@app.websocket("/ws/transcribe")
async def ws_transcribe(ws: WebSocket):
    await ws.accept()
    lang = ws.query_params.get("lang") or None
    try:
        while True:
            chunk = await ws.receive_bytes()           # one complete webm/mp4 clip every few seconds
            try:
                text, detected = await run_in_threadpool(transcribe, chunk, "transcribe", lang)
                await ws.send_json({"text": text, "language": detected})
            except Exception as e:
                await ws.send_json({"error": str(e)})
    except WebSocketDisconnect:
        pass

# ---------- CRUD ----------
@app.post("/api/transcriptions", status_code=201)
def create(body: TIn, db: Session = Depends(get_db)):
    t = Transcription(text=body.text, language=body.language)
    db.add(t); db.commit(); db.refresh(t)
    return out(t)

@app.get("/api/transcriptions")
def list_all(db: Session = Depends(get_db)):
    return [out(t) for t in db.query(Transcription).order_by(Transcription.id.desc()).all()]

@app.get("/api/transcriptions/{tid}")
def read(tid: int, db: Session = Depends(get_db)):
    t = db.get(Transcription, tid)
    if not t: raise HTTPException(404, "Not found")
    return out(t)

@app.put("/api/transcriptions/{tid}")
def update(tid: int, body: TIn, db: Session = Depends(get_db)):
    t = db.get(Transcription, tid)
    if not t: raise HTTPException(404, "Not found")
    t.text, t.language = body.text, body.language or t.language
    db.commit(); db.refresh(t)
    return out(t)

@app.delete("/api/transcriptions/{tid}", status_code=204)
def delete(tid: int, db: Session = Depends(get_db)):
    t = db.get(Transcription, tid)
    if not t: raise HTTPException(404, "Not found")
    db.delete(t); db.commit()

@app.get("/")
def home():
    return FileResponse("static/index.html")

app.mount("/static", StaticFiles(directory="static"), name="static")
