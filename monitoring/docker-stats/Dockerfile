FROM python:3.13.9-alpine3.22@sha256:53739acebd52a300f19f52d93f2a6165f63300689bdf6f8af2bff0d63780e5e6
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /opt/stats
COPY transport.py broker.py collector.py probe.py ./
USER 10001:10001
CMD ["python", "collector.py"]
