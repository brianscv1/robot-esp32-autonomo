package edu.robot.datos.modelo;

import java.time.Instant;
import java.util.Map;
import org.springframework.data.annotation.Id;

/** Una decisión del VLA: a_t = π(s_t). La escribe el microservicio VLA en «decisiones». */
public record Decision(@Id String id, String robot, Accion accion, Map<String, Object> mision,
                       Map<String, Object> analisis, Double ms, Instant fecha) {

    public record Accion(Integer codigo, Integer velocidad, String nombre, String binario, String razon) {}
}
