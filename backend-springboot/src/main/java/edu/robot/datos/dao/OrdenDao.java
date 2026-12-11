package edu.robot.datos.dao;

import edu.robot.datos.modelo.Orden;
import java.util.List;

/** Acceso a las órdenes en lenguaje natural que interpretó el LLM. Solo lectura. */
public interface OrdenDao {
    List<Orden> ultimas(int limite);

    long contar();
}
