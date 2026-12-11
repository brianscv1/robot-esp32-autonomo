# Imagen común para los microservicios de IA (llm, vlm, vla).
# Se construye desde la raíz del proyecto para poder copiar comun/.
FROM python:3.12-slim

ARG SERVICIO
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

COPY microservicios/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY comun ./comun
COPY microservicios/${SERVICIO}/app.py ./app.py

RUN useradd --create-home --uid 10001 servicio
USER servicio

EXPOSE 8000
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000"]
