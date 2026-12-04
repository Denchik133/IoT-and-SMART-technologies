FROM python:3.12-slim
WORKDIR /app
COPY processor/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt
COPY common ./common
COPY processor ./processor
CMD ["python", "-m", "processor.service"]
