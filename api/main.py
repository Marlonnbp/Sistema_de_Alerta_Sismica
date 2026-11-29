import os, re, hmac, json, time, base64, hashlib, secrets
from fastapi import FastAPI, Depends, HTTPException, Header
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from . import bd, servicio

CLAVE = os.environ.get("SECRETO", "cambia-esto-en-.env").encode()
CORREO = re.compile(r"^[a-z0-9._%+-]+@(gmail\.com|unmsm\.edu\.pe)$")
MIN_S, MAX_S = 5, 40
app = FastAPI(title="GeoRed Perú - SASPe")
bd.crear_tablas()


# ---------- auth (hash + token firmado, sin dependencias extra) ----------
def _hash(clave, sal=None):
    sal = sal or secrets.token_hex(8)
    return sal + "$" + hashlib.pbkdf2_hmac("sha256", clave.encode(), sal.encode(), 120_000).hex()

def _ok(clave, guardado):
    return hmac.compare_digest(_hash(clave, guardado.split("$")[0]), guardado)

def _token(uid):
    cuerpo = base64.urlsafe_b64encode(json.dumps({"u": uid, "e": int(time.time()) + 86400 * 7}).encode()).decode()
    return cuerpo + "." + hmac.new(CLAVE, cuerpo.encode(), "sha256").hexdigest()

def db():
    s = bd.Sesion()
    try:
        yield s
    finally:
        s.close()

def usuario(authorization: str = Header(None), s=Depends(db)):
    try:
        cuerpo, firma = (authorization or "").replace("Bearer ", "").split(".")
        if not hmac.compare_digest(firma, hmac.new(CLAVE, cuerpo.encode(), "sha256").hexdigest()):
            raise ValueError
        d = json.loads(base64.urlsafe_b64decode(cuerpo))
        if d["e"] < time.time():
            raise ValueError
        u = s.get(bd.Usuario, d["u"])
        if u is None:
            raise ValueError
        return u
    except Exception:
        raise HTTPException(401, "Sesión inválida o vencida")


class Cred(BaseModel):
    email: str
    clave: str = Field(min_length=6, max_length=100)

@app.post("/api/registro")
def registro(c: Cred, s=Depends(db)):
    email = c.email.strip().lower()
    if not CORREO.match(email):
        raise HTTPException(400, "Solo se aceptan correos @gmail.com o @unmsm.edu.pe")
    if s.query(bd.Usuario).filter_by(email=email).first():
        raise HTTPException(400, "Ese correo ya está registrado")
    u = bd.Usuario(email=email, clave=_hash(c.clave))
    s.add(u); s.flush()
    bd.copiar_estandar(s, u.id)
    s.commit()
    return {"token": _token(u.id), "email": email}

@app.post("/api/login")
def login(c: Cred, s=Depends(db)):
    u = s.query(bd.Usuario).filter_by(email=c.email.strip().lower()).first()
    if not u or not _ok(c.clave, u.clave):
        raise HTTPException(401, "Correo o contraseña incorrectos")
    return {"token": _token(u.id), "email": u.email}


# ---------- sensores ----------
class SensorIn(BaseModel):
    ciudad: str = Field(min_length=1, max_length=40)
    lat: float = Field(ge=-19, le=0.5)
    lon: float = Field(ge=-82, le=-68)
    alt: float = Field(ge=0, le=6800)
    rf: int = Field(ge=1, le=10)
    suelo: int = Field(ge=1, le=3)

def _lista(s, u):
    return [dict(id=x.sid, ciudad=x.ciudad, lat=x.lat, lon=x.lon, alt=x.alt, rf=x.rf, suelo=x.suelo)
            for x in s.query(bd.Sensor).filter_by(usuario_id=u.id).order_by(bd.Sensor.sid)]

@app.get("/api/sensores")
def get_sensores(u=Depends(usuario), s=Depends(db)):
    return {"sensores": _lista(s, u), "sede": u.sede, "modelo": u.modelo, "R": u.R}

@app.post("/api/sensores")
def add_sensor(d: SensorIn, u=Depends(usuario), s=Depends(db)):
    ex = s.query(bd.Sensor).filter_by(usuario_id=u.id).all()
    if len(ex) >= MAX_S:
        raise HTTPException(400, f"Máximo {MAX_S} sensores")
    if any(abs(x.lat - d.lat) < 1e-6 and abs(x.lon - d.lon) < 1e-6 for x in ex):
        raise HTTPException(400, "Ya existe un sensor en esas coordenadas")
    usados = {x.sid for x in ex}
    libre = next((f"S{i:02d}" for i in range(1, 100) if f"S{i:02d}" not in usados), None)
    s.add(bd.Sensor(usuario_id=u.id, sid=libre, **d.model_dump()))
    s.commit()
    return {"id": libre}

@app.put("/api/sensores/{sid}")
def edit_sensor(sid: str, d: SensorIn, u=Depends(usuario), s=Depends(db)):
    x = s.query(bd.Sensor).filter_by(usuario_id=u.id, sid=sid).first()
    if not x:
        raise HTTPException(404, "Sensor no existe")
    for k, v in d.model_dump().items():
        setattr(x, k, v)
    s.commit()
    return {"ok": True}

@app.delete("/api/sensores/{sid}")
def del_sensor(sid: str, u=Depends(usuario), s=Depends(db)):
    n = s.query(bd.Sensor).filter_by(usuario_id=u.id).count()
    if n <= MIN_S:
        raise HTTPException(400, f"Mínimo {MIN_S} sensores")
    if sid == u.sede:
        raise HTTPException(400, "Es la sede central: elige otra sede primero")
    s.query(bd.Sensor).filter_by(usuario_id=u.id, sid=sid).delete()
    s.commit()
    return {"ok": True}

@app.post("/api/sensores/restablecer")
def restablecer(u=Depends(usuario), s=Depends(db)):
    bd.copiar_estandar(s, u.id)
    u.sede = "S01"
    s.commit()
    return {"ok": True}


# ---------- perfil / red / simulación ----------
class Perfil(BaseModel):
    sede: str
    modelo: str = Field(pattern="^(mlp|formula)$")
    R: int = Field(ge=0, le=15)

@app.put("/api/perfil")
def put_perfil(p: Perfil, u=Depends(usuario), s=Depends(db)):
    if not s.query(bd.Sensor).filter_by(usuario_id=u.id, sid=p.sede).first():
        raise HTTPException(400, "La sede debe ser un sensor existente")
    u.sede, u.modelo, u.R = p.sede, p.modelo, p.R
    s.commit()
    return {"ok": True}

@app.get("/api/red")
def get_red(u=Depends(usuario), s=Depends(db)):
    return servicio.red(_lista(s, u), u.modelo == "mlp", u.R)

class Sim(BaseModel):
    lat: float
    lon: float
    magnitud: float = Field(ge=0, le=10)
    usar_respaldos: bool = True

@app.post("/api/simular")
def simular(d: Sim, u=Depends(usuario), s=Depends(db)):
    r = servicio.simular(_lista(s, u), u.sede, d.magnitud, d.lat, d.lon,
                         u.modelo == "mlp", u.R, d.usar_respaldos)
    hist = s.query(bd.Simulacion).filter_by(usuario_id=u.id).order_by(bd.Simulacion.id).all()
    for viejo in hist[: max(0, len(hist) - 19)]:
        s.delete(viejo)
    s.add(bd.Simulacion(usuario_id=u.id, datos=json.dumps(r)))
    s.commit()
    return r

@app.get("/api/simulaciones")
def historial(u=Depends(usuario), s=Depends(db)):
    q = s.query(bd.Simulacion).filter_by(usuario_id=u.id).order_by(bd.Simulacion.id.desc()).limit(20)
    return [{"id": x.id, "fecha": x.creada.isoformat(), **json.loads(x.datos)} for x in q]

@app.get("/api/salud")
def salud():
    return {"ok": True}

WEB = os.path.join(bd.RAIZ, "web")
app.mount("/static", StaticFiles(directory=WEB), name="static")

@app.get("/")
def inicio():
    return FileResponse(os.path.join(WEB, "index.html"))
