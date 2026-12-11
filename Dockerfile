FROM node:24-bookworm-slim AS browser
WORKDIR /build
COPY package.json package-lock.json ./
RUN npm ci
COPY frontend ./frontend
RUN npm run build:neon-auth

FROM python:3.12-slim-bookworm
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY *.py ./
COPY utils ./utils
COPY templates ./templates
COPY static ./static
COPY --from=browser /build/static/js/neon-signup.bundle.js ./static/js/
CMD ["gunicorn", "--workers", "1", "app:app"]
