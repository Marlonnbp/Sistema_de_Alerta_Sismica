"""Base de datos: Supabase (PostgreSQL) mediante DATABASE_URL del archivo .env."""
import os, csv, datetime
from sqlalchemy import create_engine, Column, Integer, String, Float, DateTime, Text, ForeignKey, UniqueConstraint
from sqlalchemy.orm import declarative_base, sessionmaker

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_env = os.path.join(RAIZ, ".env")
if os.path.exists(_env):
    for _l in open(_env, encoding="utf-8"):
        if "=" in _l and not _l.startswith("#"):
            _k, _v = _l.strip().split("=", 1)
            if _v.strip():
                os.environ.setdefault(_k.strip(), _v.strip())

URL = os.environ.get("DATABASE_URL", "")
if not URL:
    if os.environ.get("SASPE_PERMITIR_SQLITE") == "1":      # solo para pruebas locales
        URL = "sqlite:///" + os.path.join(RAIZ, "datos", "saspe_pruebas.db")
    else:
        raise RuntimeError("Falta DATABASE_URL en el archivo .env (cadena de conexión del pooler de Supabase).")
if URL.startswith("postgres://"):
    URL = URL.replace("postgres://", "postgresql://", 1)
motor = create_engine(URL, pool_pre_ping=True,
                      connect_args={"check_same_thread": False} if URL.startswith("sqlite") else {})
Sesion = sessionmaker(bind=motor, autoflush=False)
Base = declarative_base()


class Usuario(Base):
    __tablename__ = "usuarios"
    id = Column(Integer, primary_key=True)
    email = Column(String(120), unique=True, nullable=False)
    clave = Column(String(200), nullable=False)
    modelo = Column(String(10), default="mlp")
    R = Column(Integer, default=20)
    entrenamiento = Column(Text)            # CSV de entrenamiento subido (opcional)


class Sensor(Base):
    __tablename__ = "sensores"
    __table_args__ = (UniqueConstraint("usuario_id", "sid"),)
    id = Column(Integer, primary_key=True)
    usuario_id = Column(Integer, ForeignKey("usuarios.id", ondelete="CASCADE"), nullable=False)
    sid = Column(String(12), nullable=False)
    ciudad = Column(String(40), nullable=False)
    lat = Column(Float, nullable=False)
    lon = Column(Float, nullable=False)
    alt = Column(Float, nullable=False)
    rf = Column(Integer, nullable=False)
    suelo = Column(Integer, nullable=False)


class Simulacion(Base):
    __tablename__ = "simulaciones"
    id = Column(Integer, primary_key=True)
    usuario_id = Column(Integer, ForeignKey("usuarios.id", ondelete="CASCADE"), nullable=False)
    creada = Column(DateTime, default=datetime.datetime.utcnow)
    datos = Column(Text, nullable=False)    # JSON del reporte


def crear_tablas():
    Base.metadata.create_all(motor)

def sensores_estandar():
    with open(os.path.join(RAIZ, "datos", "sensores_sismicos_peru.csv"), encoding="utf-8-sig", newline="") as f:
        return [dict(sid=r["ID_Sensor"].strip(), ciudad=r["Ciudad"].strip(), lat=float(r["Latitud"]),
                     lon=float(r["Longitud"]), alt=float(r["Altitud"]), rf=int(r["Interferencia_RF"]),
                     suelo=int(r["Tipo_Suelo"])) for r in csv.DictReader(f, delimiter=";")]

def reemplazar_sensores(db, usuario_id, lista):
    db.query(Sensor).filter_by(usuario_id=usuario_id).delete()
    db.flush()
    for s in lista:
        db.add(Sensor(usuario_id=usuario_id, **s))
