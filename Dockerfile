FROM python:3.12-slim

WORKDIR /app
COPY . .

ENV PYTHONUNBUFFERED=1
EXPOSE 8770

# 容器内需要监听 0.0.0.0 才能被外部访问
CMD ["python", "app.py", "--host", "0.0.0.0", "--port", "8770", "--no-browser"]
