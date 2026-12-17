FROM python:3.13.9-alpine3.22@sha256:53739acebd52a300f19f52d93f2a6165f63300689bdf6f8af2bff0d63780e5e6
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /opt/readonly
COPY monitoring/docker-stats/transport.py ./
COPY monitoring/remediation-broker/broker.py monitoring/remediation-broker/restart.py ./
USER 10001:10001
EXPOSE 8099
CMD ["python", "broker.py"]
