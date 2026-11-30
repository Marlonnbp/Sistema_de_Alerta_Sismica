import os, re, io, csv, hmac, json, time, base64, hashlib, secrets
from fastapi import FastAPI, Depends, HTTPException, Header, UploadFile, File, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from . import bd, servicio

CLAVE = os.environ.get("SECRETO", "cambia-esto-en-.env").encode()
CORREO = re.compile(r"^[a-z0-9._%+-]+@(gmail\.com|unmsm\.edu\.pe)$")
MIN_S, MAX_S = 5, 40
LIM = dict(lat=(-18.4, -0.03), lon=(-81.4, -68.6), alt=(0, 6800))
app = FastAPI(title="GeoRed Perú - SASPe")
bd.crear_tablas()


# El frontend lee el campo "mensaje" de los errores
@app.exception_handler(HTTPException)
async def _http(_, e):
    return JSONResponse({"mensaje": str(e.detail), "detail": e.detail}, status_code=e.status_code)

@app.exception_handler(RequestValidationError)
async def _val(_, e):
    m = " · ".join(f"{x['loc'][-1]}: {x['msg']}" for x in e.errors())
    return JSONResponse({"mensaje": m}, status_code=422)


# ---------- auth ----------
def _hash(clave, sal=None):
    sal = sal or secrets.token_hex(8)
    return sal + "$" + hashlib.pbkdf2_hmac("sha256", clave.encode(), sal.encode(), 120_000).hex()

def _ok(clave, guardado):
    return hmac.compare_digest(_hash(clave, guardado.split("$")[0]), guardado)

def _token(uid):
    c = base64.urlsafe_b64encode(json.dumps({"u": uid, "e": int(time.time()) + 86400 * 7}).encode()).decode()
    return c + "." + hmac.new(CLAVE, c.encode(), "sha256").hexdigest()

def db():
    s = bd.Sesion()
    try:
        yield s
    finally:
        s.close()

def usuario(authorization: str = Header(None), s=Depends(db)):
    try:
        c, f = (authorization or "").replace("Bearer ", "").split(".")
        if not hmac.compare_digest(f, hmac.new(CLAVE, c.encode(), "sha256").hexdigest()):
            raise ValueError
        d = json.loads(base64.urlsafe_b64decode(c))
        u = s.get(bd.Usuario, d["u"])
        if d["e"] < time.time() or u is None:
            raise ValueError
        return u
    except Exception:
        raise HTTPException(401, "Sesión inválida o vencida")

class Cred(BaseModel):
    email: str
    password: str = Field(min_length=6, max_length=100)

def _resp_auth(u):
    nombre = re.sub(r"[._-]+", " ", u.email.split("@")[0]).title()
    return {"token": _token(u.id), "usuario": {"nombre": nombre, "email": u.email, "rol": "Usuario"}}

@app.post("/api/auth/registro")
def registro(c: Cred, s=Depends(db)):
    email = c.email.strip().lower()
    if not CORREO.match(email):
        raise HTTPException(400, "Solo se aceptan correos @gmail.com o @unmsm.edu.pe")
    if s.query(bd.Usuario).filter_by(email=email).first():
        raise HTTPException(400, "Ese correo ya está registrado")
    u = bd.Usuario(email=email, clave=_hash(c.password))
    s.add(u); s.flush()
    bd.reemplazar_sensores(s, u.id, bd.sensores_estandar())
    s.commit()
    return _resp_auth(u)

@app.post("/api/auth/login")
def login(c: Cred, s=Depends(db)):
    u = s.query(bd.Usuario).filter_by(email=c.email.strip().lower()).first()
    if not u or not _ok(c.password, u.clave):
        raise HTTPException(401, "Credenciales inválidas")
    return _resp_auth(u)


# ---------- sensores ----------
class SensorIn(BaseModel):
    id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,12}$")
    ciudad: str = Field(min_length=1, max_length=40)
    latitud: float = Field(ge=LIM["lat"][0], le=LIM["lat"][1])
    longitud: float = Field(ge=LIM["lon"][0], le=LIM["lon"][1])
    altitud: float = Field(ge=0, le=6800)
    tipo_suelo: int = Field(ge=1, le=3)
    nivel_interferencia: int = Field(ge=1, le=10)

def _interno(x):
    return dict(id=x.sid, ciudad=x.ciudad, lat=x.lat, lon=x.lon, alt=x.alt, rf=x.rf, suelo=x.suelo)

def _lista(s, u):
    return [_interno(x) for x in s.query(bd.Sensor).filter_by(usuario_id=u.id).order_by(bd.Sensor.sid)]

def _fuera(d):
    return {"id": d["id"], "ciudad": d["ciudad"], "latitud": d["lat"], "longitud": d["lon"],
            "altitud": d["alt"], "tipo_suelo": d["suelo"], "nivel_interferencia": d["rf"], "extra": {}}

def _fila(d):
    return dict(sid=d.id, ciudad=d.ciudad, lat=d.latitud, lon=d.longitud, alt=d.altitud,
                rf=d.nivel_interferencia, suelo=d.tipo_suelo)

def _respuesta(s, u):
    lista = _lista(s, u)
    return {"sensores": [_fuera(x) for x in lista], "red": servicio.metricas_red(lista, u.R)}

@app.get("/api/red/estado")
def estado(u=Depends(usuario), s=Depends(db)):
    r = _respuesta(s, u)
    r["modelo"] = {"mlpDisponible": True, "entrenadoEn": None,
                   "muestras": 0 if not u.entrenamiento else max(0, u.entrenamiento.count("\n"))}
    r["id_sede_central"] = "S01"
    return r

@app.post("/api/red/sensores")
def crear(d: SensorIn, u=Depends(usuario), s=Depends(db)):
    ex = s.query(bd.Sensor).filter_by(usuario_id=u.id).all()
    if len(ex) >= MAX_S:
        raise HTTPException(400, f"Máximo {MAX_S} sensores por red")
    if any(x.sid.upper() == d.id.upper() for x in ex):
        raise HTTPException(400, "Ya existe un sensor con ese ID")
    s.add(bd.Sensor(usuario_id=u.id, **_fila(d)))
    s.commit()
    return {"sensor": d.model_dump(), **_respuesta(s, u)}

@app.put("/api/red/sensores/{sid}")
def editar(sid: str, d: SensorIn, u=Depends(usuario), s=Depends(db)):
    x = s.query(bd.Sensor).filter_by(usuario_id=u.id, sid=sid).first()
    if not x:
        raise HTTPException(404, "El sensor no existe")
    for k, v in _fila(d).items():
        if k != "sid":
            setattr(x, k, v)
    s.commit()
    return {"sensor": d.model_dump(), **_respuesta(s, u)}

@app.delete("/api/red/sensores/{sid}")
def borrar(sid: str, u=Depends(usuario), s=Depends(db)):
    if s.query(bd.Sensor).filter_by(usuario_id=u.id).count() <= MIN_S:
        raise HTTPException(400, f"La red necesita al menos {MIN_S} sensores")
    s.query(bd.Sensor).filter_by(usuario_id=u.id, sid=sid).delete()
    s.commit()
    return _respuesta(s, u)

@app.post("/api/red/restablecer")
def restablecer(u=Depends(usuario), s=Depends(db)):
    bd.reemplazar_sensores(s, u.id, bd.sensores_estandar())
    s.commit()
    return _respuesta(s, u)


# ---------- CSV de nodos y de entrenamiento ----------
ALIAS = {"id": ["id", "id_sensor", "sensor"], "latitud": ["latitud", "lat"], "longitud": ["longitud", "lon", "lng"],
         "altitud": ["altitud", "alt", "altura"], "ciudad": ["ciudad", "city"],
         "tipo_suelo": ["tipo_suelo", "suelo"], "nivel_interferencia": ["nivel_interferencia", "interferencia", "interferencia_rf"]}

async def _texto(archivo: UploadFile, tope):
    raw = await archivo.read(tope + 1)
    if len(raw) > tope:
        raise HTTPException(400, f"El archivo supera el límite de {tope // 1024} KB")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise HTTPException(400, "El archivo debe estar en UTF-8")

@app.post("/api/red/cargar-nodos")
async def cargar_nodos(csv_nodos: UploadFile = File(...), u=Depends(usuario), s=Depends(db)):
    texto = await _texto(csv_nodos, 200 * 1024)
    lineas = texto.splitlines()
    if len(lineas) < 2:
        raise HTTPException(400, "El CSV no tiene filas")
    delim = ";" if lineas[0].count(";") >= lineas[0].count(",") else ","
    lector = csv.DictReader(io.StringIO(texto), delimiter=delim)
    norm = {(h or "").strip().lower(): h for h in (lector.fieldnames or [])}
    col = {k: next((norm[a] for a in al if a in norm), None) for k, al in ALIAS.items()}
    falta = [k for k, v in col.items() if v is None]
    if falta:
        raise HTTPException(400, "Faltan columnas obligatorias: " + ", ".join(falta))
    ok, ids = [], set()
    for f in lector:
        try:
            d = SensorIn(id=f[col["id"]].strip(), ciudad=f[col["ciudad"]].strip(),
                         latitud=float(f[col["latitud"]]), longitud=float(f[col["longitud"]]),
                         altitud=float(f[col["altitud"]]), tipo_suelo=int(f[col["tipo_suelo"]]),
                         nivel_interferencia=int(f[col["nivel_interferencia"]]))
        except Exception:
            continue
        if d.id.upper() in ids:
            continue
        ids.add(d.id.upper()); ok.append(_fila(d))
    if len(ok) < MIN_S:
        raise HTTPException(400, f"Se necesitan al menos {MIN_S} nodos válidos (hay {len(ok)})")
    if len(ok) > MAX_S:
        raise HTTPException(400, f"Máximo {MAX_S} sensores por red (el archivo trae {len(ok)})")
    bd.reemplazar_sensores(s, u.id, ok)
    s.commit()
    return _respuesta(s, u)

@app.post("/api/red/cargar-entrenamiento")
async def cargar_entrenamiento(csv_entrenamiento: UploadFile = File(...), u=Depends(usuario), s=Depends(db)):
    texto = await _texto(csv_entrenamiento, 2 * 1024 * 1024)
    try:
        n = servicio.entrenar_usuario(u.id, texto)
    except ValueError as e:
        raise HTTPException(400, str(e))
    u.entrenamiento = texto
    s.commit()
    return {"modelo": {"mlpDisponible": True, "entrenadoEn": time.strftime("%Y-%m-%dT%H:%M:%S"), "muestras": n}}


# ---------- topología y simulación ----------
class SelModelo(BaseModel):
    usar_mlp: bool

@app.post("/api/red/seleccionar-modelo")
def seleccionar(d: SelModelo, u=Depends(usuario), s=Depends(db)):
    pred, tag, fb, motivo = servicio.elegir_modelo(u.id, u.entrenamiento, d.usar_mlp)
    u.modelo = "mlp" if d.usar_mlp else "lineal"
    s.commit()
    return servicio.topologia(_lista(s, u), pred, tag, fb, motivo, u.R)

class Epi(BaseModel):
    latitud: float
    longitud: float

class Sim(BaseModel):
    epicentro: Epi
    magnitud: float = Field(ge=1, le=9.5)
    profundidad_km: float = Field(ge=0, le=700)
    id_sede_central: str

@app.post("/api/simulacion/ejecutar")
def ejecutar(d: Sim, u=Depends(usuario), s=Depends(db)):
    pred, tag, _, _ = servicio.elegir_modelo(u.id, u.entrenamiento, u.modelo == "mlp")
    try:
        ev, rep = servicio.simular(_lista(s, u), pred, tag, u.R, d.id_sede_central, d.magnitud,
                                   d.profundidad_km, d.epicentro.latitud, d.epicentro.longitud)
    except ValueError as e:
        raise HTTPException(400, str(e))
    hist = s.query(bd.Simulacion).filter_by(usuario_id=u.id).order_by(bd.Simulacion.id).all()
    for viejo in hist[: max(0, len(hist) - 19)]:
        s.delete(viejo)
    s.add(bd.Simulacion(usuario_id=u.id, datos=json.dumps(rep)))
    s.commit()
    return {"eventos": ev}

@app.get("/api/simulaciones")
def historial(u=Depends(usuario), s=Depends(db)):
    q = s.query(bd.Simulacion).filter_by(usuario_id=u.id).order_by(bd.Simulacion.id.desc()).limit(20)
    return [json.loads(x.datos) for x in q]

@app.get("/api/salud")
def salud():
    return {"ok": True}


WEB = os.path.join(bd.RAIZ, "web")

@app.get("/")
def inicio():
    return RedirectResponse("/login.html")

app.mount("/", StaticFiles(directory=WEB), name="web")
