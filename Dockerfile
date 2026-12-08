# ---- OPELSS: Flask app image ----
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    FLASK_APP=run.py \
    PORT=8000 \
    UPLOAD_FOLDER=/app/instance/uploads

WORKDIR /app

# install python dependencies first so they are cached between code changes
COPY requirements.txt .
RUN pip install -r requirements.txt gunicorn==23.0.0

# copy the application
COPY . .

# run as an unprivileged user; uploads live in a volume mounted at /app/instance
RUN useradd --create-home --uid 1000 opelss \
    && mkdir -p /app/instance/uploads \
    && sed -i 's/\r$//' docker-entrypoint.sh \
    && chmod +x docker-entrypoint.sh \
    && chown -R opelss:opelss /app
USER opelss

EXPOSE 8000

ENTRYPOINT ["./docker-entrypoint.sh"]
CMD ["sh", "-c", "exec gunicorn --bind 0.0.0.0:${PORT} --workers ${GUNICORN_WORKERS:-3} --timeout 120 --access-logfile - 'app:create_app()'"]
