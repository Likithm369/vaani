FROM python:3.11-slim
WORKDIR /app
# "tiny" fits a 512 MB free host. Use "base" or "small" if you have more memory.
ENV WHISPER_MODEL=tiny PORT=10000
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
# Download the model at build time so the first request isn't slow
RUN python -c "import os; from faster_whisper import WhisperModel; WhisperModel(os.environ['WHISPER_MODEL'], device='cpu', compute_type='int8')"
CMD ["sh", "-c", "uvicorn main:app --host 0.0.0.0 --port ${PORT}"]
