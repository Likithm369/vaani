# Speech to Text (Hindi + English, near real-time)

Stack: FastAPI, faster-whisper (open source Whisper), SQLAlchemy, SQLite locally / PostgreSQL in the cloud.

## Run locally
    pip install -r requirements.txt
    uvicorn main:app --reload
Open http://localhost:8000 (microphone works on localhost). First start downloads the Whisper model.

## Config (env vars)
- DATABASE_URL   e.g. postgresql://user:pass@host/db (defaults to SQLite)
- WHISPER_MODEL  tiny | base | small (default) | medium
- WHISPER_LANG   force a language code such as "hi" if auto-detect flips between clips

## Deploy (Render free web service + Neon PostgreSQL)
1. Create a free PostgreSQL database on neon.tech and copy its connection string.
2. On render.com: New > Web Service > connect this GitHub repo > Language: Docker > Instance type: Free.
3. Add environment variables: DATABASE_URL (Neon string), WHISPER_MODEL (tiny, or base if memory allows).
4. Deploy, then open the onrender.com URL (HTTPS, so the microphone works).

Free instances sleep when idle, so the first load after a break takes about a minute.

## API
POST/GET /api/transcriptions, GET/PUT/DELETE /api/transcriptions/{id}, WebSocket /ws/transcribe
