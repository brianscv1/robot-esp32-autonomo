package edu.robot.datos.dao;

import edu.robot.datos.modelo.Episodio;
import java.util.List;
import java.util.Optional;
import org.springframework.data.domain.Sort;
import org.springframework.data.mongodb.core.MongoTemplate;
import org.springframework.data.mongodb.core.query.Query;
import org.springframework.stereotype.Repository;

@Repository
public class EpisodioDaoMongo implements EpisodioDao {
    private final MongoTemplate mongo;

    public EpisodioDaoMongo(MongoTemplate mongo) {
        this.mongo = mongo;
    }

    @Override
    public Episodio guardar(Episodio episodio) {
        return mongo.save(episodio);
    }

    @Override
    public Optional<Episodio> buscar(String id) {
        return Optional.ofNullable(mongo.findById(id, Episodio.class));
    }

    @Override
    public List<Episodio> ultimos(int limite) {
        return mongo.find(new Query().with(Sort.by(Sort.Direction.DESC, "inicio")).limit(limite), Episodio.class);
    }

    @Override
    public long contar() {
        return mongo.estimatedCount(Episodio.class);
    }

    @Override
    public List<Episodio> todos() {
        return mongo.find(new Query().limit(5000), Episodio.class);
    }
}
