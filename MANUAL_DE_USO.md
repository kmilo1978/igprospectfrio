# Manual de Uso - Instagram Outreach Tool

## Tabla de Contenidos

1. [Descripcion General](#descripcion-general)
2. [Instalacion](#instalacion)
3. [Configuracion](#configuracion)
4. [Sistema de Tiers (Niveles de Cuenta)](#sistema-de-tiers)
5. [Warmup Scheduler (Calentamiento Automatico)](#warmup-scheduler)
6. [Uso via Web Dashboard](#uso-via-web-dashboard)
7. [Uso via CLI (Linea de Comandos)](#uso-via-cli)
8. [Personalizacion de Mensajes (Anti-Spam)](#personalizacion-de-mensajes-anti-spam)
9. [Secuencias de Seguimiento (Follow-up)](#secuencias-de-seguimiento-follow-up)
10. [Acortador de Links](#acortador-de-links)
11. [API Reference](#api-reference)
12. [Buenas Practicas](#buenas-practicas)
13. [Solucion de Problemas](#solucion-de-problemas)
14. [Rotacion de Cuentas (Multi-Account)](#rotacion-de-cuentas-multi-account)

---

## Descripcion General

Instagram Outreach Tool es una herramienta de automatizacion para envio de mensajes directos (DMs) en Instagram, disenada para prospeccion en frio. Incluye:

- **Rate limiting inteligente** basado en la edad de la cuenta
- **Warmup automatico** para cuentas nuevas
- **Dashboard web** con interfaz visual
- **CLI** para ejecucion desde terminal
- **Integracion con Google Sheets/Drive** para listas de contactos
- **Sistema de campanas** con mensajes secuenciales
- **Tracking** de outreach y resultados

---

## Instalacion

### Requisitos

- Python 3.10+
- pip (gestor de paquetes de Python)

### Pasos

```bash
# 1. Clonar repositorio
git clone https://github.com/kmilo1978/igprospectfrio.git
cd igprospectfrio

# 2. Instalar dependencias
pip install flask instagrapi pandas gspread google-auth google-api-python-client python-dotenv

# 3. Configurar variables de entorno
cp .env.example .env
# Editar .env con tus credenciales
```

---

## Configuracion

### Archivo `.env`

```env
# Credenciales de Instagram (OBLIGATORIO)
INSTAGRAM_USERNAME=tu_usuario
INSTAGRAM_PASSWORD=tu_password

# Notificaciones (OPCIONAL)
WEBHOOK_URL=https://discord.com/api/webhooks/tu_webhook
NOTIFICATION_EMAIL=tu_email@ejemplo.com

# Rate Limiting Legacy (solo para CLI sin --tier)
DM_PER_HOUR=10
DM_PER_DAY=50
DELAY_BETWEEN_DMS=180

# Puerto del Dashboard
DASHBOARD_PORT=5000
```

### Google Sheets (Opcional)

Si quieres usar Google Sheets como fuente de contactos, consulta `GOOGLE_SHEETS_SETUP.md` para configurar las credenciales de servicio.

---

## Sistema de Tiers

El sistema clasifica tu cuenta de Instagram segun su edad y aplica limites de envio seguros automaticamente.

### Tabla de Tiers

| Tier | Edad de cuenta | DMs/dia | DMs/hora | Delay entre DMs | Calentamiento |
|------|---------------|---------|----------|-----------------|---------------|
| **Nueva** | < 1 mes | 10-15 | 3-5 | 5-10 min | 3-4 semanas |
| **En crecimiento** | 1-3 meses | 20-30 | 5-8 | 4-5 min | 2 semanas |
| **Establecida** | 3-6 meses | 30-40 | 8-10 | 3-4 min | 1 semana |
| **Muy establecida** | > 6 meses | 40-50 | 10-15 | 3 min | 3-5 dias |

### Como elegir tu tier

1. **Nueva**: Creaste la cuenta hace menos de 1 mes. Usa los limites mas conservadores.
2. **En crecimiento**: Tu cuenta tiene 1-3 meses. Ya tiene algo de historial.
3. **Establecida**: 3-6 meses de antiguedad. Cuenta consolidada.
4. **Muy establecida**: Mas de 6 meses. Maxima capacidad.

> **Importante**: Si no estas seguro, siempre elige el tier mas conservador. Es mejor enviar menos DMs que perder la cuenta.

---

## Warmup Scheduler

El warmup (calentamiento) es un proceso gradual que incrementa los limites de envio desde el minimo hasta el objetivo a lo largo del periodo de calentamiento.

### Como funciona

1. **Dia 1**: Se usan los limites minimos del tier (ej: 3 DMs/hora para cuenta nueva)
2. **Progreso lineal**: Cada dia se incrementan los limites proporcionalmente
3. **Dia final**: Se alcanzan los limites objetivo (punto medio del rango del tier)

### Ejemplo para cuenta "Nueva" (21 dias de warmup)

| Dia | DMs/hora | DMs/dia | Delay |
|-----|----------|---------|-------|
| 1 | 3 | 10 | 600s (10 min) |
| 7 | 3 | 11 | 500s (8.3 min) |
| 14 | 3 | 12 | 400s (6.6 min) |
| 21 | 4 | 12 | 300s (5 min) |

### Iniciar warmup via CLI

```bash
python send_bulk_from_csv.py contactos.csv mensaje.txt --tier nueva --start-warmup
```

### Iniciar warmup via API

```bash
curl -X POST http://localhost:8000/api/warmup/start \
  -H "Content-Type: application/json" \
  -d '{"username": "mi_usuario", "account_tier": "nueva"}'
```

### Ver estado del warmup

```bash
curl http://localhost:8000/api/warmup/status/mi_usuario
```

### Cancelar warmup

```bash
curl -X POST http://localhost:8000/api/warmup/cancel/mi_usuario
```

---

## Uso via Web Dashboard

### Iniciar el servidor

```bash
python app.py
```

El dashboard estara disponible en: **http://127.0.0.1:8000**

### Paginas disponibles

| URL | Descripcion |
|-----|-------------|
| `/dashboard` | Panel principal con estadisticas |
| `/outreach` | Envio masivo de DMs |
| `/campaigns` | Gestion de campanas |

### Flujo de uso (Outreach)

1. **Abrir** http://127.0.0.1:8000/outreach
2. **Ingresar credenciales** de Instagram
3. **Seleccionar fuente de contactos**:
   - Subir archivo CSV/Excel
   - URL de Google Sheets
   - Navegar Google Drive
4. **Seleccionar tier de cuenta** en el dropdown "Account Type"
   - Los limites se auto-ajustan al tier seleccionado
5. **Escribir mensaje** o seleccionar una campana existente
6. **Ajustar rate limits** si es necesario (los valores default son seguros)
7. **Click "Start Outreach Campaign"**
8. **Monitorear progreso** en el panel derecho (logs en tiempo real)

### Variables en mensajes

Puedes usar variables en los mensajes que se sustituyen automaticamente:

```
Hola %name%, vi tu perfil en Instagram y me encanto tu trabajo.
Te contacto porque %reason%.
```

Variables disponibles (dependen de las columnas en tu archivo):
- `%name%` - Nombre del contacto
- `%instagram%` - Username de Instagram
- Cualquier columna del CSV/Excel

---

## Uso via CLI

### Comando basico

```bash
python send_bulk_from_csv.py <archivo_csv> <archivo_mensaje> [opciones]
```

### Opciones disponibles

| Opcion | Descripcion |
|--------|-------------|
| `--tier`, `-t` | Tier de cuenta: `nueva`, `crecimiento`, `establecida`, `muy_establecida` |
| `--start-row`, `-s` | Fila desde la que empezar (default: 1) |
| `--dm-per-hour` | Override limite DMs por hora |
| `--dm-per-day` | Override limite DMs por dia |
| `--delay-min` | Override delay minimo (segundos) |
| `--delay-max` | Override delay maximo (segundos) |
| `--start-warmup` | Iniciar calentamiento automatico |

### Ejemplos

```bash
# Cuenta nueva con warmup automatico
python send_bulk_from_csv.py leads.csv mensaje.txt --tier nueva --start-warmup

# Cuenta establecida, empezar desde fila 50
python send_bulk_from_csv.py leads.csv mensaje.txt --tier establecida --start-row 50

# Con limites personalizados
python send_bulk_from_csv.py leads.csv mensaje.txt --tier crecimiento --dm-per-hour 6 --dm-per-day 25

# Sin tier (usa defaults del .env)
python send_bulk_from_csv.py leads.csv mensaje.txt
```

### Formato del archivo CSV

El archivo CSV debe tener al menos una columna llamada `instagram`:

```csv
name,instagram,company
Juan Perez,@juanperez,Empresa ABC
Maria Lopez,https://instagram.com/marialopez,Startup XYZ
Carlos Ruiz,carlos_ruiz,Freelancer
```

Formatos aceptados para la columna `instagram`:
- `@username`
- `username`
- `https://www.instagram.com/username`
- `https://instagram.com/username/`

### Formato del archivo de mensaje

Archivo de texto plano (`.txt`) con el contenido del mensaje:

```
Hola! Vi tu perfil y me parecio muy interesante tu trabajo.

Me gustaria hablar contigo sobre una oportunidad de colaboracion.

Te parece si coordinamos una llamada esta semana?
```

---

## API Reference

### Account Tiers

| Endpoint | Metodo | Descripcion |
|----------|--------|-------------|
| `/api/account_tiers` | GET | Listar todos los tiers |
| `/api/account_tiers/<tier_id>` | GET | Detalle de un tier |

### Warmup

| Endpoint | Metodo | Descripcion |
|----------|--------|-------------|
| `/api/warmup/start` | POST | Iniciar warmup |
| `/api/warmup/status/<username>` | GET | Estado del warmup |
| `/api/warmup/active` | GET | Listar warmups activos |
| `/api/warmup/cancel/<username>` | POST | Cancelar warmup |
| `/api/warmup/complete/<username>` | POST | Completar warmup antes |

### Campanas

| Endpoint | Metodo | Descripcion |
|----------|--------|-------------|
| `/api/campaigns` | GET | Listar campanas |
| `/api/campaigns` | POST | Crear campana |
| `/api/campaigns/<id>` | GET | Detalle de campana |

### Outreach

| Endpoint | Metodo | Descripcion |
|----------|--------|-------------|
| `/api/outreach/start` | POST | Iniciar envio masivo |
| `/api/outreach/status` | GET | Estado del envio actual |
| `/api/outreach/pause` | POST | Pausar envio |
| `/api/outreach/resume` | POST | Reanudar envio |
| `/api/outreach/stop` | POST | Detener envio |

### Ejemplo: Iniciar warmup

```bash
curl -X POST http://localhost:8000/api/warmup/start \
  -H "Content-Type: application/json" \
  -d '{
    "username": "mi_cuenta_ig",
    "account_tier": "nueva"
  }'
```

Respuesta:
```json
{
  "success": true,
  "warmup": {
    "username": "mi_cuenta_ig",
    "account_tier": "nueva",
    "total_days": 21,
    "start_date": "2026-08-21T22:00:00",
    "end_date": "2026-09-11T22:00:00",
    "current_limits": {
      "dm_per_hour": 3,
      "dm_per_day": 10,
      "delay_min": 600,
      "delay_max": 660
    }
  }
}
```

---

## Buenas Practicas

### Para evitar bloqueos de cuenta

1. **Siempre usa el tier correcto** para la edad de tu cuenta
2. **Activa el warmup** para cuentas nuevas o que llevan tiempo inactivas
3. **No envies mensajes identicos** a todos - usa variables para personalizar
4. **Varia los horarios** de envio (no envies solo en un bloque de horas)
5. **Manten actividad organica** en la cuenta (likes, stories, comentarios)
6. **Si recibes un warning de Instagram**, para inmediatamente y espera 24-48h

### Contenido del mensaje

- **Personaliza**: Usa `%name%` y otras variables
- **Se breve**: Mensajes de 2-3 oraciones funcionan mejor
- **No seas spam**: Ofrece valor real, no solo vendas
- **Incluye pregunta**: Invita a responder para generar conversacion
- **Evita links** en el primer mensaje (Instagram los penaliza)

### Frecuencia recomendada

| Dia de la semana | Mejor horario |
|------------------|---------------|
| Lunes-Viernes | 9:00-12:00 / 14:00-17:00 |
| Sabado | 10:00-13:00 |
| Domingo | Descanso (no enviar) |

### Senales de alerta (parar inmediatamente si)

- Instagram muestra "Action Blocked"
- Los DMs empiezan a fallar seguidos
- Recibes aviso de "Suspicious Activity"
- La cuenta pide verificacion telefonica

---

## Solucion de Problemas

### Error: "ModuleNotFoundError: No module named 'instagrapi'"

```bash
pip install instagrapi
```

### Error: "Login failed"

- Verifica usuario y password en `.env`
- Si tienes 2FA, ingresa el codigo en el campo correspondiente
- Espera 30 minutos si hubo intentos fallidos previos

### Error: "Rate limited" durante el envio

- El sistema se detiene automaticamente
- Espera al menos 24 horas antes de reintentar
- Considera bajar al tier inferior la proxima vez

### El warmup no progresa

- El warmup se actualiza cada vez que ejecutas el script
- Verifica el archivo `warmup_state.json` existe
- Usa `/api/warmup/status/<username>` para ver el estado actual

### CSV no se lee correctamente

- Asegurate de que el archivo tiene header con columna `instagram`
- Usa encoding UTF-8
- Formatos soportados: `.csv`, `.xlsx`, `.xls`

### El dashboard no arranca

```bash
# Verifica que todas las dependencias estan instaladas
pip install flask instagrapi pandas gspread google-auth google-api-python-client python-dotenv

# Ejecuta en modo debug para ver errores
python app.py
```

---

## Personalizacion de Mensajes (Anti-Spam)

El sistema de personalizacion asegura que cada mensaje enviado sea unico, evitando deteccion de spam por Instagram.

### Variables de CSV (%variable%)

Usa `%nombre_columna%` para insertar datos del CSV/Excel de cada contacto:

```
%greeting% %name% %emoji%

{Vi tu perfil|Me gustó tu contenido} y me pareció genial.
Trabajo en %company% y creo que podríamos colaborar.

%closing%
```

### Variables Built-in (automaticas)

No requieren columna en el CSV - se generan automaticamente:

| Variable | Descripcion | Ejemplo |
|----------|-------------|---------|
| `%date%` | Fecha actual | 21/08/2026 |
| `%day%` | Dia de la semana | Viernes |
| `%month%` | Mes actual | agosto |
| `%time%` | Hora actual | 14:30 |
| `%time_greeting%` | Saludo segun hora | Buenas tardes |
| `%greeting%` | Saludo casual aleatorio | Hola / Hey / Qué tal |
| `%greeting_formal%` | Saludo formal aleatorio | Buen día / Estimado |
| `%closing%` | Despedida aleatoria | Saludos / Un abrazo |
| `%emoji%` | Emoji amigable aleatorio | 👋 / 🚀 / ✨ |
| `%emoji_pro%` | Emoji profesional | 📈 / 🤝 / 💼 |
| `%connector%` | Conector de ideas | Por cierto / Además |
| `%intro_casual%` | Intro casual | Vi tu perfil y... |
| `%intro_professional%` | Intro profesional | He estado siguiendo su trabajo... |
| `%br%` | Salto de linea | \\n |
| `%link%` | URL (solo en paso 3+) | https://bit.ly/xxx |

### Spin Syntax (Anti-Spam)

Usa `{opcion1|opcion2|opcion3}` para que cada mensaje sea diferente:

```
{Hola|Hey|Qué tal} %name%,

{Vi tu perfil|Me gustó tu contenido|Estuve viendo tu trabajo} y {me pareció genial|me encantó|me llamó la atención}.

{¿Te gustaría saber más?|¿Qué opinas?|¿Hablamos?}
```

**Resultado**: Cada contacto recibe una combinacion diferente. Si tienes 3 spins con 3 opciones cada uno = 27 mensajes unicos posibles.

### Spins anidados

```
{Hola|Hey {amigo|crack|compa}}
```

Puede generar: "Hola", "Hey amigo", "Hey crack", "Hey compa"

### Score Anti-Spam

Verifica que tan unico sera tu mensaje:

```bash
curl -X POST http://localhost:8000/api/personalization/score \
  -H "Content-Type: application/json" \
  -d '{"message": "{Hola|Hey} %name%, {vi tu perfil|me gustó tu trabajo}..."}'
```

Respuesta:
```json
{
  "score": 75,
  "level": "Alto",
  "spin_groups": 2,
  "possible_combinations": 4,
  "recommendations": []
}
```

| Score | Nivel | Significado |
|-------|-------|-------------|
| 0-39 | Bajo | Muy repetitivo, riesgo de spam |
| 40-69 | Medio | Aceptable pero mejorable |
| 70-100 | Alto | Buena variacion, bajo riesgo |

### Preview de personalizacion

```bash
curl -X POST http://localhost:8000/api/personalization/preview \
  -H "Content-Type: application/json" \
  -d '{
    "message": "{Hola|Hey} %name%, {vi tu perfil|me gustó tu trabajo}",
    "contact_data": {"name": "María"}
  }'
```

Devuelve 3 variaciones diferentes del mensaje para que veas como queda.

---

## Secuencias de Seguimiento (Follow-up)

Las secuencias permiten enviar multiples mensajes a cada contacto con delays entre ellos. Ideal para seguimiento automatico.

### Reglas importantes

1. **URLs solo despues del mensaje 2** - Instagram penaliza links en primeros mensajes
2. **Maximo 10 pasos** por secuencia
3. **Se detiene automaticamente** si el contacto responde
4. **Delays configurables** entre cada paso (en horas)

### Crear una secuencia

```bash
curl -X POST http://localhost:8000/api/sequences \
  -H "Content-Type: application/json" \
  -d '{
    "name": "Prospeccion B2B",
    "description": "3 mensajes de seguimiento con link en el tercero",
    "url_after_step": 2,
    "default_url": "https://miempresa.com/oferta",
    "shorten_urls": true,
    "steps": [
      {
        "message_body": "%greeting% %name% %emoji%\n\n{Vi tu perfil|Me llamó la atención tu trabajo} y {me pareció interesante|me gustó mucho}.\n\nTrabajo en %industry% y creo que podríamos colaborar.\n\n{¿Te cuento más?|¿Te interesa?}",
        "delay_hours": 0,
        "step_type": "intro"
      },
      {
        "message_body": "%greeting% %name%\n\n{Quería hacer seguimiento|Te escribo de nuevo}. {Entiendo que estás ocupado/a|Sé que tienes mucho trabajo}.\n\n{Hemos ayudado a empresas similares|Trabajamos con negocios como el tuyo} a crecer.\n\n{¿Tienes 5 minutos?|¿Coordinamos una llamada?}",
        "delay_hours": 48,
        "step_type": "follow_up"
      },
      {
        "message_body": "%name%, {último mensaje|no quiero ser insistente} %emoji%\n\nTe dejo {un link con más info|los detalles}: %link%\n\n{Si te interesa, me avisas|Sin presión, ahí queda}.\n\n%closing%",
        "delay_hours": 72,
        "step_type": "offer",
        "url": "https://miempresa.com/oferta"
      }
    ]
  }'
```

### Usar plantillas pre-hechas

```bash
# Ver plantillas disponibles
curl http://localhost:8000/api/sequences/templates
```

Plantillas incluidas:
- **Prospección B2B** (3 pasos) - Para empresas
- **Colaboración Influencer** (4 pasos) - Para creadores
- **Venta de Servicio** (3 pasos) - Para freelancers

### Enrollar contactos en una secuencia

```bash
curl -X POST http://localhost:8000/api/sequences/SEQ_ID/enroll \
  -H "Content-Type: application/json" \
  -d '{
    "username": "contacto_ig",
    "contact_data": {
      "name": "Carlos",
      "company": "TechCo",
      "industry": "marketing digital"
    }
  }'
```

### Ver mensajes pendientes

```bash
curl http://localhost:8000/api/sequences/SEQ_ID/pending
```

### Ver progreso de la secuencia

```bash
curl http://localhost:8000/api/sequences/SEQ_ID/progress
```

Respuesta:
```json
{
  "total_enrolled": 50,
  "active": 35,
  "completed": 10,
  "replied": 5,
  "reply_rate": 10.0,
  "step_distribution": {"1": 20, "2": 10, "3": 5}
}
```

### Marcar que un contacto respondio

```bash
curl -X POST http://localhost:8000/api/sequences/SEQ_ID/contact/username/replied
```

Esto detiene automaticamente la secuencia para ese contacto.

### Flujo de una secuencia

```
Dia 0: Mensaje 1 (intro, sin link)
         ↓ espera 48h
Dia 2: Mensaje 2 (follow-up, sin link)
         ↓ espera 72h
Dia 5: Mensaje 3 (oferta + link acortado)
         ↓
       FIN (o se detiene antes si responde)
```

---

## Acortador de Links

El sistema permite acortar URLs automaticamente para que los mensajes se vean mas limpios y trackear clicks.

### Servicios soportados

| Servicio | API Key | Ventaja |
|----------|---------|---------|
| **TinyURL** | No necesita | Gratis, sin limites, funciona de inmediato |
| **Bitly** | Si (gratis) | Dominios custom, analytics de clicks |
| **Custom** | Tu dominio | Control total, tu propia marca |

### Configuracion en `.env`

```env
# TinyURL (default, sin config)
SHORTENER_SERVICE=tinyurl

# O Bitly (necesita API key)
SHORTENER_SERVICE=bitly
BITLY_API_KEY=tu_api_key_aqui

# O dominio propio
SHORTENER_SERVICE=custom
CUSTOM_SHORT_DOMAIN=https://tudominio.com/r/
```

### Acortar un link via API

```bash
curl -X POST http://localhost:8000/api/links/shorten \
  -H "Content-Type: application/json" \
  -d '{
    "url": "https://miempresa.com/landing-page-larga?ref=123",
    "campaign_name": "cold_outreach",
    "add_tracking": true
  }'
```

Respuesta:
```json
{
  "success": true,
  "original_url": "https://miempresa.com/landing-page-larga?ref=123",
  "shortened_url": "https://tinyurl.com/abc123",
  "service": "tinyurl"
}
```

### Tracking UTM automatico

Cada link enviado incluye parametros UTM para Google Analytics:

```
https://miempresa.com/oferta?utm_source=instagram&utm_medium=dm&utm_campaign=cold_outreach&utm_content=usuario_destino
```

Asi sabes exactamente que contacto hizo click y de que campana vino.

### Usar %link% en mensajes

En tus secuencias, usa `%link%` donde quieras insertar la URL:

```
Mira los detalles aqui: %link%
```

El sistema automaticamente:
1. Toma la URL configurada en el paso de la secuencia
2. Agrega parametros UTM con el nombre del contacto
3. Acorta el link con el servicio configurado
4. Inserta el link acortado en el mensaje

> **Importante**: `%link%` solo funciona en pasos posteriores al paso 2 (configurable con `url_after_step`). En los primeros mensajes se ignora para proteger tu cuenta.

### Preview de link

```bash
curl -X POST http://localhost:8000/api/links/preview \
  -H "Content-Type: application/json" \
  -d '{
    "url": "https://miempresa.com/oferta",
    "campaign_name": "b2b_outreach",
    "contact_username": "juan_perez",
    "shorten": true
  }'
```

---

## Estructura del Proyecto

```
igprospectfrio/
├── app.py                    # Servidor web Flask (dashboard)
├── account_tiers.py          # Definicion de tiers y rate limits
├── account_pool.py           # Pool de cuentas y rotacion
├── warmup_scheduler.py       # Sistema de calentamiento automatico
├── send_bulk_from_csv.py     # CLI para envio masivo
├── instagram_client.py       # Cliente de Instagram (instagrapi)
├── campaign_manager.py       # Gestion de campanas
├── campaign_tracking.py      # Tracking de resultados
├── variable_substitution.py  # Personalizacion + spin syntax anti-spam
├── sequence_manager.py       # Secuencias de seguimiento multi-paso
├── link_shortener.py         # Acortador de links + UTM tracking
├── database.py               # Base de datos local
├── google_drive_client.py    # Cliente de Google Drive
├── templates/                # HTML del dashboard
│   ├── dashboard.html
│   ├── outreach.html
│   ├── campaigns.html
│   └── campaign_editor.html
├── campaigns/                # Plantillas de campanas
│   ├── example_b2b_outreach.json
│   ├── example_event_invitation.json
│   └── example_influencer_collab.json
├── sequences/                # Secuencias de seguimiento (generado)
├── warmup_state.json         # Estado del warmup (runtime)
├── sequence_state.json       # Estado de secuencias por contacto (runtime)
├── account_pool.json         # Pool de cuentas (contiene credenciales, runtime)
├── link_cache.json           # Cache de links acortados (runtime)
├── .env                      # Variables de entorno (no se sube a git)
├── .env.example              # Ejemplo de configuracion
└── README.md                 # Documentacion general
```

---

## Contacto y Soporte

- **Repositorio**: https://github.com/kmilo1978/igprospectfrio
- **Issues**: https://github.com/kmilo1978/igprospectfrio/issues

---

## Rotacion de Cuentas (Multi-Account)

El sistema permite usar multiples cuentas de Instagram en rotacion para maximizar el volumen de outreach sin exceder los limites de ninguna cuenta individual.

### Como funciona

1. Registras varias cuentas en el "pool" (cada una con su tier)
2. El sistema envia DMs desde la primera cuenta disponible
3. Cuando una cuenta alcanza su limite horario/diario, rota a la siguiente
4. Si Instagram rate-limita una cuenta, se pone en cooldown automatico
5. Continua enviando desde las cuentas restantes

### Agregar cuentas al pool

#### Via API (Dashboard corriendo)

```bash
# Agregar cuenta nueva
curl -X POST http://localhost:8000/api/pool/add \
  -H "Content-Type: application/json" \
  -d '{
    "username": "cuenta1",
    "password": "pass123",
    "account_tier": "nueva",
    "notes": "Cuenta para pruebas"
  }'

# Agregar cuenta establecida
curl -X POST http://localhost:8000/api/pool/add \
  -H "Content-Type: application/json" \
  -d '{
    "username": "cuenta2",
    "password": "pass456",
    "account_tier": "establecida",
    "notes": "Cuenta principal"
  }'

# Agregar cuenta muy establecida
curl -X POST http://localhost:8000/api/pool/add \
  -H "Content-Type: application/json" \
  -d '{
    "username": "cuenta3",
    "password": "pass789",
    "account_tier": "muy_establecida",
    "notes": "Cuenta antigua"
  }'
```

### Enviar DMs con rotacion (CLI)

```bash
python send_bulk_from_csv.py leads.csv mensaje.txt --rotate-accounts
```

Tambien puedes combinar con `--start-row`:

```bash
python send_bulk_from_csv.py leads.csv mensaje.txt --rotate-accounts --start-row 50
```

### Ver estado del pool

```bash
curl http://localhost:8000/api/pool/status
```

Respuesta ejemplo:
```json
{
  "success": true,
  "pool": {
    "total_accounts": 3,
    "active_accounts": 3,
    "available_now": 2,
    "in_cooldown": 1,
    "at_daily_limit": 0,
    "at_hourly_limit": 1,
    "total_dm_today": 45,
    "capacity": {
      "remaining_today": 85,
      "remaining_this_hour": 18
    },
    "accounts": [
      {
        "username": "cuenta1",
        "account_tier": "nueva",
        "is_active": true,
        "dm_sent_today": 10,
        "dm_sent_this_hour": 3,
        "max_dm_hour": 4,
        "max_dm_day": 12,
        "is_available": true,
        "in_cooldown": false,
        "at_hourly_limit": false,
        "at_daily_limit": false
      }
    ]
  }
}
```

### Gestion de cuentas del pool

| Accion | Comando |
|--------|---------|
| Listar cuentas | `curl http://localhost:8000/api/pool/accounts` |
| Ver estado completo | `curl http://localhost:8000/api/pool/status` |
| Ver capacidad restante | `curl http://localhost:8000/api/pool/capacity` |
| Ver siguiente disponible | `curl http://localhost:8000/api/pool/next` |
| Deshabilitar cuenta | `curl -X POST http://localhost:8000/api/pool/disable/cuenta1` |
| Habilitar cuenta | `curl -X POST http://localhost:8000/api/pool/enable/cuenta1` |
| Poner en cooldown | `curl -X POST http://localhost:8000/api/pool/cooldown/cuenta1 -H "Content-Type: application/json" -d '{"hours": 2, "reason": "Descanso manual"}'` |
| Eliminar cuenta | `curl -X DELETE http://localhost:8000/api/pool/remove/cuenta1` |

### Ejemplo de rotacion en accion

```
[*] Account Pool: 3 accounts, 3 available
[*] Pool capacity: 95 DMs remaining today, 25/hr
[*] Logging in as cuenta1 (tier: nueva)...
[1/100] [cuenta1] Juan (@juanperez)... [+] Sent
[2/100] [cuenta1] Maria (@marialopez)... [+] Sent
[3/100] [cuenta1] Carlos (@carlosr)... [+] Sent
[*] Rotating: cuenta1 -> cuenta2
[*] Logging in as cuenta2 (tier: establecida)...
[4/100] [cuenta2] Laura (@laurag)... [+] Sent
...
[15/100] [cuenta2] Pedro (@pedrox)... [!] Rate limited
[*] Account cuenta2 in cooldown for 1h
[*] Rotating: cuenta2 -> cuenta3
[*] Logging in as cuenta3 (tier: muy_establecida)...
[16/100] [cuenta3] Ana (@anita)... [+] Sent
```

### Capacidad total con rotacion

| Pool ejemplo | DMs/dia total | DMs/hora total |
|--------------|---------------|----------------|
| 1 cuenta nueva | 10-15 | 3-5 |
| 1 nueva + 1 crecimiento | 30-45 | 8-13 |
| 1 nueva + 1 establecida + 1 muy establecida | 80-105 | 21-30 |
| 3 cuentas establecidas | 90-120 | 24-30 |
| 5 cuentas muy establecidas | 200-250 | 50-75 |

### Seguridad del pool

- El archivo `account_pool.json` contiene credenciales y **nunca se sube a git**
- Esta incluido en `.gitignore` automaticamente
- Las API no exponen passwords en las respuestas
- Si usas el dashboard en red publica, protege con autenticacion

### Recomendaciones para rotacion

1. **Usa cuentas del mismo nicho** - Que todas tengan perfil coherente con tu oferta
2. **Varia los mensajes** - No uses el mismo mensaje exacto desde todas las cuentas
3. **No abuses** - Aunque puedas enviar 200+/dia con pool, se prudente
4. **IPs diferentes** - Idealmente cada cuenta desde IP diferente (proxies)
5. **Perfiles completos** - Todas las cuentas deben tener foto, bio, posts
6. **Actividad organica** - Mantiene actividad natural en todas las cuentas del pool

---

*Ultima actualizacion: Agosto 2026*
