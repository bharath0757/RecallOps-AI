FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt \
    && useradd --create-home --uid 10001 recallops \
    && mkdir /app/data && chown recallops:recallops /app/data
COPY --chown=recallops:recallops backend ./backend
COPY --chown=recallops:recallops public ./public
COPY --chown=recallops:recallops datasets/historical_incidents.json ./datasets/historical_incidents.json
COPY --chown=recallops:recallops results ./results
USER recallops
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=3)"
CMD ["python", "-m", "uvicorn", "backend.app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-proxy-headers", "--no-access-log"]
