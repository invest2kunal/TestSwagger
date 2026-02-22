#!/bin/bash
# Start Spring Boot API and Streamlit Jira integration

set -e
cd "$(dirname "$0")"

PORT=8081

cleanup() {
  echo ""
  echo "Stopping Spring Boot..."
  kill $SPRING_PID 2>/dev/null || true
  exit 0
}
trap cleanup SIGINT SIGTERM

# Kill existing process on port 8081 if any
if lsof -ti:$PORT >/dev/null 2>&1; then
  echo "Port $PORT in use. Stopping existing process..."
  lsof -ti:$PORT | xargs kill -9 2>/dev/null || true
  sleep 2
fi

echo "Starting Spring Boot service (port $PORT)..."
(cd sample-microservice && mvn spring-boot:run) &
SPRING_PID=$!

echo "Waiting for Spring Boot to start..."
sleep 10

echo "Starting Streamlit..."
source .venv/bin/activate
streamlit run jira_integration/app.py

cleanup
