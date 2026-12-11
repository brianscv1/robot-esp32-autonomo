package edu.robot.datos;

import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;

/** Backend de datos: expone por REST lo que los microservicios guardaron en MongoDB. */
@SpringBootApplication
public class DatosApplication {
    public static void main(String[] args) {
        SpringApplication.run(DatosApplication.class, args);
    }
}
