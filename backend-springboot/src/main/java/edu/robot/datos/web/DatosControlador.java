package edu.robot.datos.web;

import edu.robot.datos.modelo.Decision;
import edu.robot.datos.modelo.Episodio;
import edu.robot.datos.modelo.Orden;
import edu.robot.datos.servicio.DatosServicio;
import jakarta.validation.Valid;
import jakarta.validation.constraints.Pattern;
import java.util.List;
import java.util.Map;
import org.springframework.http.HttpStatus;
import org.springframework.validation.annotation.Validated;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;
import org.springframework.web.server.ResponseStatusException;

/** API REST de datos. El gateway la publica en /api/datos/. */
@RestController
@RequestMapping("/api")
@Validated
public class DatosControlador {
    private static final String ID_MONGO = "^[0-9a-f]{24}$";
    private final DatosServicio servicio;

    public DatosControlador(DatosServicio servicio) {
        this.servicio = servicio;
    }

    @GetMapping("/salud")
    public Map<String, Object> salud() {
        return Map.of("ok", true, "servicio", "backend-springboot");
    }

    @GetMapping("/decisiones")
    public List<Decision> decisiones(@RequestParam(defaultValue = "30") int limite,
                                     @RequestParam(required = false) @Pattern(regexp = "^[\\w-]{1,40}$") String robot) {
        return servicio.decisiones(robot, limite);
    }

    @GetMapping("/ordenes")
    public List<Orden> ordenes(@RequestParam(defaultValue = "20") int limite) {
        return servicio.ordenes(limite);
    }

    @GetMapping("/estadisticas")
    public Map<String, Object> estadisticas() {
        return servicio.estadisticas();
    }

    @GetMapping("/episodios")
    public List<Episodio> episodios(@RequestParam(defaultValue = "20") int limite) {
        return servicio.episodios(limite);
    }

    @GetMapping("/episodios/{id}")
    public Episodio episodio(@PathVariable @Pattern(regexp = ID_MONGO) String id) {
        return servicio.episodio(id).orElseThrow(() -> new ResponseStatusException(HttpStatus.NOT_FOUND, "No existe ese episodio."));
    }

    @PostMapping("/episodios")
    @ResponseStatus(HttpStatus.CREATED)
    public Episodio abrir(@Valid @RequestBody EpisodioNuevo nuevo) {
        return servicio.abrir(nuevo);
    }

    @PutMapping("/episodios/{id}")
    public Episodio cerrar(@PathVariable @Pattern(regexp = ID_MONGO) String id, @Valid @RequestBody EpisodioCierre cierre) {
        return servicio.cerrar(id, cierre)
                .orElseThrow(() -> new ResponseStatusException(HttpStatus.NOT_FOUND, "No existe ese episodio."));
    }
}
