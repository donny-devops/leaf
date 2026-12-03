FROM python:3.12-slim

RUN apt-get update -qq && apt-get install -y -qq --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .

EXPOSE 8100
CMD ["uvicorn", "mock_agents:app", "--host", "0.0.0.0", "--port", "8100"]
