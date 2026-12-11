package edu.robot.datos.servicio;

import edu.robot.datos.dao.DecisionDao;
import edu.robot.datos.dao.EpisodioDao;
import edu.robot.datos.dao.OrdenDao;
import edu.robot.datos.modelo.Decision;
import edu.robot.datos.modelo.Episodio;
import edu.robot.datos.modelo.Orden;
import edu.robot.datos.web.EpisodioCierre;
import edu.robot.datos.web.EpisodioNuevo;
import java.time.Instant;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Objects;
import java.util.Optional;
import org.springframework.stereotype.Service;

/** Reglas de negocio sobre los DAO: límites, estadísticas y ciclo de vida de los episodios. */
@Service
public class DatosServicio {
    public static final int LIMITE_MAXIMO = 200;
    private final DecisionDao decisiones;
    private final OrdenDao ordenes;
    private final EpisodioDao episodios;

    public DatosServicio(DecisionDao decisiones, OrdenDao ordenes, EpisodioDao episodios) {
        this.decisiones = decisiones;
        this.ordenes = ordenes;
        this.episodios = episodios;
    }

    private static int acotar(int limite) {
        return Math.max(1, Math.min(limite, LIMITE_MAXIMO));
    }

    public List<Decision> decisiones(String robot, int limite) {
        return decisiones.ultimas(robot, acotar(limite));
    }

    public List<Orden> ordenes(int limite) {
        return ordenes.ultimas(acotar(limite));
    }

    public List<Episodio> episodios(int limite) {
        return episodios.ultimos(acotar(limite));
    }

    public Optional<Episodio> episodio(String id) {
        return episodios.buscar(id);
    }

    public Episodio abrir(EpisodioNuevo n) {
        Episodio e = new Episodio();
        e.setRobot(n.robot());
        e.setInstruccion(n.instruccion());
        e.setVelocidad(n.velocidad());
        e.setVueltasMeta(n.vueltasMeta());
        e.setFuenteCamara(n.fuenteCamara());
        e.setInicio(Instant.now());
        return episodios.guardar(e);
    }

    public Optional<Episodio> cerrar(String id, EpisodioCierre c) {
        return episodios.buscar(id).map(e -> {
            e.setVueltas(c.vueltas());
            e.setChoques(c.choques());
            e.setDecisiones(c.decisiones());
            if (c.tiemposVuelta() != null) {
                e.setTiemposVuelta(c.tiemposVuelta().stream().filter(Objects::nonNull).toList());
            }
            e.setMotivoFin(c.motivoFin());
            e.setFin(Instant.now());
            e.setEstado("terminado");
            return episodios.guardar(e);
        });
    }

    public Map<String, Object> estadisticas() {
        List<Episodio> todos = episodios.todos();
        Double mejorVuelta = todos.stream().flatMap(e -> e.getTiemposVuelta().stream())
                .filter(t -> t != null && t > 0).min(Double::compare).orElse(null);
        Map<String, Object> r = new LinkedHashMap<>();
        r.put("decisiones", decisiones.contar());
        r.put("accionesPorTipo", decisiones.contarPorAccion());
        r.put("msPromedioVla", decisiones.promedioMs());
        r.put("ordenes", ordenes.contar());
        r.put("episodios", episodios.contar());
        r.put("vueltasTotales", todos.stream().mapToInt(Episodio::getVueltas).sum());
        r.put("choquesTotales", todos.stream().mapToInt(Episodio::getChoques).sum());
        r.put("mejorVueltaS", mejorVuelta);
        return r;
    }
}
