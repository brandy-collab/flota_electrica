"""Motor de cálculo: simulación de trayectos con recarga y coste total de propiedad (TCO)
para una flota de tractoras eléctricas con base en Sevilla.

Todas las cifras por defecto son hipótesis de trabajo; se pueden cambiar desde la app.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field, replace

import pandas as pd

# --------------------------------------------------------------------------------------
# Parámetros
# --------------------------------------------------------------------------------------

PAUSA_H = 0.75          # 45 min tras 4 h 30 (Reglamento CE 561/2006)
MAX_SEG_H = 4.5
DESCANSO_H = 11.0


@dataclass
class ParamsVehiculo:
    velocidad: float = 75.0          # km/h medios
    bateria: float = 600.0           # kWh utilizables
    soc_salida: float = 0.90         # fracción al salir del depósito
    soc_min: float = 0.10            # reserva mínima en cualquier punto
    soc_max_ruta: float = 0.80       # carga objetivo habitual en ruta
    kwh_km: float = 1.15             # consumo medio
    max_ccs_kw: float = 400.0        # potencia máx. que admite el camión en CCS
    max_mcs_kw: float = 750.0        # potencia máx. que admite el camión en MCS
    maniobra_min: float = 6.0        # min por parada (maniobra, conexión, pago)
    max_dia_h: float = 9.0           # conducción diaria (9 h; 10 h dos veces/semana)
    km_relevo: float = 530.0         # km del hub de relevo (Madrid)
    relevo_min: float = 20.0         # min para cambiar de tractora en el relevo


@dataclass
class ParamsCoste:
    horizonte: int = 5
    tasa: float = 0.06
    dias_ano: int = 250
    precio_bev: float = 265_000
    precio_diesel: float = 120_000
    ayuda_bev: float = 0.0           # fracción del precio
    residual_bev: float = 0.30
    residual_diesel: float = 0.35
    gasoleo_eur_l: float = 1.40      # neto, sin IVA
    l_100km: float = 30.0
    adblue_eur_km: float = 0.015
    elec_deposito: float = 0.14      # €/kWh
    elec_socio: float = 0.22         # €/kWh en bases de socios/clientes
    elec_publica: float = 0.34       # €/kWh red pública
    mant_diesel_km: float = 0.12
    mant_bev_km: float = 0.085
    seguro_diesel: float = 5_000
    seguro_bev: float = 8_000
    vida_infra: int = 12
    credito_energia_ano: float = 0.0  # €/camión/año (p. ej. créditos RED III)
    n_camiones: int = 50


# --------------------------------------------------------------------------------------
# Datos por defecto
# --------------------------------------------------------------------------------------

ESTADOS = ["propio", "operativo", "previsto", "propuesto"]
ESCENARIOS_RED = {
    "Hoy (nov. 2026)": ["propio", "operativo"],
    "Prevista 2027": ["propio", "operativo", "previsto"],
    "Propuesta (MCS en huecos)": ["propio", "operativo", "previsto", "propuesto"],
}


def cargadores_por_defecto() -> pd.DataFrame:
    """km = distancia desde Sevilla a lo largo del corredor."""
    filas = [
        # corredor, km, nombre, kW, MCS, estado
        ("A-4", 185, "Montoro A-4 (CCS 350 kW)", 350, False, "previsto"),
        ("A-4", 185, "Montoro A-4 (MCS)", 1000, True, "propuesto"),
        ("A-4", 335, "Valdepeñas–Manzanares", 1000, True, "propuesto"),
        ("A-4", 530, "Hub propio Madrid", 1000, True, "propio"),
        ("A-92/A-7", 320, "Guadix–Baza", 1000, True, "propuesto"),
        ("A-92/A-7", 505, "Sangonera la Seca (Murcia)", 1440, True, "operativo"),
        ("A-92/A-7", 585, "San Isidro (Alicante)", 600, False, "operativo"),
        ("A-92/A-7", 645, "Ribarroja (Valencia)", 600, False, "previsto"),
        ("A-66", 330, "Cáceres–Plasencia", 1000, True, "propuesto"),
        ("Madrid-Zaragoza-Barcelona", 730, "Cetina A-2", 360, False, "operativo"),
        ("Madrid-Zaragoza-Barcelona", 760, "Calatayud A-2", 350, False, "previsto"),
        ("Madrid-Zaragoza-Barcelona", 840, "PlaZa Zaragoza", 1000, True, "previsto"),
        ("Madrid-Bilbao", 770, "Burgos A-1", 1000, True, "propuesto"),
    ]
    return pd.DataFrame(filas, columns=["corredor", "km", "nombre", "kW", "MCS", "estado"])


def rutas_por_defecto() -> pd.DataFrame:
    filas = [
        # destino, km, corredores (separados por ;), camiones, esquema
        ("Málaga", 205, "", 5, "ida y vuelta en el día"),
        ("Granada", 250, "", 3, "ida y vuelta en el día"),
        ("Madrid", 530, "A-4", 12, "un sentido por día"),
        ("Murcia", 520, "A-92/A-7", 4, "un sentido por día"),
        ("Alicante", 600, "A-92/A-7", 3, "un sentido por día"),
        ("Valladolid", 590, "A-66", 3, "un sentido por día"),
        ("Valencia", 655, "A-92/A-7", 5, "un sentido por día"),
        ("Zaragoza", 845, "A-4;Madrid-Zaragoza-Barcelona", 4, "relevo en Madrid"),
        ("Bilbao", 930, "A-4;Madrid-Bilbao", 4, "relevo en Madrid"),
        ("Barcelona", 1150, "A-4;Madrid-Zaragoza-Barcelona", 7, "relevo en Madrid"),
    ]
    return pd.DataFrame(filas, columns=["destino", "km", "corredores", "camiones", "esquema"])


def infra_por_defecto() -> pd.DataFrame:
    filas = [
        ("Sevilla: 24 cargadores 150–180 kW", 1_320_000, True),
        ("Sevilla: 1 cargador MCS ~1 MW", 450_000, True),
        ("Sevilla: acometida y centro de transformación 3–5 MW", 900_000, True),
        ("Madrid: hub de relevo (10 × 180 kW + 1 MCS + acometida)", 1_400_000, True),
        ("Sevilla: batería estacionaria 2 MWh", 500_000, False),
        ("Sevilla: fotovoltaica 1,5 MWp", 900_000, False),
        ("Sevilla: segundo MCS", 450_000, False),
    ]
    return pd.DataFrame(filas, columns=["elemento", "capex_eur", "incluir"])


ESQUEMAS = ["ida y vuelta en el día", "un sentido por día", "relevo en Madrid"]


# --------------------------------------------------------------------------------------
# Selección de cargadores por ruta y escenario
# --------------------------------------------------------------------------------------

def cargadores_ruta(cargadores: pd.DataFrame, corredores: str, km_ruta: float,
                    estados: list[str], forzar_ccs_propuestos: bool = False) -> list[tuple]:
    """Devuelve [(km, nombre, kW, mcs)] de los corredores de la ruta, antes del destino.
    Si hay varios en el mismo km, se queda con el de más potencia."""
    cors = [c.strip() for c in str(corredores or "").split(";") if c.strip()]
    if not cors:
        return []
    df = cargadores[cargadores["corredor"].isin(cors) & cargadores["estado"].isin(estados)].copy()
    df = df[(df["km"] > 0) & (df["km"] < km_ruta)]
    if forzar_ccs_propuestos:
        m = df["estado"] == "propuesto"
        df.loc[m, "kW"] = df.loc[m, "kW"].clip(upper=400)
        df.loc[m, "MCS"] = False
    df = df.sort_values(["km", "kW"], ascending=[True, False]).drop_duplicates("km")
    return [(float(r.km), str(r.nombre), float(r.kW), bool(r.MCS)) for r in df.itertuples()]


# --------------------------------------------------------------------------------------
# Simulación de un trayecto
# --------------------------------------------------------------------------------------

def t_carga(e_ini: float, e_fin: float, p_cargador: float, mcs: bool, pv: ParamsVehiculo) -> float:
    """Horas para pasar de e_ini a e_fin kWh. Potencia plena hasta 80 %, mitad de 80 a 90 %."""
    if e_fin <= e_ini:
        return 0.0
    p = min(p_cargador, pv.max_mcs_kw if mcs else pv.max_ccs_kw) * 0.95
    corte = 0.80 * pv.bateria
    h = 0.0
    a, b = e_ini, min(e_fin, corte)
    if b > a:
        h += (b - a) / p
    a, b = max(e_ini, corte), e_fin
    if b > a:
        h += (b - a) / (p * 0.5)
    return h


def simular(km_ruta: float, cargadores: list[tuple], pv: ParamsVehiculo, diesel: bool = False) -> dict:
    """Trayecto de ida con un conductor. Devuelve tiempos, paradas y segmentos para el cronograma.
    Pausa de 45 min tras 4 h 30 (fraccionable 15 + 30); jornada máx. pv.max_dia_h; descanso de 11 h."""
    TOL = 1e-6
    BAT, V = pv.bateria, pv.velocidad
    SOC_MIN, SOC_MAX_RUTA = pv.soc_min * BAT, pv.soc_max_ruta * BAT
    OVER = pv.maniobra_min / 60
    pts = sorted(cargadores, key=lambda c: c[0]) + [(km_ruta, "Destino", 0.0, False)]
    pos, e, t = 0.0, pv.soc_salida * BAT, 0.0
    seg = dia = 0.0
    parcial = False
    tc_tot = tp_tot = td_tot = tx_tot = 0.0
    paradas, segmentos = [], []
    viable, soc_min_vista = True, e
    i = 0

    def conducir(km):
        nonlocal pos, t, tc_tot, seg, dia, e, viable, soc_min_vista
        h = km / V
        segmentos.append(dict(tipo="Conducción", ini=t, fin=t + h, nota=f"{pos:.0f}–{pos + km:.0f} km"))
        pos += km; t += h; tc_tot += h; seg += h; dia += h
        if not diesel:
            e -= km * pv.kwh_km
            soc_min_vista = min(soc_min_vista, e)
            if e < SOC_MIN - TOL:
                viable = False

    def parada(tipo, dur, lugar, kwh=0.0, pausa_h=0.0):
        nonlocal t, tp_tot, tx_tot
        segmentos.append(dict(tipo=tipo, ini=t, fin=t + dur, nota=f"{lugar}" + (f", {kwh:.0f} kWh" if kwh else "")))
        paradas.append(dict(km=round(pos), lugar=lugar, minutos=round(dur * 60), kwh=round(kwh), tipo=tipo))
        t += dur
        tp_tot += pausa_h
        tx_tot += max(0.0, dur - pausa_h) if tipo == "Carga" else 0.0

    while pos < km_ruta - TOL:
        nxt = pts[i]
        dist = nxt[0] - pos
        lim_h = min(MAX_SEG_H - seg, pv.max_dia_h - dia)
        if dist / V > lim_h + TOL:
            conducir(lim_h * V)
            if dia >= pv.max_dia_h - TOL:
                td_tot_add = DESCANSO_H
                segmentos.append(dict(tipo="Descanso diario", ini=t, fin=t + td_tot_add, nota="área sin cargador"))
                paradas.append(dict(km=round(pos), lugar="Descanso diario (sin cargador)", minutos=660, kwh=0, tipo="Descanso diario"))
                t += td_tot_add; td_tot += td_tot_add
                seg = dia = 0.0; parcial = False
            else:
                d = 0.5 if parcial else PAUSA_H
                parada("Pausa sin carga", d, "Pausa en área de descanso", 0.0, d)
                seg = 0.0; parcial = False
            continue
        conducir(dist)
        i += 1
        if nxt[1] == "Destino":
            break
        _, nombre, kw, mcs = nxt
        sig = pts[i]
        h_sig = (sig[0] - pos) / V
        es_hub = "hub" in nombre.lower() or "propio" in nombre.lower()
        if diesel and not es_hub:
            continue
        # descanso diario en este punto si el siguiente queda fuera de la jornada
        if dia + h_sig > pv.max_dia_h + TOL:
            carga = 0.0
            if not diesel:
                carga = max(0.0, 0.9 * BAT - e)
                e = max(e, 0.9 * BAT)
            segmentos.append(dict(tipo="Descanso diario", ini=t, fin=t + DESCANSO_H,
                                  nota=f"{nombre}" + (f", carga nocturna {carga:.0f} kWh" if carga else "")))
            paradas.append(dict(km=round(pos), lugar=f"Descanso diario en {nombre}", minutos=660, kwh=round(carga), tipo="Descanso diario"))
            t += DESCANSO_H; td_tot += DESCANSO_H
            seg = dia = 0.0; parcial = False
            continue
        if diesel:
            continue
        e_sig = (sig[0] - pos) * pv.kwh_km
        e_dest = (km_ruta - pos) * pv.kwh_km
        falta = e - e_sig < SOC_MIN - TOL
        toca = seg + h_sig > MAX_SEG_H + TOL and seg >= 2.0
        if not (falta or toca):
            continue
        objetivo = min(e_dest + SOC_MIN, SOC_MAX_RUTA)
        if objetivo < e_sig + SOC_MIN:
            objetivo = min(e_sig + SOC_MIN, 0.9 * BAT)
        tcarga = t_carga(e, objetivo, kw, mcs, pv) + OVER if objetivo > e + TOL else 0.0
        if toca and h_sig <= MAX_SEG_H + TOL:
            dur = max(tcarga, 0.5 if parcial else PAUSA_H)
            pausa_h = min(dur, 0.5 if parcial else PAUSA_H)
            seg = 0.0; parcial = False
        elif not parcial:
            dur = max(tcarga, 0.25); pausa_h = 0.25; parcial = True
        else:
            dur = tcarga; pausa_h = 0.0
        carga = max(0.0, objetivo - e)
        e = max(e, objetivo)
        parada("Carga" if carga > 0 else "Pausa sin carga", dur, nombre, carga, pausa_h)

    return dict(horas=t, conduccion=tc_tot, pausas=tp_tot, espera_carga=tx_tot, descanso=td_tot,
                paradas=paradas, segmentos=segmentos, viable=viable,
                soc_llegada=None if diesel else e / BAT * 100,
                soc_minimo=None if diesel else soc_min_vista / BAT * 100)


def simular_relevo(km_ruta: float, cargadores: list[tuple], pv: ParamsVehiculo, diesel: bool = False) -> dict:
    """Relevo en el hub: tramo 1 hasta pv.km_relevo, cambio de tractora cargada, tramo 2."""
    kr = pv.km_relevo
    c1 = [c for c in cargadores if c[0] < kr]
    c2 = [(c[0] - kr, c[1], c[2], c[3]) for c in cargadores if c[0] > kr]
    s1 = simular(kr, c1, pv, diesel)
    s2 = simular(km_ruta - kr, c2, pv, diesel)
    cambio = pv.relevo_min / 60
    segs = list(s1["segmentos"])
    segs.append(dict(tipo="Relevo", ini=s1["horas"], fin=s1["horas"] + cambio, nota="Cambio de tractora en el hub"))
    off = s1["horas"] + cambio
    for s in s2["segmentos"]:
        segs.append(dict(tipo=s["tipo"], ini=s["ini"] + off, fin=s["fin"] + off,
                         nota=s["nota"].replace(" km", " km (tramo 2)") if s["tipo"] == "Conducción" else s["nota"]))
    par = s1["paradas"] + [dict(km=round(kr), lugar="Relevo en hub", minutos=round(cambio * 60), kwh=0, tipo="Relevo")] + \
        [dict(p, km=p["km"] + round(kr)) for p in s2["paradas"]]
    return dict(horas=off + s2["horas"], conduccion=s1["conduccion"] + s2["conduccion"],
                pausas=s1["pausas"] + s2["pausas"], espera_carga=s1["espera_carga"] + s2["espera_carga"],
                descanso=s1["descanso"] + s2["descanso"], paradas=par, segmentos=segs,
                viable=s1["viable"] and s2["viable"],
                soc_llegada=s2["soc_llegada"],
                soc_minimo=None if diesel else min(s1["soc_minimo"], s2["soc_minimo"]))


def tabla_tiempos(rutas: pd.DataFrame, cargadores: pd.DataFrame, pv: ParamsVehiculo,
                  forzar_ccs: bool = False, incluir_relevo: bool = True) -> pd.DataFrame:
    """Tiempo de ida por ruta: diésel y eléctrico en cada escenario de red."""
    filas = []
    hubs = cargadores[cargadores["estado"] == "propio"]
    for r in rutas.itertuples():
        variantes = [("directo", False)]
        if incluir_relevo and r.esquema == "relevo en Madrid" and r.km > pv.km_relevo:
            variantes.append(("relevo", True))
        for nombre_var, relevo in variantes:
            fn = simular_relevo if relevo else simular
            hubs_r = cargadores_ruta(hubs, r.corredores, r.km, ["propio"])
            d = fn(r.km, hubs_r, pv, diesel=True)
            fila = dict(destino=r.destino + (" (relevo)" if relevo else ""), km=r.km, diesel_h=d["horas"])
            for esc, estados in ESCENARIOS_RED.items():
                cs = cargadores_ruta(cargadores, r.corredores, r.km, estados, forzar_ccs)
                s = fn(r.km, cs, pv)
                fila[esc] = s["horas"] if s["viable"] else None
            filas.append(fila)
    return pd.DataFrame(filas)


def hm(h: float | None) -> str:
    if h is None or (isinstance(h, float) and math.isnan(h)):
        return "No viable"
    m = round(h * 60)
    return f"{m // 60} h {m % 60:02d} min"


# --------------------------------------------------------------------------------------
# Flota y coste total
# --------------------------------------------------------------------------------------

def plan_flota(rutas: pd.DataFrame, pv: ParamsVehiculo, pc: ParamsCoste) -> tuple[pd.DataFrame, dict]:
    """Km y energía por ruta, y reparto de la energía por lugar de carga."""
    util = (pv.soc_salida - pv.soc_min) * pv.bateria
    filas = []
    for r in rutas.itertuples():
        if r.esquema == "ida y vuelta en el día":
            km_dia = 2 * r.km
        elif r.esquema == "un sentido por día":
            km_dia = r.km
        else:
            km_dia = min(600.0, r.km)     # tramo medio diario en esquema de relevo
        kwh_dia = km_dia * pv.kwh_km
        kwh_ruta = max(0.0, kwh_dia - util)
        noche = kwh_dia - kwh_ruta
        if r.esquema == "un sentido por día" and "Madrid" not in r.destino:
            socio = noche * 0.5
        elif r.esquema == "relevo en Madrid":
            socio = noche * 0.25
        else:
            socio = 0.0
        filas.append(dict(destino=r.destino, km=r.km, camiones=int(r.camiones), esquema=r.esquema,
                          km_dia=km_dia, kwh_dia=kwh_dia, kwh_en_ruta=kwh_ruta,
                          horas_conduccion=km_dia / pv.velocidad,
                          km_ano=km_dia * pc.dias_ano,
                          kwh_ano_flota=kwh_dia * pc.dias_ano * r.camiones,
                          kwh_ruta_ano_flota=kwh_ruta * pc.dias_ano * r.camiones,
                          kwh_socio_ano_flota=socio * pc.dias_ano * r.camiones))
    df = pd.DataFrame(filas)
    n = max(1, int(df["camiones"].sum())) if len(df) else 1
    e_tot = float(df["kwh_ano_flota"].sum()) if len(df) else 0.0
    res = dict(
        camiones=n,
        km_total=float((df["km_ano"] * df["camiones"]).sum()) if len(df) else 0.0,
        km_medio=float((df["km_ano"] * df["camiones"]).sum() / n) if len(df) else 0.0,
        energia_kwh=e_tot,
        cuota_publica=float(df["kwh_ruta_ano_flota"].sum() / e_tot) if e_tot else 0.0,
        cuota_socio=float(df["kwh_socio_ano_flota"].sum() / e_tot) if e_tot else 0.0,
    )
    res["cuota_deposito"] = 1 - res["cuota_publica"] - res["cuota_socio"]
    return df, res


def tco(pc: ParamsCoste, pv: ParamsVehiculo, km_ano: float, cuota_pub: float, cuota_soc: float,
        infra_capex: float) -> dict:
    """Coste total por camión en valor actual. Devuelve partidas y totales."""
    af = sum(1 / (1 + pc.tasa) ** y for y in range(1, pc.horizonte + 1))
    desc_fin = 1 / (1 + pc.tasa) ** pc.horizonte
    crf = pc.tasa / (1 - (1 + pc.tasa) ** -pc.vida_infra)
    km_pv = km_ano * af
    cs = min(cuota_soc, 1 - cuota_pub)
    precio_kwh = (1 - cuota_pub - cs) * pc.elec_deposito + cuota_pub * pc.elec_publica + cs * pc.elec_socio
    d = {
        "Compra": pc.precio_diesel,
        "Valor residual": -pc.residual_diesel * pc.precio_diesel * desc_fin,
        "Energía": km_pv * (pc.l_100km / 100 * pc.gasoleo_eur_l + pc.adblue_eur_km),
        "Mantenimiento": km_pv * pc.mant_diesel_km,
        "Seguro": pc.seguro_diesel * af,
        "Infraestructura de recarga": 0.0,
    }
    b = {
        "Compra": pc.precio_bev * (1 - pc.ayuda_bev),
        "Valor residual": -pc.residual_bev * pc.precio_bev * desc_fin,
        "Energía": km_pv * pv.kwh_km * precio_kwh - pc.credito_energia_ano * af,
        "Mantenimiento": km_pv * pc.mant_bev_km,
        "Seguro": pc.seguro_bev * af,
        "Infraestructura de recarga": infra_capex / max(1, pc.n_camiones) * crf * af,
    }
    td, tb = sum(d.values()), sum(b.values())
    return dict(diesel=d, bev=b, total_diesel=td, total_bev=tb, dif=tb - td,
                eur_km_diesel=td / km_pv if km_pv else 0, eur_km_bev=tb / km_pv if km_pv else 0,
                km_pv=km_pv, precio_kwh=precio_kwh)


def escenarios_sensibilidad(pc: ParamsCoste, pv: ParamsVehiculo, km_ano: float, cuota_pub: float,
                            cuota_soc: float, infra: float) -> pd.DataFrame:
    def run(pc2=None, pv2=None, cp=None, cs=None, km=None):
        return tco(pc2 or pc, pv2 or pv, km or km_ano, cuota_pub if cp is None else cp,
                   cuota_soc if cs is None else cs, infra)["dif"]
    casos = [
        ("Escenario actual", run()),
        (f"Mantener {pc.horizonte + 3} años (residual −15 pp)", run(replace(pc, horizonte=pc.horizonte + 3,
            residual_bev=max(0, pc.residual_bev - 0.15), residual_diesel=max(0, pc.residual_diesel - 0.15)))),
        ("Toda la energía en depósito propio", run(cp=0.0, cs=0.0)),
        ("Toda la recarga a tarifa pública", run(cp=1.0, cs=0.0)),
        ("Recarga pública +0,11 y socio +0,08 €/kWh", run(replace(pc, elec_publica=pc.elec_publica + 0.11,
                                                                  elec_socio=pc.elec_socio + 0.08))),
        ("Gasóleo +0,20 €/l", run(replace(pc, gasoleo_eur_l=pc.gasoleo_eur_l + 0.20))),
        ("Gasóleo −0,20 €/l", run(replace(pc, gasoleo_eur_l=pc.gasoleo_eur_l - 0.20))),
        ("Consumo +0,15 kWh/km", run(pv2=replace(pv, kwh_km=pv.kwh_km + 0.15))),
        ("Tractora 55.000 € más barata", run(replace(pc, precio_bev=pc.precio_bev - 55_000))),
        ("Ayuda del 30 % a la compra", run(replace(pc, ayuda_bev=0.30))),
        ("Crédito renovable 3.800 €/año", run(replace(pc, credito_energia_ano=3_800))),
        ("Ayuda 30 % + crédito + depósito a 0,10 €/kWh", run(replace(pc, ayuda_bev=0.30, credito_energia_ano=3_800,
                                                                     elec_deposito=0.10))),
    ]
    return pd.DataFrame(casos, columns=["escenario", "dif_eur_camion"])


def equilibrio_gasoleo(pc: ParamsCoste, pv: ParamsVehiculo, km_ano, cp, cs, infra) -> float | None:
    for c in range(80, 300):
        p = c / 100
        if tco(replace(pc, gasoleo_eur_l=p), pv, km_ano, cp, cs, infra)["dif"] <= 0:
            return p
    return None


def equilibrio_km(pc: ParamsCoste, pv: ParamsVehiculo, cp, cs, infra) -> float | None:
    for km in range(40_000, 300_001, 2_500):
        if tco(pc, pv, km, cp, cs, infra)["dif"] <= 0:
            return km
    return None
