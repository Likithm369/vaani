# Vaani: live speech to text in any language

Stack: FastAPI, Gemini Live API (gemini-3.5-transcribe-live), SQLAlchemy, PostgreSQL (Neon).
The browser streams microphone audio to the server, the server relays it to Gemini Live,
and interim and final transcripts stream back. Language is auto-detected, including mid-sentence switches.

## Environment variables
- GEMINI_API_KEY  free key from https://aistudio.google.com/apikey
- DATABASE_URL    PostgreSQL connection string (defaults to local SQLite)

## Run locally
    pip install -r requirements.txt
    GEMINI_API_KEY=... uvicorn main:app --reload

## Deploy (Render free web service + Neon PostgreSQL)
1. Create a free PostgreSQL database on neon.tech and copy its connection string.
2. On render.com: New > Web Service > connect this GitHub repo > Language: Docker > Instance type: Free.
3. Add environment variables: DATABASE_URL (Neon string) and GEMINI_API_KEY.
4. Deploy, then open the onrender.com URL (HTTPS, so the microphone works).

Free instances sleep when idle, so the first load after a break takes about a minute.

## API
POST/GET /api/transcriptions, GET/PUT/DELETE /api/transcriptions/{id}, WebSocket /ws/transcribe
