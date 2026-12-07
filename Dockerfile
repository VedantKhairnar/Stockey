FROM python:3.12-slim
WORKDIR /app
COPY dashboard/ dashboard/
COPY demo/ trader/
ENV DASH_PUBLIC=1 PYTHONUNBUFFERED=1
CMD ["python3", "dashboard/server.py"]
