FROM python:3.12-bookworm

# Install Playwright system dependencies + Chromium
RUN pip install playwright && playwright install chromium --with-deps

WORKDIR /app

# Install Python deps
COPY pyproject.toml .
RUN pip install --no-cache-dir .

# Copy source
COPY src/ src/

EXPOSE 8899

CMD ["uvicorn", "src.server.app:app", "--host", "0.0.0.0", "--port", "8899"]
