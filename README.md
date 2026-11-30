<div align="center">

# 🌎 GeoRed Perú

### Simulador académico de alerta sísmica temprana

Diseño de una red de sensores y cálculo de la ruta óptima de alerta con estructuras de datos propias.

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.115-009688?logo=fastapi&logoColor=white)
![Supabase](https://img.shields.io/badge/Supabase-PostgreSQL-3ECF8E?logo=supabase&logoColor=white)
![scikit-learn](https://img.shields.io/badge/scikit--learn-MLP-F7931E?logo=scikitlearn&logoColor=white)
![Tests](https://img.shields.io/badge/pruebas-89%20OK-brightgreen)

**[🚀 Ver demo en línea](https://geored-peru.onrender.com)**

</div>

> ⚠️ **Proyecto académico con datos simulados.** No es un sistema oficial de alerta sísmica y no debe usarse para decisiones de seguridad.

---

## 📌 Descripción

GeoRed Perú modela sensores sísmicos como un grafo. El sistema construye la red base de menor costo, añade enlaces de respaldo y, ante un sismo simulado, determina qué sensor lo detecta y por qué ruta viaja la alerta hasta la sede.

## ✨ Funcionalidades

| Pantalla | Qué permite |
|---|---|
| 🔐 **Acceso** | Crear cuenta e iniciar sesión |
| ⚙️ **Configuración** | Gestionar sensores y cargar nodos o datos de entrenamiento por CSV |
| 🧠 **Selección de modelo** | Elegir el modelo de costo y visualizar la topología de la red |
| 📡 **Simulación** | Simular un sismo (magnitud, profundidad y epicentro), ver las ondas y la ruta de la alerta, y descargar el reporte en PDF o CSV |

## 🧱 Estructuras de datos propias

| Estructura | Archivo | Uso |
|---|---|---|
| Grafo (listas de adyacencia) | `grafo.py` | Sensores y enlaces no dirigidos |
| Tabla hash (encadenamiento, redimensionable) | `tabla_hash.py` | Búsqueda de sensores, adyacencias, visitados y distancias |
| Lista enlazada | `lista_enlazada.py` | Vértices, aristas y cubetas de la tabla hash |
| Cola de prioridad (heap binario mínimo) | `cola_prioridad.py` | Kruskal, Dijkstra y selección de respaldos |
| Union-Find | `union_find.py` | Detección de ciclos en Kruskal, con compresión de caminos y unión por rango |
| Cola (FIFO) | `cola.py` | Recorrido BFS |
| Pila (LIFO) | `pila.py` | Reconstrucción de la ruta de Dijkstra |

## ⚙️ Algoritmos y modelos

| Algoritmo | Archivo | Uso |
|---|---|---|
| Kruskal | `kruskal.py` | Red base de costo mínimo |
| Dijkstra | `dijkstra.py` | Ruta de alerta de menor costo |
| BFS | `recorridos.py` | Saltos entre sensores |
| DFS | `verificador.py` | Verificar que la red sea conexa y el árbol no tenga ciclos |
| Selección de respaldos | `respaldos.py` | Hasta 8 enlaces (por defecto), entre sensores a 3 o más saltos y máximo 2 por sensor |
| Autómata de estados | `automata_sensor.py` | Reposo, Vigilancia y Alerta |
| Haversine y fórmula lineal | `costos.py` | Distancia entre sensores y costo de respaldo |
| MLP (capas 32 y 16, semilla 42) | `modelo_mlp.py` | Estimación del costo de enlaces; si falla, se usa la fórmula lineal |

### Umbrales de alerta por suelo

| Tipo | Suelo | Magnitud mínima |
|---|---|---|
| 1 | Roca | 5.5 |
| 2 | Arena | 4.5 |
| 3 | Arcilla | 4.0 |

## 🏗️ Arquitectura

```text
Navegador (HTML + JavaScript)
          │  /api
          ▼
   FastAPI (api/)  ──►  Núcleo en Python (codigo_fuente/)
          │
          ▼
  Supabase (PostgreSQL)
```

FastAPI sirve tanto las páginas web como la API, en un solo servicio.

## 📁 Estructura del proyecto

```text
├── api/              # Backend FastAPI
├── web/              # Páginas del sistema
├── codigo_fuente/    # Estructuras de datos y algoritmos
├── datos/            # Sensores, datos de entrenamiento y modelo MLP
├── esquema/          # Script SQL para Supabase
├── pruebas/          # Pruebas unitarias
└── requirements.txt
```

## 🚀 Instalación local

**Requisitos:** Python 3.12 y un proyecto en Supabase.

**1. Clonar e instalar** (Windows PowerShell, dentro de la carpeta del proyecto):

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

**2. Crear la base de datos:** en el *SQL Editor* de Supabase, ejecutar `esquema/supabase.sql`.

**3. Configurar variables:**

```powershell
copy .env.example .env
```

| Variable | Descripción |
|---|---|
| `DATABASE_URL` | Cadena de conexión del *Session pooler* de Supabase |
| `SECRETO` | Frase larga y privada para firmar las sesiones |

> 🔒 Nunca subas el archivo `.env` al repositorio.

**4. Ejecutar:**

```powershell
uvicorn api.main:app --reload
```

Abrir `http://127.0.0.1:8000`.

## 🧭 Guía de uso

1. Crea una cuenta con un correo `@gmail.com` o `@unmsm.edu.pe`.
2. Revisa los 27 sensores precargados.
3. Selecciona el modelo y observa la red generada.
4. Ejecuta una simulación (se recomienda magnitud 6 o mayor).

## 📄 Datos y límites

| Elemento | Detalle |
|---|---|
| Sensores base | `datos/sensores_sismicos_peru.csv` (27 nodos) |
| Entrenamiento | `datos/entrenamiento_enlaces.csv` (5000 filas) |
| Columnas de entrenamiento | `Distancia_km`, `Dif_Altitud_m`, `Interferencia_Prom`, `Costo` |
| Columnas de sensores (separador `;`) | `ID_Sensor`, `Ciudad`, `Latitud`, `Longitud`, `Altitud`, `Interferencia_RF`, `Tipo_Suelo` |
| Sensores por red | De 5 a 40 |
| CSV de sensores | Máximo 200 KB |
| CSV de entrenamiento | Máximo 2 MB y al menos 50 filas válidas |

## 🔌 API

| Método | Ruta | Función |
|---|---|---|
| POST | `/api/auth/registro` | Crear cuenta |
| POST | `/api/auth/login` | Iniciar sesión |
| GET | `/api/red/estado` | Sensores y métricas de la red |
| POST | `/api/red/sensores` | Crear sensor |
| PUT, DELETE | `/api/red/sensores/{sid}` | Editar o eliminar sensor |
| POST | `/api/red/restablecer` | Restaurar los sensores estándar |
| POST | `/api/red/cargar-nodos` | Cargar sensores por CSV |
| POST | `/api/red/cargar-entrenamiento` | Entrenar el MLP con un CSV |
| POST | `/api/red/seleccionar-modelo` | Elegir el modelo y obtener la topología |
| POST | `/api/simulacion/ejecutar` | Simular un sismo |
| GET | `/api/simulaciones` | Últimas 20 simulaciones |
| GET | `/api/salud` | Estado del servicio |

Salvo el registro, el inicio de sesión y `/api/salud`, las rutas requieren un token (`Authorization: Bearer`), válido por 7 días.

## 🌊 Modelo de simulación

- Velocidades: onda P 7.0 km/s, onda S 4.0 km/s y onda superficial 2.75 km/s.
- Detecta el evento el primer sensor alcanzado por la onda P cuya magnitud supere el umbral de su suelo.
- El reporte viaja hasta la sede por la ruta de Dijkstra sobre la red operativa (árbol más respaldos).
- La alerta se difunde a los demás sensores por el árbol de Kruskal.

## 🔒 Seguridad

- Contraseñas de 6 a 100 caracteres, guardadas con PBKDF2-SHA256 y sal.
- Sesiones firmadas con HMAC usando `SECRETO`.
- RLS activado en las tablas de Supabase.

## 💻 Versión de consola

El núcleo también se puede usar sin la web ni la base de datos:

```powershell
python codigo_fuente/main.py
```

## 🧪 Pruebas

```powershell
$env:PYTHONPATH=".;codigo_fuente"
python -m unittest discover -s pruebas
```

Resultado esperado: **89 pruebas, OK**.

## ☁️ Despliegue en Render

| Campo | Valor |
|---|---|
| Build Command | `pip install -r requirements.txt` |
| Start Command | `uvicorn api.main:app --host 0.0.0.0 --port $PORT` |
| Variables | `PYTHON_VERSION=3.12.10`, `DATABASE_URL`, `SECRETO` |

> En el plan gratuito, el servicio se suspende tras 15 minutos sin tráfico y tarda cerca de un minuto en reactivarse.

## ⚠️ Limitaciones conocidas

- Si la magnitud es baja y ningún sensor detecta el evento, la pantalla muestra un mensaje de error genérico.
- Algunos errores de registro aparecen como "Credenciales inválidas".

## 👥 Equipo — Grupo 4

- Jose Carlos Tamayo Lachuma
- Maria Valeria Soca Orue
- Favian Geremy Torrealva Lopez
- Fabian Fabrizio Fernandez Vaca
- Marlon Morales Japa

**Curso:** Estructura de Datos I · **Docente:** Gustavo Arredondo  
**Universidad Nacional Mayor de San Marcos** — Facultad de Ingeniería de Sistemas e Informática

