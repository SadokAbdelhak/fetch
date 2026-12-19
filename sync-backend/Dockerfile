FROM node:22-alpine
WORKDIR /app
COPY package.json package-lock.json* ./
RUN npm install --omit=dev
COPY server.mjs ./
ENV PORT=8787
ENV HOST=0.0.0.0
ENV FETCH_SYNC_DB_PATH=/app/data/sync_relay.db
EXPOSE 8787
CMD ["node", "server.mjs"]
