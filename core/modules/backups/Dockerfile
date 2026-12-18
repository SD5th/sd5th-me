FROM python:3.13-alpine

RUN apk add --no-cache coreutils docker-cli restic tzdata
WORKDIR /app
COPY app.py index.html ./
CMD ["python3", "/app/app.py", "serve"]
