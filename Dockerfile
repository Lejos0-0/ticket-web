# Dockerfile para FastAPI Backend
FROM python:3.11-slim

WORKDIR /app

# Copiar dependencias
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copiar código
COPY backend_api.py .

# Crear directorio para la base de datos
RUN mkdir -p /app/data

# Exponer puerto
EXPOSE 8000

# Variables de entorno
ENV DB_FILENAME=/app/data/hotel_tickets.db

# Comando de inicio
CMD ["uvicorn", "backend_api:app", "--host", "0.0.0.0", "--port", "8000"]