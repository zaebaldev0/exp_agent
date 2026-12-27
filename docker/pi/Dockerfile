# Основа: pi и мост Claude. Нашего кода здесь нет, поэтому пересобирается редко.
FROM node:24-bookworm-slim

RUN apt-get update \
  && apt-get install -y --no-install-recommends ca-certificates \
  && rm -rf /var/lib/apt/lists/*
RUN npm install -g --ignore-scripts @earendil-works/pi-coding-agent@1.12.0 && npm cache clean --force

USER node
ENV HOME=/home/node
RUN pi install npm:pi-claude-bridge@0.13.4 && npm cache clean --force
