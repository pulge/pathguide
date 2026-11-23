# PathGuide hosted run: the alert bot, the guardian app and the simulated wearer in one container.
# Build:  docker build -t pathguide .
# Run:    docker run -p 8787:8787 -e PATHGUIDE_BOT_TOKEN=... -e PATHGUIDE_DEVICE_KEY=... pathguide
# Settings come from environment variables (see .env.example); the guardian app is built into the image.

FROM node:22-alpine AS app
WORKDIR /build/mobile
COPY mobile/package.json mobile/package-lock.json ./
RUN npm ci
# the app's mock mode imports the sample route from ../../tools
COPY tools/mock-route/route.json /build/tools/mock-route/route.json
COPY mobile/ ./
RUN npm run build

FROM python:3.12-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 \
    PATHGUIDE_LISTEN_HOST=0.0.0.0 \
    PATHGUIDE_AUTH_MODE=open
COPY alerts/ ./alerts/
COPY tools/deploy_start.py ./tools/deploy_start.py
COPY tools/mock-route/route.json ./tools/mock-route/route.json
COPY --from=app /build/mobile/dist ./mobile/dist
EXPOSE 8787
CMD ["python", "tools/deploy_start.py"]
