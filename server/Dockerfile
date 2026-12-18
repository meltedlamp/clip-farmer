# Clip Farmer type-to-clip server. Works on Hugging Face Docker Spaces (port 7860, user 1000) and any Docker host.
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    CF_DATA_DIR=/tmp/clipfarmer

RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg libglib2.0-0 ca-certificates \
 && rm -rf /var/lib/apt/lists/*

# Hugging Face runs containers as uid 1000
RUN useradd -m -u 1000 user
USER user
ENV HOME=/home/user \
    PATH=/home/user/.local/bin:$PATH \
    HF_HOME=/home/user/.cache/huggingface
WORKDIR /home/user/app

COPY --chown=user requirements.txt .
RUN pip install --user -r requirements.txt

# Bake the speech model into the image so the first job doesn't wait for a download.
ARG CF_WHISPER_MODEL=tiny
ENV CF_WHISPER_MODEL=${CF_WHISPER_MODEL}
RUN python -c "from faster_whisper import WhisperModel; WhisperModel('${CF_WHISPER_MODEL}', device='cpu', compute_type='int8')"

COPY --chown=user app ./app

EXPOSE 7860
# PORT lets the same image run on hosts that pick the port (Render, Koyeb...). Hugging Face uses 7860.
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-7860} --proxy-headers --forwarded-allow-ips='*'"]
