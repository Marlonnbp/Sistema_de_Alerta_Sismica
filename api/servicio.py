"""Puente entre la API y el núcleo propio (sin print ni input)."""
import os
from codigo_fuente.nodo import NodoSensor
from codigo_fuente.grafo import Grafo
from codigo_fuente.tabla_hash import TablaHash
from codigo_fuente.lista_enlazada import ListaEnlazada
from codigo_fuente.costos import calcular_costos_enlaces, haversine
from codigo_fuente.kruskal import kruskal
from codigo_fuente.respaldos import seleccionar_respaldos
from codigo_fuente.dijkstra import ruta_optima
from codigo_fuente.verificador import verificar_arbol, verificar_red_operativa
from codigo_fuente.automata_sensor import umbral_de_suelo, AutomataSensor, ENTRADA_D, ENTRADA_R

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RUTA_MODELO = os.path.join(RAIZ, "datos", "modelo_mlp.pkl")
RUTA_DATOS = os.path.join(RAIZ, "datos", "entrenamiento_enlaces.csv")

_modelo = None
_cache = {}


def modelo():
    global _modelo
    if _modelo is None:
        from codigo_fuente.modelo_mlp import cargar_o_entrenar
        _modelo = cargar_o_entrenar(RUTA_MODELO, RUTA_DATOS)
    return _modelo


def _grafo(sensores, aristas=None):
    g = Grafo()
    for s in sensores:
        g.agregar_vertice(NodoSensor(s["id"], s["ciudad"], s["lat"], s["lon"],
                                     s["alt"], s["rf"], s["suelo"]))
    for a in aristas or []:
        g.agregar_arista(a.origen, a.destino, a.costo)
    return g


def _red(sensores, usar_mlp, R):
    clave = (tuple(tuple(sorted(s.items())) for s in sensores), usar_mlp, R)
    if clave in _cache:
        return _cache[clave]
    g = _grafo(sensores)
    predictor = None
    metodo = "Fórmula lineal"
    if usar_mlp:
        try:
            predictor = modelo().predecir_costo
            metodo = "MLP"
        except Exception:
            metodo = "Fórmula lineal (respaldo)"
    for u, v, c in calcular_costos_enlaces(g.vertices, predictor=predictor):
        g.agregar_arista(u, v, c)
    arbol, costo_arbol = kruskal(g)
    base = _grafo(sensores, arbol)
    en_arbol = TablaHash()
    for a in arbol:
        en_arbol.insertar(a.origen + "|" + a.destino, True)
    desc = ListaEnlazada()
    for a in g.aristas:
        if not en_arbol.contiene(a.origen + "|" + a.destino):
            desc.agregar_al_final(a)
    resp = list(seleccionar_respaldos(base, desc, R))
    arbol = list(arbol)
    operativa = _grafo(sensores, arbol + resp)
    res = dict(g=g, arbol=arbol, resp=resp, operativa=operativa, metodo=metodo,
               costo_arbol=costo_arbol, costo_resp=sum(a.costo for a in resp))
    if len(_cache) > 50:
        _cache.clear()
    _cache[clave] = res
    return res


def red(sensores, usar_mlp=True, R=8):
    r = _red(sensores, usar_mlp, R)
    va = verificar_arbol(r["g"], r["arbol"])
    vo = verificar_red_operativa(r["g"], r["arbol"] + r["resp"])
    f = lambda a, tipo: {"u": a.origen, "v": a.destino, "costo": round(a.costo, 2), "tipo": tipo}
    return {
        "metodo": r["metodo"],
        "enlaces": [f(a, "arbol") for a in r["arbol"]] + [f(a, "respaldo") for a in r["resp"]],
        "costo_arbol": round(r["costo_arbol"], 2),
        "costo_respaldos": round(r["costo_resp"], 2),
        "n_arbol": len(r["arbol"]), "n_respaldos": len(r["resp"]),
        "verificacion": {"arbol": _plano(va), "operativa": _plano(vo)},
    }


def _plano(v):
    if isinstance(v, dict):
        return {k: _plano(x) for k, x in v.items()}
    if isinstance(v, (bool, int, float, str)) or v is None:
        return v
    return str(v)


def simular(sensores, sede, magnitud, lat, lon, usar_mlp=True, R=8, usar_respaldos=True):
    r = _red(sensores, usar_mlp, R)
    ids = {s["id"] for s in sensores}
    if sede not in ids:
        raise ValueError("Sede inexistente")
    por_dist = sorted(sensores, key=lambda s: (haversine(lat, lon, s["lat"], s["lon"]), s["id"]))
    detector = None
    for s in por_dist:
        if magnitud >= umbral_de_suelo(s["suelo"]):
            detector = s
            break
    base = {"epicentro": {"lat": lat, "lon": lon}, "magnitud": magnitud, "sede": sede,
            "usar_respaldos": usar_respaldos}
    if detector is None:
        return {**base, "detector": None, "ruta": [], "costo": 0, "saltos": 0, "alertados": [],
                "mensaje": "Ningún sensor detectó el evento (magnitud bajo el umbral de su suelo)."}
    grafo_ruta = r["operativa"] if usar_respaldos else _grafo(sensores, r["arbol"])
    res = ruta_optima(grafo_ruta, detector["id"], sede)
    aut = AutomataSensor(detector["id"], detector["suelo"])
    aut.procesar(ENTRADA_D, magnitud)
    out = {**base, "detector": detector["id"],
           "dist_detector_km": round(haversine(lat, lon, detector["lat"], detector["lon"]), 1),
           "umbral": aut.umbral, "ruta": [detector["id"]], "costo": 0, "saltos": 0,
           "alertados": [detector["id"]], "mensaje": ""}
    if res is None:
        out["mensaje"] = "No existe ruta hasta la sede central."
        return out
    ruta, costo = res
    mapa = {s["id"]: s["suelo"] for s in sensores}
    alertados = [detector["id"]]
    for sid in ruta[1:]:
        a = AutomataSensor(sid, mapa[sid])
        a.procesar(ENTRADA_R)
        if a.esta_en_alerta():
            alertados.append(sid)
    out.update(ruta=list(ruta), costo=round(costo, 2), saltos=len(ruta) - 1, alertados=alertados)
    return out
