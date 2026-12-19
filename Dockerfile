FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY pyproject.toml README.md LICENSE THIRD_PARTY_NOTICES.md ./
COPY src/vocab_tutor/ ./src/vocab_tutor/
RUN python -m pip install --no-cache-dir '.[telegram]' tzdata \
    && useradd --uid 10001 --create-home tutor \
    && install -d -m 0700 -o tutor -g tutor /data
USER tutor
WORKDIR /data
ENTRYPOINT ["tutor"]
CMD ["--db", "/data/local.sqlite3"]
