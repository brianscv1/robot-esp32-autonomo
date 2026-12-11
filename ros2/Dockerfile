# Imagen ROS 2 Humble para el controlador, el robot virtual y el puente de cámara.
# Se construye desde la raíz del proyecto.
FROM ros:humble-ros-base

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    FASTRTPS_DEFAULT_PROFILES_FILE=/app/fastdds.xml \
    PYTHONPATH=/app:/app/robot_virtual
RUN apt-get update \
 && apt-get install -y --no-install-recommends python3-pip python3-numpy \
 && rm -rf /var/lib/apt/lists/*
# OpenCV (sin ventanas) solo para leer cámaras RTSP (cámaras IP; el celular usa HTTP).
RUN pip3 install --no-cache-dir fastapi==0.115.6 "uvicorn==0.34.0" httpx==0.28.1 pillow==11.1.0 \
    opencv-python-headless==4.7.0.72

WORKDIR /app
COPY ros2/fastdds.xml ./fastdds.xml
COPY comun ./comun
COPY robot_virtual ./robot_virtual
COPY ros2/controlador.py ros2/puente_camara.py ./

COPY ros2/entrada.sh /entrada.sh
RUN chmod +x /entrada.sh
ENTRYPOINT ["/entrada.sh"]
CMD ["python3", "controlador.py"]
