# Environnement isolé pour le Java : JDK 21 + JUnit 5 (lanceur en ligne de commande)
FROM eclipse-temurin:21-jdk
ADD https://repo1.maven.org/maven2/org/junit/platform/junit-platform-console-standalone/1.10.2/junit-platform-console-standalone-1.10.2.jar /opt/junit.jar
RUN chmod 644 /opt/junit.jar
WORKDIR /tmp
