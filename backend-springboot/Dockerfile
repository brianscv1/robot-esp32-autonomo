# Compila con Maven y corre solo el .jar en una imagen JRE.
FROM maven:3.9-eclipse-temurin-21 AS compilar
WORKDIR /src
COPY pom.xml .
RUN mvn -q -B dependency:go-offline
COPY src ./src
RUN mvn -q -B -DskipTests package

FROM eclipse-temurin:21-jre
RUN useradd --create-home --uid 10001 servicio
USER servicio
WORKDIR /app
COPY --from=compilar /src/target/datos.jar ./datos.jar
EXPOSE 8080
ENTRYPOINT ["java", "-jar", "/app/datos.jar"]
