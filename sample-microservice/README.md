# Sample Spring Boot Microservice

A minimal Spring Boot microservice exposing a REST API with sample status response.

## API

| Method | Endpoint     | Description                    |
|--------|--------------|--------------------------------|
| GET    | /api/status  | Returns service status (200 OK)|

### Example Response

```json
{
  "status": "UP",
  "code": 200,
  "message": "Service is running"
}
```

## Run

**Important:** Run from the `sample-microservice` directory (where `pom.xml` lives):

```bash
cd sample-microservice
mvn spring-boot:run
```

If you get "No plugin found for prefix 'spring-boot'", use the full goal:

```bash
cd sample-microservice
mvn org.springframework.boot:spring-boot-maven-plugin:run
```

The API will be available at `http://localhost:8081/api/status` (port 8081 to avoid conflicts).

## Requirements

- Java 17+
