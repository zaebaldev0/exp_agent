# Агент с ботом поверх основы docker/pi: Python и наш код. Собирать через docker compose.
FROM pi

USER root
RUN apt-get update \
  && apt-get install -y --no-install-recommends python3 python3-venv \
  && rm -rf /var/lib/apt/lists/*
COPY requirements.txt /tmp/
RUN python3 -m venv /opt/venv && /opt/venv/bin/pip install --no-cache-dir -r /tmp/requirements.txt

USER node
ENV PATH=/opt/venv/bin:$PATH PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
COPY --chown=node:node config.py ./
COPY --chown=node:node agent agent
COPY --chown=node:node tests tests
COPY --chown=node:node skills skills
RUN mkdir logs

CMD ["python", "-m", "tests.bot"]
