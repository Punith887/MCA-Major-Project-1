FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py ./app.py
COPY faults.py ./faults.py
COPY structured_logging.py ./structured_logging.py
COPY run.py ./run.py
COPY static ./static
USER 10001:10001
EXPOSE 8010
EXPOSE 9100
CMD ["python", "run.py"]
