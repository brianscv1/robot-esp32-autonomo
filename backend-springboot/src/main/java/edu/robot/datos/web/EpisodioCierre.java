package edu.robot.datos.web;

import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.Size;
import java.util.List;

/** Lo que manda el nodo ROS 2 al terminar una misión. */
public record EpisodioCierre(
        @Min(0) @Max(1000) int vueltas,
        @Min(0) @Max(100000) int choques,
        @Min(0) @Max(10000000) int decisiones,
        @Size(max = 1000) List<Double> tiemposVuelta,
        @Size(max = 200) String motivoFin) {}
