# 🌐 Guía de Acceso Remoto - Duck DNS / playit.gg

Dos formas de exponer el servidor Minecraft en internet:

| | **Duck DNS** (principal) | **playit.gg** (respaldo) |
|---|---|---|
| Qué es | DNS dinámico: `tunombre.duckdns.org` → tu IP pública | Túnel vía relay de playit |
| Port forwarding | **Obligatorio** (25565/TCP) | No |
| Funciona con CGNAT | ❌ | ✅ |
| Latencia | Directa | +10-50ms |
| IP de casa expuesta | Sí | No |
| Dirección | `tunombre.duckdns.org` (puerto 25565 implícito) | `xxx.playit.gg:12345` |

**Regla:** si la IP WAN del router == IP pública (`curl -4 ifconfig.me`) → Duck DNS. Si la WAN es `100.64-127.x`, `10.x` o `172.16-31.x` → CGNAT → playit.gg.

---

## 🦆 Duck DNS (V29)

### Paso 1: Crear subdominio

1. Entra a <https://www.duckdns.org> e inicia sesión (GitHub/Google).
2. Crea un subdominio (ej: `miserver` → `miserver.duckdns.org`).
3. Copia el **token** de la parte superior.

### Paso 2: Port forward en el router

1. Fija la IP LAN del host (reserva DHCP en el router, ej: `192.168.100.50`). Verla: `ip -4 addr`.
2. En el router (`http://192.168.100.1`): NAT / Port Forwarding / Virtual Server:
   - Puerto externo `25565` → IP LAN del host, puerto interno `25565`, protocolo **TCP**.
3. ⚠️ **Solo 25565.** Nunca reenviar `8080` (API) ni `3000` (frontend): el panel controla el servidor y el socket Docker.

### Paso 3: Configurar `.env`

```bash
COMPOSE_PROFILES=duckdns
DUCKDNS_SUBDOMAIN=miserver        # sin .duckdns.org
DUCKDNS_TOKEN=xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx
```

### Paso 4: Levantar

```bash
docker compose up -d
docker compose logs -f duckdns     # debe decir "Your IP was updated" / OK
```

El contenedor actualiza la IP cada 5 min; si el ISP cambia tu IP, el dominio la sigue solo.

### Paso 5: Verificar

```bash
getent hosts miserver.duckdns.org   # debe dar tu IP pública
```

Probar desde **fuera** de tu red (datos móviles): muchos routers no soportan NAT loopback, así que desde casa conecta con `localhost` o la IP LAN.

Jugadores conectan a: `miserver.duckdns.org`

### Endurecimiento (recomendado con puerto abierto)

Bots escanean `25565` constantemente:

- `ONLINE_MODE=true` (ya por defecto) — solo cuentas premium.
- `WHITE_LIST=true` en `.env` + agregar amigos desde el panel (sección Whitelist) → `docker compose up -d minecraft`.
- RCON nunca publicado (V25).

### Troubleshooting Duck DNS

| Síntoma | Causa |
|---|---|
| Log `KO` | Token o subdominio incorrecto |
| Dominio resuelve OK pero nadie conecta | Port forward mal (IP LAN cambió, protocolo UDP en vez de TCP) o firewall host (`sudo ufw allow 25565/tcp`) |
| Conecta desde datos móviles, no desde casa | Router sin NAT loopback — usar IP LAN en casa |
| Dejó de funcionar de golpe | ISP pasó a CGNAT → revisar WAN, volver a playit |

Desactivar: `COMPOSE_PROFILES=` en `.env` + `docker compose --profile duckdns down duckdns` (y quitar el port forward).

---

## 🎮 playit.gg (respaldo / CGNAT)

## 🎯 ¿Por qué playit.gg?

| Característica | Ventaja |
|---|---|
| **100% Gratuito** | Sin limitaciones ni pagos mensuales |
| **Optimizado para Gaming** | Latencia baja, ideal para Minecraft |
| **URL Estable** | Los jugadores usan siempre la misma URL |
| **Sin Router** | No necesitas acceso al router |
| **Automático** | Un comando y ¡listo! |

## 📥 Instalación

### 🐳 Opción 1: Con Docker (RECOMENDADO)

Si estás usando Docker Compose, playit.gg ya está integrado en el container:

```bash
# 1. En el archivo .env, establece:
ENABLE_PLAYIT=true

# 2. Rebuilda la imagen (solo primera vez)
docker compose build minecraft

# 3. Inicia los servicios
docker compose up -d
```

El container ejecutará playit automáticamente. Ver logs:
```bash
docker compose logs -f minecraft
```

**Ventajas:**
- ✅ Playit integrado en el container
- ✅ Se inicia automáticamente
- ✅ Configuración persistente en volumen
- ✅ Sin scripts adicionales

**Nota:** La primera vez que ejecutes `ENABLE_PLAYIT=true`, necesitarás hacer setup interactivo. Puedes hacerlo:
```bash
# Opción A: Dentro del container (recomendado)
docker compose exec minecraft playit --secret_path /etc/playit/playit.toml setup

# Opción B: En el archivo docker-compose.yml, temporal
# Comenta "exec ./run.sh" y ejecuta setup, luego descomenta
```

### Opción 2: Script Automático (Local, sin Docker)

```bash
# Descargar e instalar playit.gg
./scripts/playit-setup.sh
```

Este script:
- ✅ Detecta tu SO y arquitectura
- ✅ Descarga la versión correcta
- ✅ Prepara todo

### Opción 3: Manual

```bash
# Linux x64
wget https://playit.gg/downloads/playit-linux-x64
chmod +x playit-linux-x64

# Linux ARM64
wget https://playit.gg/downloads/playit-linux-arm64
chmod +x playit-linux-arm64

# macOS
wget https://playit.gg/downloads/playit-macos-x64
chmod +x playit-macos-x64
```

## 🚀 Uso

### Paso 1: Iniciar el servidor Minecraft

```bash
docker compose up -d minecraft
docker compose logs -f minecraft
```

Espera a que diga "Done" (puede tardar minutos en primer inicio).

### Paso 2: Ejecutar playit.gg

En otra terminal:

```bash
./scripts/playit-run.sh
```

O con puerto personalizado:

```bash
./scripts/playit-run.sh 25565
```

### Paso 3: Obtener URL

playit.gg mostrará algo como:

```
🎮 Your server is online!
🌐 URL: play.playit.gg:12345
```

### Paso 4: Compartir con amigos

Los jugadores conectan con:
- **Host**: `play.playit.gg`
- **Puerto**: `12345` (el que te mostró playit.gg)

## 📊 Ejemplo Completo

**Terminal 1 - Servidor:**
```bash
cd Minecraft-Dockers
docker compose up -d
docker compose logs -f minecraft
```

**Terminal 2 - Tunneling:**
```bash
cd Minecraft-Dockers
./scripts/playit-setup.sh  # (solo primera vez)
./scripts/playit-run.sh
```

**Resultado:**
```
✅ Servidor corriendo en localhost:25565
✅ Expuesto globalmente en play.playit.gg:XXXXX
✅ Amigos pueden conectarse desde cualquier lugar
```

## 🔧 Opciones Avanzadas

### Ejecutar playit.gg en Background

```bash
nohup ./scripts/playit-run.sh > playit.log 2>&1 &
```

Ver logs:
```bash
tail -f playit.log
```

### Múltiples Puertos

Si tienes varios servicios:

```bash
# Terminal A - Minecraft
./scripts/playit-run.sh 25565

# Terminal B - Panel Web
./scripts/playit-run.sh 8080
```

### Script Integrado (Ambos Servicios)

```bash
#!/bin/bash

# Iniciar servidor Minecraft
docker compose up -d minecraft mysql-db web-panel

# Esperar a que esté listo
sleep 30

# Ejecutar playit en background
./scripts/playit-run.sh 25565 &
PLAYIT_PID=$!

echo "✅ Servidor y playit.gg iniciados"
echo "PID de playit: $PLAYIT_PID"

# Mantener activo
wait $PLAYIT_PID
```

## ⚠️ Limitaciones y Consideraciones

### Limitaciones de playit.gg (Plan Gratuito)
- Ancho de banda: Generoso (más que suficiente para Minecraft)
- Conexiones simultáneas: Ilimitadas
- Tiempo de actividad: Limitado (desactiva si no hay conexiones)

### Performance
- **Latencia**: +10-50ms extra (aceptable para Minecraft)
- **Velocidad**: Limitada principalmente por tu conexión de internet
- **Estabilidad**: Muy buena (99.9% uptime)

## 🎮 Alternativas

Si playit.gg no funciona:

### Ngrok
```bash
# Instalar
curl -s https://ngrok-agent.s3.amazonaws.com/ngrok-stable-linux-x64.zip | unzip -
./ngrok tcp 25565
```

### Cloudflare Tunnel
```bash
# Instalar cloudflared
# https://developers.cloudflare.com/cloudflare-one/connections/connect-apps/

cloudflared tunnel --url tcp://localhost:25565
```

## 🆘 Troubleshooting

### "Error: playit not found"
```bash
# Asegúrate de que está descargado
ls -la playit/
# Si no existe:
./scripts/playit-setup.sh
```

### "Connection refused"
```bash
# Verifica que el servidor Minecraft está corriendo
docker compose ps
docker compose logs minecraft
```

### "Latencia muy alta"
- Verifica tu conexión de internet
- Prueba con otro servidor playit.gg (cambia región)
- Considera usar port forwarding si es crítico

### "URL cambia constantemente"
- Usa playit.gg gratis (URL estable con sesión)
- La URL cambia si cierras playit y lo reabre

## 📚 Referencias

- [Sitio Web playit.gg](https://playit.gg)
- [Documentación oficial](https://playit.gg/docs)
- [Comunidad Discord](https://discord.gg/playit)

---

¿Dudas? Revisa `docker compose logs` y `playit.log` para más detalles.
