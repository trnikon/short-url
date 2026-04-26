FROM python:3.12-slim

WORKDIR /app

RUN pip install --no-cache-dir uv

COPY pyproject.toml README.md main.py ./
COPY backend ./backend

RUN uv pip install --system .

EXPOSE 8000

CMD ["uvicorn", "backend.interfaces.http.main:app", "--host", "0.0.0.0", "--port", "8000"]

