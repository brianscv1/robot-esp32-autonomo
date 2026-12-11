package edu.robot.datos.modelo;

import java.time.Instant;
import java.util.Map;
import org.springframework.data.annotation.Id;

/** Una orden en lenguaje natural y la misión que dejó el LLM («ordenes»). */
public record Orden(@Id String id, String texto, Boolean entendida, Map<String, Object> mision,
                    String respuesta, String motor, Instant fecha) {}
