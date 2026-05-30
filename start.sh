#!/bin/bash
# SentryAI — startup script
# On a fresh machine the DB is seeded automatically from initdb/01_seed.sql
set -e

echo "Starting SentryAI..."
docker compose up -d --build

echo ""
echo "Waiting for services to be ready..."
sleep 10

echo ""
echo "SentryAI is running:"
echo "  Frontend : http://localhost:3000"
echo "  Backend  : http://localhost:5001"
echo ""
echo "Default login:"
echo "  Email   : admin@company.com"
echo "  Password: admin123"
