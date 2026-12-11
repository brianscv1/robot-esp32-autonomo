package edu.robot.datos.modelo;

import java.time.Instant;
import java.util.ArrayList;
import java.util.List;
import org.springframework.data.annotation.Id;
import org.springframework.data.mongodb.core.mapping.Document;

/** Un recorrido del robot: desde que arranca la misión hasta que se detiene. */
@Document("episodios")
public class Episodio {
    @Id
    private String id;
    private String robot;
    private String instruccion;
    private String velocidad;
    private Integer vueltasMeta;
    private String fuenteCamara;
    private Instant inicio;
    private Instant fin;
    private String estado = "en_curso";
    private int vueltas;
    private int choques;
    private int decisiones;
    private List<Double> tiemposVuelta = new ArrayList<>();
    private String motivoFin;

    public String getId() { return id; }
    public void setId(String id) { this.id = id; }
    public String getRobot() { return robot; }
    public void setRobot(String robot) { this.robot = robot; }
    public String getInstruccion() { return instruccion; }
    public void setInstruccion(String instruccion) { this.instruccion = instruccion; }
    public String getVelocidad() { return velocidad; }
    public void setVelocidad(String velocidad) { this.velocidad = velocidad; }
    public Integer getVueltasMeta() { return vueltasMeta; }
    public void setVueltasMeta(Integer vueltasMeta) { this.vueltasMeta = vueltasMeta; }
    public String getFuenteCamara() { return fuenteCamara; }
    public void setFuenteCamara(String fuenteCamara) { this.fuenteCamara = fuenteCamara; }
    public Instant getInicio() { return inicio; }
    public void setInicio(Instant inicio) { this.inicio = inicio; }
    public Instant getFin() { return fin; }
    public void setFin(Instant fin) { this.fin = fin; }
    public String getEstado() { return estado; }
    public void setEstado(String estado) { this.estado = estado; }
    public int getVueltas() { return vueltas; }
    public void setVueltas(int vueltas) { this.vueltas = vueltas; }
    public int getChoques() { return choques; }
    public void setChoques(int choques) { this.choques = choques; }
    public int getDecisiones() { return decisiones; }
    public void setDecisiones(int decisiones) { this.decisiones = decisiones; }
    public List<Double> getTiemposVuelta() { return tiemposVuelta; }
    public void setTiemposVuelta(List<Double> tiemposVuelta) { this.tiemposVuelta = tiemposVuelta; }
    public String getMotivoFin() { return motivoFin; }
    public void setMotivoFin(String motivoFin) { this.motivoFin = motivoFin; }
}
