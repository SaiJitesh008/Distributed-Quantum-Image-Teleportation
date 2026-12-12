FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY qimtel ./qimtel
COPY app.py ./
COPY assets/ assets/
COPY gallery ./gallery
COPY templates ./templates
COPY static ./static
EXPOSE 5000
ENV QIMTEL_HOST=0.0.0.0 QIMTEL_PORT=5000
CMD ["python", "app.py"]
