package edu.robot.datos.dao;

import edu.robot.datos.modelo.Decision;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import org.bson.Document;
import org.springframework.data.domain.Sort;
import org.springframework.data.mongodb.core.MongoTemplate;
import org.springframework.data.mongodb.core.aggregation.Aggregation;
import org.springframework.data.mongodb.core.query.Criteria;
import org.springframework.data.mongodb.core.query.Query;
import org.springframework.stereotype.Repository;

@Repository
public class DecisionDaoMongo implements DecisionDao {
    private static final String COLECCION = "decisiones";
    private final MongoTemplate mongo;

    public DecisionDaoMongo(MongoTemplate mongo) {
        this.mongo = mongo;
    }

    @Override
    public List<Decision> ultimas(String robot, int limite) {
        Query q = new Query().with(Sort.by(Sort.Direction.DESC, "fecha")).limit(limite);
        if (robot != null) {
            q.addCriteria(Criteria.where("robot").is(robot));
        }
        return mongo.find(q, Decision.class, COLECCION);
    }

    @Override
    public long contar() {
        return mongo.estimatedCount(COLECCION);
    }

    @Override
    public Map<String, Long> contarPorAccion() {
        Aggregation agg = Aggregation.newAggregation(
                Aggregation.group("accion.nombre").count().as("total"),
                Aggregation.sort(Sort.Direction.DESC, "total"));
        Map<String, Long> res = new LinkedHashMap<>();
        for (Document d : mongo.aggregate(agg, COLECCION, Document.class)) {
            Object nombre = d.get("_id");
            res.put(nombre == null ? "?" : nombre.toString(), ((Number) d.get("total")).longValue());
        }
        return res;
    }

    @Override
    public Double promedioMs() {
        Aggregation agg = Aggregation.newAggregation(Aggregation.group().avg("ms").as("promedio"));
        Document d = mongo.aggregate(agg, COLECCION, Document.class).getUniqueMappedResult();
        return d == null || d.get("promedio") == null ? null : ((Number) d.get("promedio")).doubleValue();
    }
}
