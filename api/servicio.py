"""Puente entre la API y el núcleo propio (sin print ni input)."""
import os, io, csv, math, hashlib
from datetime import datetime, timezone
from codigo_fuente.nodo import NodoSensor
from codigo_fuente.grafo import Grafo
from codigo_fuente.tabla_hash import TablaHash
from codigo_fuente.lista_enlazada import ListaEnlazada
from codigo_fuente.costos import calcular_costos_enlaces, haversine
from codigo_fuente.kruskal import kruskal
from codigo_fuente.respaldos import seleccionar_respaldos
from codigo_fuente.dijkstra import ruta_optima, dijkstra
from codigo_fuente.verificador import verificar_arbol, verificar_red_operativa
from codigo_fuente.automata_sensor import AutomataSensor, ENTRADA_D

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUTA_MODELO = os.path.join(RAIZ, "datos", "modelo_mlp.pkl")
RUTA_DATOS = os.path.join(RAIZ, "datos", "entrenamiento_enlaces.csv")
V_P, V_S, V_L = 7.0, 4.0, 2.75          # km/s (ondas P, S y superficial)
NOMBRE_SUELO = {1: "Roca", 2: "Arena", 3: "Arcilla"}

_modelo = None
_modelos_usuario = {}
_cache = {}


def modelo():
    global _modelo
    if _modelo is None:
        from codigo_fuente.modelo_mlp import cargar_o_entrenar
        _modelo = cargar_o_entrenar(RUTA_MODELO, RUTA_DATOS)
    return _modelo


# ---------------- entrenamiento por usuario (CSV subido) ----------------
def _num(x):
    return float(str(x).strip().replace(",", ".")) if str(x).strip() != "" else None

def leer_entrenamiento(texto):
    """Devuelve (entradas, salidas). Columnas: distancia_km, dif_altitud_m, interferencia_prom, costo."""
    lineas = texto.lstrip("\ufeff").splitlines()
    if len(lineas) < 2:
        raise ValueError("El CSV de entrenamiento está vacío")
    delim = ";" if lineas[0].count(";") > lineas[0].count(",") else ","
    lector = csv.DictReader(io.StringIO("\n".join(lineas)), delimiter=delim)
    norm = {(h or "").strip().lower(): h for h in (lector.fieldnames or [])}
    falta = [c for c in ("distancia_km", "dif_altitud_m", "interferencia_prom", "costo") if c not in norm]
    if falta:
        raise ValueError("Faltan columnas: " + ", ".join(falta))
    X, y = [], []
    for fila in lector:
        try:
            v = [_num(fila[norm[c]]) for c in ("distancia_km", "dif_altitud_m", "interferencia_prom", "costo")]
        except (ValueError, TypeError, KeyError):
            continue
        if None in v or v[3] <= 0 or v[0] < 0 or v[1] < 0 or not all(math.isfinite(t) for t in v):
            continue
        X.append(v[:3]); y.append(v[3])
    if len(X) < 50:
        raise ValueError(f"Se necesitan al menos 50 filas válidas (hay {len(X)})")
    return X, y

def entrenar_usuario(uid, texto):
    X, y = leer_entrenamiento(texto)
    from codigo_fuente.modelo_mlp import ModeloCostoMLP
    m = ModeloCostoMLP()
    m.entrenar(X, y)
    _modelos_usuario[(uid, hashlib.sha1(texto.encode()).hexdigest())] = m
    return len(X)

def elegir_modelo(uid, texto, usar_mlp):
    """-> (predictor, etiqueta, fallback, motivo)"""
    if not usar_mlp:
        return None, "lineal", False, None
    try:
        if texto:
            k = (uid, hashlib.sha1(texto.encode()).hexdigest())
            if k not in _modelos_usuario:
                entrenar_usuario(uid, texto)
            m, tag = _modelos_usuario[k], k
        else:
            m, tag = modelo(), "global"
        v = m.predecir_costo(150.0, 500.0, 5.0)
        if not (math.isfinite(v) and v > 0):
            raise ValueError("el modelo devolvió un costo inválido")
        return m.predecir_costo, ("mlp", tag), False, None
    except Exception as e:
        return None, "lineal", True, f"El MLP no está disponible ({e})."


# ---------------- red ----------------
def _grafo(sensores, aristas=None):
    g = Grafo()
    for s in sensores:
        g.agregar_vertice(NodoSensor(s["id"], s["ciudad"], s["lat"], s["lon"], s["alt"], s["rf"], s["suelo"]))
    for a in aristas or []:
        g.agregar_arista(a.origen, a.destino, a.costo)
    return g

def _red(sensores, predictor, tag, R):
    clave = (tuple(tuple(sorted(s.items())) for s in sensores), tag, R)
    if clave in _cache:
        return _cache[clave]
    g = _grafo(sensores)
    for u, v, c in calcular_costos_enlaces(g.vertices, predictor=predictor):
        g.agregar_arista(u, v, c)
    arbol, costo_arbol = kruskal(g)
    arbol = list(arbol)
    base = _grafo(sensores, arbol)
    en_arbol = TablaHash()
    for a in arbol:
        en_arbol.insertar(a.origen + "|" + a.destino, True)
    desc = ListaEnlazada()
    for a in g.aristas:
        if not en_arbol.contiene(a.origen + "|" + a.destino):
            desc.agregar_al_final(a)
    resp = list(seleccionar_respaldos(base, desc, R))
    r = dict(g=g, arbol=arbol, resp=resp, base=base, costo_arbol=costo_arbol,
             operativa=_grafo(sensores, arbol + resp))
    if len(_cache) > 40:
        _cache.clear()
    _cache[clave] = r
    return r

def _km(g, a, b):
    s, t = g.obtener_sensor(a), g.obtener_sensor(b)
    return haversine(s.latitud, s.longitud, t.latitud, t.longitud)

def _arista(g, r, a, tipo=None):
    return {"origen": a.origen, "destino": a.destino, "distancia_km": round(_km(g, a.origen, a.destino), 1),
            "costo": round(a.costo, 2)}

def metricas_red(sensores, R=14):
    """Resumen barato para la pantalla de configuración (fórmula lineal)."""
    r = _red(sensores, None, "lineal", R)
    n = len(sensores)
    ok = verificar_red_operativa(r["g"], r["arbol"] + r["resp"])
    return {"aristas": n * (n - 1) // 2, "kruskal": len(r["arbol"]), "respaldos": len(r["resp"]),
            "conexa": bool(ok.get("conexa"))}

def topologia(sensores, predictor, tag, fallback, motivo, R=14):
    r = _red(sensores, predictor, tag, R)
    va = verificar_arbol(r["g"], r["arbol"])
    f = lambda a: _arista(r["g"], r, a)
    mst = [f(a) for a in r["arbol"]]
    return {
        "modelo_usado": "lineal" if predictor is None else "mlp",
        "fallback": fallback, "motivo_fallback": motivo,
        "aristas_principales": mst, "aristas_respaldo": [f(a) for a in r["resp"]],
        "metricas": {"pares_evaluados": r["g"].cantidad_aristas(),
                     "costo_total": round(sum(a["costo"] for a in mst), 2),
                     "distancia_total_km": round(sum(a["distancia_km"] for a in mst), 1),
                     "conexa": bool(va.get("conexo")), "nodos": len(sensores)},
    }


# ---------------- simulación (eventos para la pantalla) ----------------
def _hop_ms(d_km):
    return 2 + d_km / 200000 * 1000

def _costo_arista(g, u, v):
    for a in g.obtener_vecinos(u):
        if a.destino == v:
            return a.costo
    return 0.0

def simular(sensores, predictor, tag, R, sede, magnitud, profundidad, lat, lon):
    ids = {s["id"] for s in sensores}
    if sede not in ids:
        raise ValueError("La sede central no existe en tu red")
    r = _red(sensores, predictor, tag, R)
    g = r["g"]
    info = {}
    ev = []
    for s in sensores:
        de = haversine(lat, lon, s["lat"], s["lon"])
        dh = math.hypot(de, profundidad)
        info[s["id"]] = (de, dh)
        for tipo, seg in (("onda_p", dh / V_P), ("onda_s", dh / V_S), ("onda_sup", de / V_L)):
            ev.append({"tipo": tipo, "timestamp_ms": seg * 1000, "id_nodo": s["id"],
                       "dist_epicentral_km": round(de, 2), "dist_hipocentral_km": round(dh, 2)})
    # detector: primer nodo (por llegada de la onda P) cuyo autómata pasa a Alerta
    det = None
    for s in sorted(sensores, key=lambda s: (info[s["id"]][1], s["id"])):
        a = AutomataSensor(s["id"], s["suelo"])
        a.procesar(ENTRADA_D, magnitud)
        if a.esta_en_alerta():
            det, aut = s, a
            break
    if det is None:
        raise ValueError("Ningún sensor detectó el evento: la magnitud no alcanza el umbral de su tipo de suelo.")
    T0 = info[det["id"]][1] / V_P * 1000
    ev.append({"tipo": "deteccion", "timestamp_ms": T0, "id_nodo": det["id"]})

    # informe a la sede: Dijkstra propio sobre la red operativa
    res = ruta_optima(r["operativa"], det["id"], sede)
    if res is None:
        raise ValueError("No existe ruta hasta la sede central")
    ruta, costo = res
    t, dist_total, llegada = T0, 0.0, T0
    for u, v in zip(ruta, ruta[1:]):
        d = _km(g, u, v)
        ev.append({"tipo": "salto_dijkstra", "timestamp_ms": t, "llegada_ms": t + _hop_ms(d), "desde": u,
                   "hasta": v, "distancia_km": round(d, 1), "costo": round(_costo_arista(r["operativa"], u, v), 2)})
        t += _hop_ms(d); dist_total += d
    rep_t = t

    # difusión: camino mínimo desde el detector por el árbol de Kruskal (mismo Dijkstra)
    dist, pred = dijkstra(r["base"], det["id"])
    orden = sorted((dist.buscar(s["id"]), s["id"]) for s in sensores if dist.contiene(s["id"]))
    arr = {det["id"]: T0}
    for _, nid in orden:
        if nid == det["id"]:
            continue
        p = pred.buscar(nid)
        d = _km(g, p, nid)
        arr[nid] = arr[p] + _hop_ms(d)
        ev.append({"tipo": "salto_bfs", "timestamp_ms": arr[p], "llegada_ms": arr[nid], "desde": p,
                   "hasta": nid, "distancia_km": round(d, 1), "costo": round(_costo_arista(r["base"], p, nid), 2)})

    def tiempos(i, msg_ms):
        de, dh = info[i]
        return {"onda_p_s": round(dh / V_P, 2), "onda_s_s": round(dh / V_S, 2),
                "onda_superficial_s": round(de / V_L, 2), "llegada_mensaje_s": round(msg_ms / 1000, 3)}
    ahora = datetime.now(timezone.utc)
    reporte = {
        "id_evento": "EVT-" + hashlib.sha1(ahora.isoformat().encode()).hexdigest()[:8].upper(),
        "hora_evento": ahora.isoformat(),
        "sismo": {"magnitud": magnitud, "profundidad_km": profundidad, "epicentro": {"latitud": lat, "longitud": lon}},
        "sede_central": sede,
        "nodo_detector": {"id": det["id"], "ciudad": det["ciudad"], "latitud": det["lat"], "longitud": det["lon"],
                          "tipo_suelo": NOMBRE_SUELO[det["suelo"]], "umbral_activacion": f"{aut.umbral} Mw"},
        "ruta_dijkstra": list(ruta), "costo_total": round(costo, 2), "num_saltos": len(ruta) - 1,
        "distancia_km": round(dist_total, 1),
        "nodos_alertados": [s["id"] for s in sensores if s["id"] in arr],
        "tiempos": {"detector": tiempos(det["id"], T0), "central": tiempos(sede, rep_t)},
    }
    ev.append({"tipo": "reporte", "timestamp_ms": rep_t, "reporte": reporte})
    ev.sort(key=lambda e: e["timestamp_ms"])
    return ev, reporte
