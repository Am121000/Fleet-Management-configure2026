FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY main.py .
COPY backend backend
COPY frontend frontend
ENV DB_PATH=/data/fleet.db
VOLUME /data
EXPOSE 8000
CMD ["python", "main.py"]
