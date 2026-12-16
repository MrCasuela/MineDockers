#!/bin/bash

# Quick Start Script para Minecraft Panel v2.0
# Uso: bash QUICK_START.sh

echo "🚀 Minecraft Panel v2.0 - Quick Start"
echo "====================================="
echo ""

# Verificar si Docker está instalado
if ! command -v docker &> /dev/null; then
    echo "❌ Docker no está instalado"
    echo "Por favor instala Docker desde: https://docker.com"
    exit 1
fi

# Detectar Docker Compose: plugin v2+ (`docker compose`) o binario legacy v1
if docker compose version &> /dev/null; then
    COMPOSE="docker compose"
elif command -v docker-compose &> /dev/null; then
    COMPOSE="docker-compose"
else
    echo "❌ Docker Compose no está instalado"
    echo "Instala el plugin: https://docs.docker.com/compose/install/"
    exit 1
fi

echo "✅ Docker y Compose encontrados ($COMPOSE)"
echo ""

# Crear .env si no existe
if [ ! -f .env ]; then
    echo "📝 Creando .env desde .env.example..."
    if [ -f .env.example ]; then
        cp .env.example .env
        echo "✅ .env creado. Por favor edítalo con tus valores:"
        echo "   - RCON_PASSWORD"
        echo "   - MC_SERVER_NAME"
        echo "   - Otros valores según necesites"
        echo ""
        read -p "¿Presiona Enter cuando hayas editado .env..."
    else
        echo "❌ No se encontró .env.example"
        exit 1
    fi
else
    echo "✅ .env ya existe"
fi

echo ""
echo "🔨 Construyendo imágenes Docker..."
$COMPOSE build --no-cache

echo ""
echo "🚀 Iniciando servicios..."
$COMPOSE up -d

echo ""
echo "⏳ Esperando a que los servicios se inicien..."
sleep 10

echo ""
echo "📊 Estado de los servicios:"
$COMPOSE ps

echo ""
echo "✅ ¡Panel Minecraft v2.0 iniciado!"
echo ""
echo "🌐 Acceso:"
echo "   • Frontend:  http://localhost:3000"
echo "   • API:       http://localhost:8080"
echo "   • Servidor:  localhost:25565"
if grep -q '^COMPOSE_PROFILES=.*duckdns' .env 2>/dev/null; then
    echo "   • Internet:  $(grep '^DUCKDNS_SUBDOMAIN=' .env | cut -d= -f2).duckdns.org (Duck DNS)"
fi
echo ""
echo "📚 Documentación:"
echo "   • Guía de uso:  cat FRONTEND_GUIDE.md"
echo "   • Cambios:      cat CHANGES.md"
echo "   • Internet:     cat TUNNELING.md (Duck DNS / playit.gg)"
echo ""
echo "🔍 Útil:"
echo "   • Ver logs:    docker compose logs -f"
echo "   • Parar:       docker compose down"
echo "   • Reiniciar:   docker compose restart"
echo ""
