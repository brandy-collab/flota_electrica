"""App Streamlit: flota de tractoras eléctricas con base en Sevilla.

Ejecutar:  streamlit run app.py
"""
from dataclasses import replace

import altair as alt
import pandas as pd
import streamlit as st

import motor as m

st.set_page_config(page_title="Flota eléctrica Sevilla", page_icon="🚛", layout="wide")


# --------------------------------------------------------------------------------------
# Utilidades de formato
# --------------------------------------------------------------------------------------

def eur(x: float, dec: int = 0) -> str:
    s = f"{x:,.{dec}f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{s} €"


def num(x: float, dec: int = 0) -> str:
    return f"{x:,.{dec}f}".replace(",", "X").replace(".", ",").replace("X", ".")


COLORES_SEG = alt.Scale(
    domain=["Conducción", "Carga", "Pausa sin carga", "Descanso diario", "Relevo"],
    range=["#B8B8B0", "#2F7BDB", "#E4E4DE", "#8C8C84", "#E3A21A"],
)


# --------------------------------------------------------------------------------------
# Barra lateral: parámetros
# --------------------------------------------------------------------------------------

st.sidebar.title("Parámetros")
st.sidebar.caption("Los valores por defecto son las hipótesis del informe.")

with st.sidebar.expander("Vehículo y conducción", expanded=True):
    pv = m.ParamsVehiculo(
        bateria=st.number_input("Batería utilizable (kWh)", 300, 1000, 600, 10),
        kwh_km=st.slider("Consumo (kWh/km)", 0.90, 1.60, 1.15, 0.01),
        velocidad=st.slider("Velocidad media (km/h)", 60, 85, 75, 1),
        soc_salida=st.slider("Batería al salir del depósito (%)", 50, 100, 90, 5) / 100,
        soc_min=st.slider("Reserva mínima (%)", 0, 30, 10, 1) / 100,
        soc_max_ruta=st.slider("Carga objetivo en ruta (%)", 60, 95, 80, 5) / 100,
        max_ccs_kw=st.number_input("Potencia máx. del camión en CCS (kW)", 100, 600, 400, 10),
        max_mcs_kw=st.number_input("Potencia máx. del camión en MCS (kW)", 300, 1500, 750, 50),
        maniobra_min=st.slider("Maniobra y conexión por parada (min)", 0, 20, 6, 1),
        max_dia_h=float(st.radio("Conducción diaria máxima", [9, 10], horizontal=True,
                                 help="10 h solo se permite dos veces por semana.")),
        km_relevo=st.number_input("Km del hub de relevo (Madrid)", 100, 1000, 530, 10),
        relevo_min=st.slider("Duración del relevo (min)", 5, 60, 20, 5),
    )

with st.sidebar.expander("Costes del camión"):
    precio_bev = st.number_input("Precio tractora eléctrica (€)", 100_000, 500_000, 265_000, 5_000)
    precio_d = st.number_input("Precio tractora diésel (€)", 60_000, 250_000, 120_000, 5_000)
    ayuda = st.slider("Ayuda a la compra del eléctrico (%)", 0, 50, 0, 5) / 100
    res_bev = st.slider("Valor residual eléctrico al final (%)", 0, 60, 30, 1) / 100
    res_d = st.slider("Valor residual diésel al final (%)", 0, 60, 35, 1) / 100
    horizonte = st.slider("Horizonte (años)", 3, 12, 5, 1)
    tasa = st.slider("Tasa de descuento (%)", 0.0, 12.0, 6.0, 0.5) / 100
    dias = st.slider("Días operativos al año", 200, 320, 250, 5)

with st.sidebar.expander("Energía"):
    gasoleo = st.slider("Gasóleo neto (€/l, sin IVA)", 0.90, 2.20, 1.40, 0.01)
    l100 = st.slider("Consumo diésel (l/100 km)", 24.0, 38.0, 30.0, 0.5)
    e_dep = st.slider("Electricidad en depósito propio (€/kWh)", 0.05, 0.40, 0.14, 0.01)
    e_soc = st.slider("Electricidad en bases de socios (€/kWh)", 0.05, 0.60, 0.22, 0.01)
    e_pub = st.slider("Electricidad en red pública (€/kWh)", 0.10, 0.80, 0.34, 0.01)
    credito = st.number_input("Crédito renovable (€/camión/año)", 0, 20_000, 0, 100,
                              help="p. ej. créditos RED III por carga renovable en depósito, o CAE")

with st.sidebar.expander("Mantenimiento y seguro"):
    mant_d = st.slider("Mantenimiento diésel (€/km)", 0.05, 0.25, 0.12, 0.005)
    mant_b = st.slider("Mantenimiento eléctrico (€/km)", 0.03, 0.20, 0.085, 0.005)
    seg_d = st.number_input("Seguro diésel (€/año)", 0, 30_000, 5_000, 500)
    seg_b = st.number_input("Seguro eléctrico (€/año)", 0, 30_000, 8_000, 500)
    vida_infra = st.slider("Vida útil de la infraestructura (años)", 5, 20, 12, 1)


# --------------------------------------------------------------------------------------
# Pestañas
# --------------------------------------------------------------------------------------

st.title("Flota de tractoras eléctricas con base en Sevilla")
st.caption("Simulación de tiempos de trayecto con recarga y coste total de propiedad frente al diésel. "
           "Modelo simplificado: no incluye colas, averías, tráfico ni tiempos de carga y descarga.")

tab_t, tab_d, tab_c, tab_f, tab_datos = st.tabs(
    ["⏱️ Tiempos de trayecto", "🛣️ Detalle de un trayecto", "💶 Coste total", "🚛 Flota y energía", "⚙️ Datos"])

# ---- Datos editables (se ejecuta primero aunque la pestaña aparezca la última) -------
with tab_datos:
    st.subheader("Rutas de la flota")
    st.caption("Los corredores se separan con «;» y deben coincidir con los de la tabla de cargadores.")
    rutas = st.data_editor(
        m.rutas_por_defecto(), num_rows="dynamic", width="stretch", key="rutas",
        column_config={
            "destino": st.column_config.TextColumn("Destino", required=True),
            "km": st.column_config.NumberColumn("Km desde Sevilla", min_value=1, step=5, required=True),
            "corredores": st.column_config.TextColumn("Corredores"),
            "camiones": st.column_config.NumberColumn("Camiones", min_value=0, step=1, required=True),
            "esquema": st.column_config.SelectboxColumn("Esquema", options=m.ESQUEMAS, required=True),
        })
    st.subheader("Cargadores")
    st.caption("Km = distancia desde Sevilla a lo largo del corredor. Estado: propio (siempre disponible), "
               "operativo (hoy), previsto (licitado, en obra o anunciado), propuesto.")
    cargadores = st.data_editor(
        m.cargadores_por_defecto(), num_rows="dynamic", width="stretch", key="cargadores",
        column_config={
            "corredor": st.column_config.TextColumn("Corredor", required=True),
            "km": st.column_config.NumberColumn("Km", min_value=1, step=5, required=True),
            "nombre": st.column_config.TextColumn("Nombre", required=True),
            "kW": st.column_config.NumberColumn("kW", min_value=50, step=50, required=True),
            "MCS": st.column_config.CheckboxColumn("MCS"),
            "estado": st.column_config.SelectboxColumn("Estado", options=m.ESTADOS, required=True),
        })
    st.subheader("Infraestructura propia")
    infra = st.data_editor(
        m.infra_por_defecto(), num_rows="dynamic", width="stretch", key="infra",
        column_config={
            "elemento": st.column_config.TextColumn("Elemento"),
            "capex_eur": st.column_config.NumberColumn("Capex (€)", min_value=0, step=10_000, format="%d"),
            "incluir": st.column_config.CheckboxColumn("Incluir en el coste"),
        })

rutas = rutas.dropna(subset=["destino", "km", "esquema"]).copy()
rutas["camiones"] = rutas["camiones"].fillna(0).astype(int)
rutas["corredores"] = rutas["corredores"].fillna("")
cargadores = cargadores.dropna(subset=["corredor", "km", "kW", "estado"]).copy()
cargadores["MCS"] = cargadores["MCS"].fillna(False).astype(bool)
cargadores["nombre"] = cargadores["nombre"].fillna("Cargador")
infra = infra.dropna(subset=["capex_eur"]).copy()
infra["incluir"] = infra["incluir"].fillna(False).astype(bool)
capex_infra = float(infra.loc[infra["incluir"], "capex_eur"].sum())

pc = m.ParamsCoste(
    horizonte=horizonte, tasa=tasa, dias_ano=dias, precio_bev=precio_bev, precio_diesel=precio_d,
    ayuda_bev=ayuda, residual_bev=res_bev, residual_diesel=res_d, gasoleo_eur_l=gasoleo, l_100km=l100,
    elec_deposito=e_dep, elec_socio=e_soc, elec_publica=e_pub, mant_diesel_km=mant_d, mant_bev_km=mant_b,
    seguro_diesel=seg_d, seguro_bev=seg_b, vida_infra=vida_infra, credito_energia_ano=credito,
    n_camiones=max(1, int(rutas["camiones"].sum())),
)

# ---- Tiempos de trayecto --------------------------------------------------------------
with tab_t:
    st.subheader("Tiempo de ida desde Sevilla, por ruta y escenario de red")
    c1, c2 = st.columns([2, 1])
    with c1:
        esc_sel = st.multiselect("Escenarios de red", list(m.ESCENARIOS_RED), default=list(m.ESCENARIOS_RED))
    with c2:
        forzar = st.checkbox("Parques propuestos solo con CCS 400 kW (sin MCS)", value=False)
        relevo = st.checkbox("Incluir variante con relevo en Madrid", value=True)
    tt = m.tabla_tiempos(rutas, cargadores, pv, forzar_ccs=forzar, incluir_relevo=relevo)

    vista = pd.DataFrame({"Destino": tt["destino"], "Km": tt["km"], "Diésel": tt["diesel_h"].map(m.hm)})
    for e in esc_sel:
        dif = ((tt[e] - tt["diesel_h"]) * 60).round()
        vista[e] = [m.hm(h) + (f" (+{int(d)} min)" if pd.notna(h) and d > 0 else "")
                    for h, d in zip(tt[e], dif)]
    st.dataframe(vista, width="stretch", hide_index=True)

    largo = tt.melt(id_vars=["destino", "km"], value_vars=esc_sel, var_name="escenario", value_name="horas")
    largo["extra_min"] = (largo["horas"] - largo["destino"].map(dict(zip(tt["destino"], tt["diesel_h"])))) * 60
    largo["estado"] = largo["horas"].apply(lambda h: "No viable" if pd.isna(h) else "Viable")
    largo["valor"] = largo["extra_min"].fillna(0)
    graf = alt.Chart(largo).mark_bar().encode(
        y=alt.Y("destino:N", sort=list(tt["destino"]), title=None),
        x=alt.X("valor:Q", title="Minutos de más respecto al diésel"),
        yOffset="escenario:N",
        color=alt.Color("escenario:N", title="Escenario"),
        opacity=alt.condition(alt.datum.estado == "Viable", alt.value(1), alt.value(0.15)),
        tooltip=["destino", "escenario", alt.Tooltip("valor:Q", title="min extra", format=".0f"), "estado"],
    )
    texto = alt.Chart(largo[largo["estado"] == "No viable"]).mark_text(align="left", dx=4, color="#B03A2E").encode(
        y=alt.Y("destino:N", sort=list(tt["destino"])), yOffset="escenario:N", x=alt.value(4),
        text=alt.value("no viable"))
    st.altair_chart((graf + texto).properties(height=max(300, 24 * len(largo))), width="stretch")
    st.caption("«No viable»: la batería no llega al siguiente cargador con la reserva mínima. "
               "Las barras a cero indican el mismo tiempo que el diésel: la recarga cabe en la pausa de 45 min.")

# ---- Detalle de un trayecto -------------------------------------------------------------
with tab_d:
    st.subheader("Cronograma de un trayecto")
    c1, c2, c3 = st.columns(3)
    with c1:
        destino = st.selectbox("Destino", list(rutas["destino"]),
                               index=list(rutas["destino"]).index("Madrid") if "Madrid" in list(rutas["destino"]) else 0)
    ruta = rutas[rutas["destino"] == destino].iloc[0]
    with c2:
        opciones = ["Directo"] + (["Relevo en el hub"] if ruta["km"] > pv.km_relevo else [])
        variante = st.radio("Variante", opciones, horizontal=True)
    with c3:
        forzar_d = st.checkbox("Parques propuestos solo con CCS 400 kW", value=False, key="forzar_d")
    fn = m.simular_relevo if variante.startswith("Relevo") else m.simular

    hubs = m.cargadores_ruta(cargadores[cargadores["estado"] == "propio"], ruta["corredores"], ruta["km"], ["propio"])
    sims = {"Diésel": fn(ruta["km"], hubs, pv, diesel=True)}
    for e, est in m.ESCENARIOS_RED.items():
        sims[f"Eléctrico · {e}"] = fn(ruta["km"], m.cargadores_ruta(cargadores, ruta["corredores"], ruta["km"], est, forzar_d), pv)

    cols = st.columns(len(sims))
    for col, (nom, s) in zip(cols, sims.items()):
        with col:
            delta = None
            if nom != "Diésel":
                dmin = round((s["horas"] - sims["Diésel"]["horas"]) * 60)
                delta = f"+{dmin} min" if dmin > 0 else "igual que diésel"
            st.metric(nom, m.hm(s["horas"]) if s["viable"] else "No viable", delta, delta_color="inverse")
            if s["soc_llegada"] is not None:
                st.caption(f"Batería mínima {s['soc_minimo']:.0f} % · llegada {s['soc_llegada']:.0f} %")

    segs = []
    for nom, s in sims.items():
        for g in s["segmentos"]:
            segs.append(dict(fila=nom + ("" if s["viable"] else " (no viable)"), **g))
    seg_df = pd.DataFrame(segs)
    seg_df["duracion_min"] = ((seg_df["fin"] - seg_df["ini"]) * 60).round()
    gantt = alt.Chart(seg_df).mark_bar(height=22).encode(
        x=alt.X("ini:Q", title="Horas desde la salida"), x2="fin:Q",
        y=alt.Y("fila:N", sort=list(dict.fromkeys(seg_df["fila"])), title=None),
        color=alt.Color("tipo:N", scale=COLORES_SEG, title=None, legend=alt.Legend(orient="top")),
        tooltip=["fila", "tipo", alt.Tooltip("duracion_min:Q", title="min"), "nota"],
    ).properties(height=60 * len(sims))
    st.altair_chart(gantt, width="stretch")

    esc_par = st.selectbox("Paradas del escenario", list(sims), index=len(sims) - 1)
    par = pd.DataFrame(sims[esc_par]["paradas"])
    if len(par):
        st.dataframe(par.rename(columns={"km": "Km", "lugar": "Lugar", "minutos": "Minutos", "kwh": "kWh cargados",
                                         "tipo": "Tipo"}), width="stretch", hide_index=True)
    else:
        st.info("Sin paradas: el trayecto se hace de un tirón.")
    if not sims[esc_par]["viable"]:
        st.warning("En este escenario la batería baja de la reserva mínima antes de llegar a un cargador.")

# ---- Flota y energía ---------------------------------------------------------------------
plan, res = m.plan_flota(rutas, pv, pc)
with tab_f:
    st.subheader("Plan operativo y energía de la flota")
    a, b, c, d = st.columns(4)
    a.metric("Camiones", res["camiones"])
    b.metric("Km al año (flota)", num(res["km_total"] / 1e6, 2) + " M")
    c.metric("Km medios por camión", num(res["km_medio"]))
    d.metric("Energía al año", num(res["energia_kwh"] / 1e6, 2) + " GWh")
    vista = plan[["destino", "km", "camiones", "esquema", "km_dia", "kwh_dia", "kwh_en_ruta", "horas_conduccion", "km_ano"]]
    st.dataframe(vista.rename(columns={
        "destino": "Destino", "km": "Km", "camiones": "Camiones", "esquema": "Esquema", "km_dia": "Km/día",
        "kwh_dia": "kWh/día", "kwh_en_ruta": "kWh en ruta/día", "horas_conduccion": "Horas conducción/día",
        "km_ano": "Km/año por camión"}).round(1), width="stretch", hide_index=True)
    reparto = pd.DataFrame({
        "lugar": ["Depósito propio", "Bases de socios", "Red pública"],
        "cuota": [res["cuota_deposito"], res["cuota_socio"], res["cuota_publica"]],
        "precio": [e_dep, e_soc, e_pub],
    })
    reparto["MWh/año"] = reparto["cuota"] * res["energia_kwh"] / 1000
    st.altair_chart(alt.Chart(reparto).mark_bar().encode(
        x=alt.X("MWh/año:Q"), y=alt.Y("lugar:N", title=None, sort=None),
        color=alt.Color("lugar:N", legend=None),
        tooltip=["lugar", alt.Tooltip("cuota:Q", format=".0%"), alt.Tooltip("MWh/año:Q", format=",.0f"),
                 alt.Tooltip("precio:Q", title="€/kWh")]).properties(height=150, title="Dónde se carga la energía"),
        width="stretch")
    co2 = res["km_total"] * l100 / 100 * 2.68 / 1000
    st.info(f"Inversión en tractoras: {eur(res['camiones'] * precio_bev * (1 - ayuda))} (eléctrico) frente a "
            f"{eur(res['camiones'] * precio_d)} (diésel). Infraestructura incluida: {eur(capex_infra)}. "
            f"CO₂ de escape evitado: ~{num(co2)} t/año.")

# ---- Coste total ---------------------------------------------------------------------------
with tab_c:
    st.subheader(f"Coste total de propiedad por camión ({horizonte} años, valor actual)")
    r = m.tco(pc, pv, res["km_medio"], res["cuota_publica"], res["cuota_socio"], capex_infra)
    a, b, c, d = st.columns(4)
    a.metric("Diésel", eur(r["total_diesel"]), f"{r['eur_km_diesel']:.3f} €/km".replace(".", ","), delta_color="off")
    b.metric("Eléctrico", eur(r["total_bev"]), f"{r['eur_km_bev']:.3f} €/km".replace(".", ","), delta_color="off")
    c.metric("Diferencia por camión", eur(r["dif"]),
             "eléctrico más caro" if r["dif"] > 0 else "eléctrico más barato", delta_color="inverse"
             if r["dif"] > 0 else "normal")
    d.metric("Diferencia flota", eur(r["dif"] * pc.n_camiones))
    eq_g = m.equilibrio_gasoleo(pc, pv, res["km_medio"], res["cuota_publica"], res["cuota_socio"], capex_infra)
    eq_k = m.equilibrio_km(pc, pv, res["cuota_publica"], res["cuota_socio"], capex_infra)
    st.caption(f"Precio medio de la electricidad: {r['precio_kwh']:.3f} €/kWh · ".replace(".", ",") +
               f"Equilibrio con gasóleo a {num(eq_g, 2) + ' €/l' if eq_g else 'más de 3 €/l'} · "
               f"Equilibrio con {num(eq_k) + ' km/año por camión' if eq_k else 'más de 300.000 km/año'}")

    # Puente de costes (€/km)
    k = r["km_pv"]
    pasos = [("Diésel", r["total_diesel"] / k, "total")]
    compra = (r["bev"]["Compra"] + r["bev"]["Valor residual"]) - (r["diesel"]["Compra"] + r["diesel"]["Valor residual"])
    for nombre, v in [("Compra neta de residual", compra),
                      ("Energía", r["bev"]["Energía"] - r["diesel"]["Energía"]),
                      ("Mantenimiento", r["bev"]["Mantenimiento"] - r["diesel"]["Mantenimiento"]),
                      ("Seguro", r["bev"]["Seguro"] - r["diesel"]["Seguro"]),
                      ("Infraestructura", r["bev"]["Infraestructura de recarga"])]:
        pasos.append((nombre, v / k, "paso"))
    filas, acum = [], 0.0
    for nombre, v, tipo in pasos:
        if tipo == "total":
            filas.append(dict(paso=nombre, ini=0, fin=v, valor=v, tipo="Total")); acum = v
        else:
            filas.append(dict(paso=nombre, ini=acum, fin=acum + v, valor=v,
                              tipo="Encarece" if v > 0 else "Abarata")); acum += v
    filas.append(dict(paso="Eléctrico", ini=0, fin=acum, valor=acum, tipo="Total"))
    wf = pd.DataFrame(filas)
    wf["etiqueta"] = [f"{v:+.3f}".replace(".", ",") if t != "Total" else f"{v:.3f}".replace(".", ",")
                      for v, t in zip(wf["valor"], wf["tipo"])]
    wf["top"] = wf[["ini", "fin"]].max(axis=1)
    base = alt.Chart(wf).encode(x=alt.X("paso:N", sort=list(wf["paso"]), title=None, axis=alt.Axis(labelAngle=0)))
    barras = base.mark_bar(size=48).encode(
        y=alt.Y("ini:Q", title="€/km (valor actual)"), y2="fin:Q",
        color=alt.Color("tipo:N", scale=alt.Scale(domain=["Total", "Encarece", "Abarata"],
                                                  range=["#A9A9A2", "#D9534F", "#4CAF50"]), title=None),
        tooltip=["paso", alt.Tooltip("valor:Q", format=".3f")])
    etiquetas = base.mark_text(dy=-8).encode(y="top:Q", text="etiqueta:N")
    c1, c2 = st.columns([3, 2])
    with c1:
        st.altair_chart((barras + etiquetas).properties(height=380, title="Del coste diésel al eléctrico (€/km)"),
                        width="stretch")
    with c2:
        partidas = pd.DataFrame({"Diésel": r["diesel"], "Eléctrico": r["bev"]})
        partidas["Diferencia"] = partidas["Eléctrico"] - partidas["Diésel"]
        partidas.loc["TOTAL"] = partidas.sum()
        st.dataframe(partidas.map(lambda x: eur(x)), width="stretch")

    st.markdown("#### Sensibilidad")
    sens = m.escenarios_sensibilidad(pc, pv, res["km_medio"], res["cuota_publica"], res["cuota_socio"], capex_infra)
    sens["signo"] = sens["dif_eur_camion"].apply(lambda v: "Eléctrico más caro" if v > 0 else "Eléctrico más barato")
    sens["texto"] = sens["dif_eur_camion"].apply(lambda v: f"{'+' if v > 0 else '−'}{num(abs(v) / 1000)} k€")
    orden = list(sens.sort_values("dif_eur_camion", ascending=False)["escenario"])
    bs = alt.Chart(sens).encode(y=alt.Y("escenario:N", sort=orden, title=None))
    st.altair_chart((bs.mark_bar().encode(
        x=alt.X("dif_eur_camion:Q", title="Eléctrico − diésel por camión (€)"),
        color=alt.Color("signo:N", scale=alt.Scale(domain=["Eléctrico más caro", "Eléctrico más barato"],
                                                   range=["#D9534F", "#4CAF50"]), title=None),
        tooltip=["escenario", alt.Tooltip("dif_eur_camion:Q", format=",.0f")])
        + bs.mark_text(align="left", dx=4).encode(x=alt.X("dif_eur_camion:Q"), text="texto:N")
    ).properties(height=34 * len(sens)), width="stretch")
    st.caption("Cada escenario cambia una hipótesis respecto a los parámetros actuales de la barra lateral.")
