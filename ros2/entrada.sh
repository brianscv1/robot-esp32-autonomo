#!/bin/bash
# Carga ROS 2 Humble y ejecuta el programa indicado.
set -e
source /opt/ros/humble/setup.bash
exec "$@"
