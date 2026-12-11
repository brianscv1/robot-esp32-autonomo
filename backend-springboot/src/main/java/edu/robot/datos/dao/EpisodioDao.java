package edu.robot.datos.dao;

import edu.robot.datos.modelo.Episodio;
import java.util.List;
import java.util.Optional;

/** Acceso a los episodios (recorridos). Es la única colección que escribe este backend. */
public interface EpisodioDao {
    Episodio guardar(Episodio episodio);

    Optional<Episodio> buscar(String id);

    List<Episodio> ultimos(int limite);

    long contar();

    List<Episodio> todos();
}
