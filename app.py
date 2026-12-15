"""Interfaz para repartir trabajos entre trabajadores y ordenar sus rutas.

Ejecutar con:  uv run streamlit run app.py
"""

import json
import os
from datetime import date, datetime, time, timedelta
from pathlib import Path

import pandas as pd
import pydeck as pdk
import requests
import streamlit as st

from mapas import geocodificar, matriz_carretera, matriz_linea_recta
from optimizador import optimizar

DIR = Path(__file__).parent
CONFIG = DIR / "config.json"
TRABAJOS = DIR / "trabajos.csv"
COLUMNAS = ["nombre", "ubicacion", "tipo"]
TIPOS = ["corto", "largo"]

POR_DEFECTO = {
    "corto": 15,
    "largo": 60,
    "jornada_h": 8.0,
    "inicio": "08:00",
    "volver": True,
    "base": "40.4168, -3.7038",
    "trabajadores": "Ana\nLuis\nMarta",
    "api_key": "",
    "pais": "ES",
    "velocidad": 40,
}

EJEMPLO = pd.DataFrame(
    [
        ["Cliente 1", "40.4300, -3.7000", "corto"],
        ["Cliente 2", "40.4500, -3.6900", "largo"],
        ["Cliente 3", "40.4000, -3.7200", "corto"],
        ["Cliente 4", "40.4100, -3.6800", "largo"],
        ["Cliente 5", "40.4400, -3.7300", "corto"],
        ["Cliente 6", "40.3900, -3.7000", "largo"],
        ["Cliente 7", "40.4650, -3.7100", "corto"],
        ["Cliente 8", "40.4200, -3.6600", "corto"],
    ],
    columns=COLUMNAS,
)

# Un color por trabajador (RGB), se repiten si hay más trabajadores que colores.
COLORES = [
    (31, 119, 180), (255, 127, 14), (44, 160, 44), (214, 39, 40), (148, 103, 189),
    (140, 86, 75), (227, 119, 194), (127, 127, 127), (188, 189, 34), (23, 190, 207),
]


def clave_servidor() -> str:
    """Clave de OpenRouteService fijada en los Secrets de Streamlit o en la variable ORS_API_KEY."""
    try:
        clave = st.secrets.get("ORS_API_KEY", "")
    except FileNotFoundError:  # no hay fichero de secrets
        clave = ""
    return clave or os.environ.get("ORS_API_KEY", "")


def hora(inicio: time, minutos: int) -> str:
    return (datetime.combine(date.today(), inicio) + timedelta(minutes=minutos)).strftime("%H:%M")


def duracion(minutos: int) -> str:
    return f"{minutos // 60} h {minutos % 60:02d} min"


def leer_csv(origen) -> pd.DataFrame:
    df = pd.read_csv(origen, dtype=str).fillna("")
    faltan = [c for c in COLUMNAS if c not in df.columns]
    if faltan:
        raise ValueError(f"Al CSV le faltan las columnas: {', '.join(faltan)}. Debe tener {', '.join(COLUMNAS)}.")
    df = df[COLUMNAS]
    df["tipo"] = df["tipo"].str.strip().str.lower()
    return df


st.set_page_config(page_title="Rutas", page_icon="🚐", layout="wide")

if "cfg" not in st.session_state:
    guardada = json.loads(CONFIG.read_text(encoding="utf-8")) if CONFIG.exists() else {}
    st.session_state.cfg = {**POR_DEFECTO, **guardada}
    st.session_state.trabajos = leer_csv(TRABAJOS) if TRABAJOS.exists() else EJEMPLO.copy()
    st.session_state.version_editor = 0
cfg = st.session_state.cfg

# ---------------------------------------------------------------- Barra lateral
with st.sidebar:
    st.header("Tiempo de trabajo")
    corto = st.number_input("Trabajo corto (minutos)", min_value=1, max_value=720, value=int(cfg["corto"]), step=5)
    largo = st.number_input("Trabajo largo (minutos)", min_value=1, max_value=720, value=int(cfg["largo"]), step=5)

    st.header("Jornada")
    jornada_h = st.number_input(
        "Duración máxima (horas)", min_value=0.5, max_value=24.0, value=float(cfg["jornada_h"]), step=0.5
    )
    inicio = st.time_input("Hora de inicio", time.fromisoformat(cfg["inicio"]), step=timedelta(minutes=15))
    volver = st.checkbox("Volver a la base al terminar", value=cfg["volver"])

    st.header("Equipo")
    base = st.text_input("Punto de salida", cfg["base"], help="Dirección o coordenadas «lat, lon».")
    trabajadores_txt = st.text_area("Trabajadores (uno por línea)", cfg["trabajadores"], height=120)

    st.header("Mapas")
    clave_fija = clave_servidor()
    if clave_fija:
        api_key = clave_fija
        st.caption("Usando la clave de OpenRouteService configurada en el servidor.")
    else:
        api_key = st.text_input(
            "Clave de OpenRouteService",
            cfg["api_key"],
            type="password",
            help="Gratis en openrouteservice.org. Con ella se buscan direcciones y se usan tiempos reales por carretera.",
        )
    pais = st.text_input("País de las direcciones (código)", cfg["pais"], max_chars=2)
    velocidad = cfg["velocidad"]
    if not api_key:
        st.caption("Sin clave se calcula en línea recta y solo valen coordenadas «lat, lon».")
        velocidad = st.number_input("Velocidad media (km/h)", min_value=5, max_value=150, value=int(velocidad))

# ---------------------------------------------------------------- Trabajos
st.title("Optimización de rutas")

col_subir, col_bajar = st.columns([3, 1])
with col_subir:
    subido = st.file_uploader("Importar trabajos desde CSV (columnas: nombre, ubicacion, tipo)", type="csv")
if subido is not None and subido.file_id != st.session_state.get("ultimo_csv"):
    st.session_state.ultimo_csv = subido.file_id
    try:
        st.session_state.trabajos = leer_csv(subido)
        st.session_state.version_editor += 1
    except (ValueError, pd.errors.ParserError) as e:
        st.error(str(e))

st.subheader("Trabajos")
trabajos = st.data_editor(
    st.session_state.trabajos,
    key=f"editor_{st.session_state.version_editor}",
    num_rows="dynamic",
    hide_index=True,
    width="stretch",
    column_config={
        "nombre": st.column_config.TextColumn("Trabajo", required=True),
        "ubicacion": st.column_config.TextColumn("Dirección o «lat, lon»", required=True, width="large"),
        "tipo": st.column_config.SelectboxColumn("Tipo", options=TIPOS, required=True, default="corto"),
    },
)
with col_bajar:
    st.write("")
    st.download_button(
        "Descargar CSV", trabajos.to_csv(index=False).encode("utf-8"), "trabajos.csv", "text/csv", width="stretch"
    )

trabajadores = [t.strip() for t in trabajadores_txt.splitlines() if t.strip()]

c1, c2, _ = st.columns([1, 1, 3])
optimizar_pulsado = c1.button("Optimizar rutas", type="primary", width="stretch")
if c2.button("Guardar todo", width="stretch", help="Guarda la configuración y los trabajos para la próxima vez."):
    cfg.update(
        corto=corto, largo=largo, jornada_h=jornada_h, inicio=inicio.strftime("%H:%M"), volver=volver,
        base=base, trabajadores=trabajadores_txt, api_key=cfg["api_key"] if clave_fija else api_key, pais=pais, velocidad=velocidad,
    )
    CONFIG.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    trabajos.to_csv(TRABAJOS, index=False)
    st.toast("Guardado")

# ---------------------------------------------------------------- Optimización
if optimizar_pulsado:
    filas = trabajos.fillna("")
    filas = filas[filas["ubicacion"].str.strip() != ""].reset_index(drop=True)
    errores = []
    if not trabajadores:
        errores.append("Añade al menos un trabajador.")
    if filas.empty:
        errores.append("Añade al menos un trabajo con ubicación.")
    if not base.strip():
        errores.append("Indica el punto de salida.")
    malos = filas[~filas["tipo"].isin(TIPOS)]
    if not malos.empty:
        errores.append(f"Tipo no válido en: {', '.join(malos['nombre'])}. Usa «corto» o «largo».")
    for e in errores:
        st.error(e)
    if errores:
        st.stop()

    nombres = ["Base"] + [n or f"Trabajo {i + 1}" for i, n in enumerate(filas["nombre"])]
    try:
        with st.spinner("Buscando ubicaciones…"):
            encontrados = [geocodificar(base, api_key, pais)]
            cerca = encontrados[0][:2]
            encontrados += [geocodificar(u, api_key, pais, cerca=cerca) for u in filas["ubicacion"]]
        puntos = [(lat, lon) for lat, lon, _ in encontrados]
        etiquetas = [etiqueta for _, _, etiqueta in encontrados]
        with st.spinner("Calculando tiempos de viaje…"):
            if api_key:
                matriz = matriz_carretera(puntos, nombres, api_key)
            else:
                matriz = matriz_linea_recta(puntos, velocidad)
    except (ValueError, RuntimeError, requests.RequestException) as e:
        st.error(str(e))
        st.stop()

    duraciones = {"corto": corto, "largo": largo}
    servicio = [0] + [duraciones[t] for t in filas["tipo"]]
    with st.spinner("Repartiendo trabajos y ordenando rutas…"):
        resultado = optimizar(matriz, servicio, len(trabajadores), round(jornada_h * 60), volver)
    if resultado is None:
        st.error("No se ha encontrado ninguna solución. Prueba a alargar la jornada o añadir trabajadores.")
        st.stop()

    st.session_state.resultado = {
        "rutas": resultado[0], "sin_asignar": resultado[1], "nombres": nombres, "tipos": [""] + list(filas["tipo"]),
        "puntos": puntos, "etiquetas": etiquetas, "servicio": servicio, "trabajadores": trabajadores, "inicio": inicio, "volver": volver,
        "carretera": bool(api_key),
    }

# ---------------------------------------------------------------- Resultados
res = st.session_state.get("resultado")
if res and "etiquetas" not in res:  # resultado de una versión anterior de la app
    res = None
if res:
    st.divider()
    st.subheader("Resultado")
    st.caption(
        "Tiempos de viaje por carretera (OpenRouteService)." if res["carretera"]
        else "Tiempos de viaje estimados en línea recta."
    )
    st.caption(f"Base: {res['etiquetas'][0]}")
    if res["sin_asignar"]:
        st.warning(
            "No caben en ninguna jornada: " + ", ".join(res["nombres"][n] for n in res["sin_asignar"])
            + ". Alarga la jornada o añade trabajadores."
        )

    columnas = st.columns(min(len(res["trabajadores"]), 4))
    for k, (nombre, ruta) in enumerate(zip(res["trabajadores"], res["rutas"])):
        columnas[k % len(columnas)].metric(nombre, duracion(ruta.fin), f"{len(ruta.paradas)} trabajo" + ("" if len(ruta.paradas) == 1 else "s"), delta_color="off")

    # Mapa: un trazo por trabajador uniendo sus paradas en orden (no sigue las calles).
    puntos_mapa, trazos = [], []
    lat0, lon0 = res["puntos"][0]
    puntos_mapa.append({"lat": lat0, "lon": lon0, "texto": f"Base\n{res['etiquetas'][0]}", "color": (0, 0, 0)})
    for k, (nombre, ruta) in enumerate(zip(res["trabajadores"], res["rutas"])):
        color = COLORES[k % len(COLORES)]
        camino = [[lon0, lat0]]
        for orden, p in enumerate(ruta.paradas, 1):
            lat, lon = res["puntos"][p.nodo]
            camino.append([lon, lat])
            puntos_mapa.append({
                "lat": lat, "lon": lon, "color": color,
                "texto": f"{nombre} · {orden}. {res['nombres'][p.nodo]} ({res['tipos'][p.nodo]}) · "
                f"{hora(res['inicio'], p.llegada)}\n{res['etiquetas'][p.nodo]}",
            })
        if res["volver"] and ruta.paradas:
            camino.append([lon0, lat0])
        if len(camino) > 1:
            trazos.append({"camino": camino, "color": color, "texto": nombre})
    for n in res["sin_asignar"]:
        lat, lon = res["puntos"][n]
        puntos_mapa.append({"lat": lat, "lon": lon, "color": (200, 200, 200), "texto": f"{res['nombres'][n]} (sin asignar)"})

    st.pydeck_chart(
        pdk.Deck(
            map_style=pdk.map_styles.CARTO_LIGHT,
            initial_view_state=pdk.data_utils.compute_view([[p["lon"], p["lat"]] for p in puntos_mapa]),
            layers=[
                pdk.Layer("PathLayer", trazos, get_path="camino", get_color="color", width_min_pixels=3, pickable=True),
                pdk.Layer(
                    "ScatterplotLayer", puntos_mapa, get_position=["lon", "lat"], get_fill_color="color",
                    get_radius=100, radius_min_pixels=6, radius_max_pixels=9, stroked=True, get_line_color=[255, 255, 255],
                    line_width_min_pixels=2, pickable=True,
                ),
            ],
            tooltip={"text": "{texto}"},
        )
    )
    st.caption("Las líneas del mapa solo indican el orden de las paradas; los tiempos sí son los calculados.")

    pestanas = st.tabs(res["trabajadores"])
    for pestana, ruta in zip(pestanas, res["rutas"]):
        with pestana:
            if not ruta.paradas:
                st.info("Sin trabajos asignados.")
                continue
            tabla = [
                {
                    "Orden": orden,
                    "Trabajo": res["nombres"][p.nodo],
                    "Tipo": res["tipos"][p.nodo],
                    "Dirección encontrada": res["etiquetas"][p.nodo],
                    "Llegada": hora(res["inicio"], p.llegada),
                    "Salida": hora(res["inicio"], p.llegada + res["servicio"][p.nodo]),
                }
                for orden, p in enumerate(ruta.paradas, 1)
            ]
            st.dataframe(pd.DataFrame(tabla), hide_index=True, width="stretch")
            final = "Vuelta a la base" if res["volver"] else "Fin del último trabajo"
            st.caption(f"Salida {hora(res['inicio'], 0)} · {final} {hora(res['inicio'], ruta.fin)} · Jornada {duracion(ruta.fin)}")
