package edu.robot.datos.dao;

import edu.robot.datos.modelo.Decision;
import java.util.List;
import java.util.Map;

/** Acceso a las decisiones del VLA. Solo lectura: las escribe el microservicio. */
public interface DecisionDao {
    List<Decision> ultimas(String robot, int limite);

    long contar();

    /** Cuántas veces se eligió cada acción (ADELANTE, CURVA_IZQ, ...). */
    Map<String, Long> contarPorAccion();

    Double promedioMs();
}
