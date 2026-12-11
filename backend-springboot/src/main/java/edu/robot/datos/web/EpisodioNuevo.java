package edu.robot.datos.web;

import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Pattern;
import jakarta.validation.constraints.Size;

/** Lo que manda el nodo ROS 2 al arrancar una misión. */
public record EpisodioNuevo(
        @NotBlank @Pattern(regexp = "^[\\w-]{1,40}$") String robot,
        @Size(max = 200) String instruccion,
        @Pattern(regexp = "^(lenta|normal|rapida)$") String velocidad,
        @Min(1) @Max(10) Integer vueltasMeta,
        @Pattern(regexp = "^(virtual|celular|esp32cam)$") String fuenteCamara) {}
