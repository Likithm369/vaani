import os, asyncio, datetime as dt
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Depends, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from sqlalchemy import create_engine, Column, Integer, String, Text, DateTime
from sqlalchemy.orm import declarative_base, sessionmaker, Session

# ---------- Database: SQLite locally, PostgreSQL (Neon) in the cloud via DATABASE_URL ----------
DB_URL = os.getenv("DATABASE_URL", "sqlite:///./app.db").replace("postgres://", "postgresql://", 1)
if DB_URL.startswith("postgresql://"):   # use the psycopg2 driver listed in requirements.txt
    DB_URL = DB_URL.replace("postgresql://", "postgresql+psycopg2://", 1)

engine = create_engine(
    DB_URL,
    connect_args={"check_same_thread": False} if DB_URL.startswith("sqlite") else {},
)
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
    return {
        "id": t.id,
        "text": t.text,
        "language": t.language,
        "created_at": t.created_at.isoformat() + "Z",
        "updated_at": t.updated_at.isoformat() + "Z",
    }


app = FastAPI(title="Vaani")

# ---------- Live transcription: browser mic -> this server -> Gemini Live API -> text back ----------
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-transcribe-live")
GEMINI_API_VERSION = os.getenv("GEMINI_API_VERSION", "v1alpha")


@app.websocket("/ws/transcribe")
async def ws_transcribe(ws: WebSocket):
    await ws.accept()
    key = os.getenv("GEMINI_API_KEY")
    if not key:
        await ws.send_json({"type": "error", "text": "The server has no GEMINI_API_KEY set."})
        await ws.close()
        return

    from google import genai
    from google.genai import types

    lang = ws.query_params.get("lang") or None  # empty = auto-detect any language
    cfg = types.LiveConnectConfig(
        response_modalities=["TEXT"],
        input_audio_transcription=types.AudioTranscriptionConfig(
            language_codes=[lang] if lang else []
        ),
    )

    client = genai.Client(
        api_key=key,
        http_options={"api_version": GEMINI_API_VERSION},
    )

    try:
        async with client.aio.live.connect(model=GEMINI_MODEL, config=cfg) as session:
            async def downstream():
                try:
                    while True:
                        async for r in session.receive():
                            sc = r.server_content
                            if not sc:
                                continue
                            i = getattr(sc, "interim_input_transcription", None)
                            f = getattr(sc, "input_transcription", None)
                            if i and i.text:
                                await ws.send_json({"type": "interim", "text": i.text})
                            if f and f.text:
                                await ws.send_json({"type": "final", "text": f.text})
                        await asyncio.sleep(0.05)
                except asyncio.CancelledError:
                    raise
                except Exception as e:
                    try:
                        await ws.send_json({"type": "error", "text": f"{type(e).__name__}: {e}"})
                    except Exception:
                        pass

            task = asyncio.create_task(downstream())
            await ws.send_json({"type": "ready"})

            try:
                while True:
                    msg = await ws.receive()
                    if msg["type"] == "websocket.disconnect":
                        break
                    if msg.get("bytes"):
                        await session.send_realtime_input(
                            audio=types.Blob(data=msg["bytes"], mime_type="audio/pcm;rate=16000")
                        )
                    elif msg.get("text") == "end":
                        await session.send_realtime_input(audio_stream_end=True)
                        await asyncio.sleep(2.5)  # let the last words arrive
                        await ws.send_json({"type": "done"})
                        break
            finally:
                task.cancel()

    except WebSocketDisconnect:
        pass
    except Exception as e:
        try:
            await ws.send_json(
                {
                    "type": "error",
                    "text": f"Gemini Live ({GEMINI_MODEL} @ {GEMINI_API_VERSION}) -> {type(e).__name__}: {e}",
                }
            )
        except Exception:
            pass
    finally:
        try:
            await ws.close()
        except Exception:
            pass


# ---------- CRUD ----------
@app.post("/api/transcriptions", status_code=201)
def create(body: TIn, db: Session = Depends(get_db)):
    t = Transcription(text=body.text, language=body.language)
    db.add(t)
    db.commit()
    db.refresh(t)
    return out(t)


@app.get("/api/transcriptions")
def list_all(db: Session = Depends(get_db)):
    return [out(t) for t in db.query(Transcription).order_by(Transcription.id.desc()).all()]


@app.get("/api/transcriptions/{tid}")
def read(tid: int, db: Session = Depends(get_db)):
    t = db.get(Transcription, tid)
    if not t:
        raise HTTPException(404, "Not found")
    return out(t)


@app.put("/api/transcriptions/{tid}")
def update(tid: int, body: TIn, db: Session = Depends(get_db)):
    t = db.get(Transcription, tid)
    if not t:
        raise HTTPException(404, "Not found")
    t.text, t.language = body.text, body.language or t.language
    db.commit()
    db.refresh(t)
    return out(t)


@app.delete("/api/transcriptions/{tid}", status_code=204)
def delete(tid: int, db: Session = Depends(get_db)):
    t = db.get(Transcription, tid)
    if not t:
        raise HTTPException(404, "Not found")
    db.delete(t)
    db.commit()


@app.get("/")
def home():
    return FileResponse("static/index.html")


app.mount("/static", StaticFiles(directory="static"), name="static")
