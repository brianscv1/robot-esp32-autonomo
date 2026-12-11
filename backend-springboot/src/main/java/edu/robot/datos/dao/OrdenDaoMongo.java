package edu.robot.datos.dao;

import edu.robot.datos.modelo.Orden;
import java.util.List;
import org.springframework.data.domain.Sort;
import org.springframework.data.mongodb.core.MongoTemplate;
import org.springframework.data.mongodb.core.query.Query;
import org.springframework.stereotype.Repository;

@Repository
public class OrdenDaoMongo implements OrdenDao {
    private static final String COLECCION = "ordenes";
    private final MongoTemplate mongo;

    public OrdenDaoMongo(MongoTemplate mongo) {
        this.mongo = mongo;
    }

    @Override
    public List<Orden> ultimas(int limite) {
        return mongo.find(new Query().with(Sort.by(Sort.Direction.DESC, "fecha")).limit(limite), Orden.class, COLECCION);
    }

    @Override
    public long contar() {
        return mongo.estimatedCount(COLECCION);
    }
}
