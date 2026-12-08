from __future__ import annotations

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from processing import combine_patient_files, daily_analysis, empirical_load_summary, experiment_summary, to_csv_bytes

st.set_page_config(page_title="Tablero de indicadores clave para el Departamento de Urgencias", page_icon="📊", layout="wide")

DAYS = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]
COLORS = {
    "S1": "#2F80ED", "S2": "#27AE60", "S3": "#F2C94C",
    "COLAPSA": "#EB5757", "SATURADO": "#EB5757",
    "AL LÍMITE": "#F2C94C", "ESTABLE": "#27AE60", "SIN DATOS": "#6B7280",
}

st.markdown("""
<style>
  .block-container {padding-top:1.5rem; padding-bottom:3rem;}
  [data-testid="stMetric"] {background:#111827; border:1px solid #263244; padding:14px; border-radius:14px;}
  [data-testid="stMetricLabel"] {color:#9CA3AF;}
  [data-testid="stMetricValue"] {color:#F9FAFB;}
  .status-card {padding:18px 22px; border-radius:16px; color:white; font-weight:700; font-size:1.18rem; margin:.3rem 0 1rem;}
  .lambda-card {background:#111827; border:1px solid #263244; padding:13px 8px; border-radius:12px; text-align:center;}
  .lambda-day {color:#9CA3AF; font-size:.8rem; margin-bottom:4px;}
  .lambda-value {color:#F9FAFB; font-size:1.2rem; font-weight:700;}
  .server-card {border:2px solid; padding:16px 18px; border-radius:14px; min-height:130px; background:#111827;}
  .server-title {color:#F9FAFB; font-size:1.05rem; font-weight:700;}
  .server-count {color:#F9FAFB; font-size:1.75rem; font-weight:700; margin:.25rem 0;}
  .server-state {font-size:.9rem; font-weight:800;}
  .bottleneck-card {background:#111827; border:1px solid #263244; padding:15px 18px; border-radius:14px; margin:.8rem 0 1rem; color:#F9FAFB;}
</style>
""", unsafe_allow_html=True)


def fmt_duration(value: float) -> str:
    """Convert decimal hours into hours and minutes for display."""
    if pd.isna(value):
        return "Sin datos"
    total_minutes = max(0, int(round(float(value) * 60)))
    hours, minutes = divmod(total_minutes, 60)
    if hours and minutes:
        return f"{hours} h {minutes} min"
    if hours:
        return f"{hours} h"
    return f"{minutes} min"


def make_gauge(value: float, title: str, height: int = 350) -> go.Figure:
    gauge_max = max(1.20, float(np.ceil(float(value) * 1.10 * 10) / 10))
    figure = go.Figure(go.Indicator(
        mode="gauge+number", value=float(value),
        number={"valueformat": ".3f", "font": {"size": 34}},
        title={"text": title, "font": {"size": 17}},
        gauge={
            "axis": {"range": [0, gauge_max], "tickwidth": 1, "tickcolor": "#6B7280"},
            "bar": {"color": "#F9FAFB", "thickness": .24},
            "bgcolor": "#111827", "borderwidth": 1, "bordercolor": "#263244",
            "steps": [
                {"range": [0, .98], "color": COLORS["ESTABLE"]},
                {"range": [.98, 1.02], "color": COLORS["AL LÍMITE"]},
                {"range": [1.02, gauge_max], "color": COLORS["COLAPSA"]},
            ],
            "threshold": {"line": {"color": "#FFFFFF", "width": 4}, "thickness": .8, "value": float(value)},
        },
    ))
    figure.update_layout(height=height, margin=dict(l=25, r=25, t=60, b=15))
    return figure


def server_state(load: float) -> str:
    if pd.isna(load):
        return "SIN DATOS"
    if load < .98:
        return "ESTABLE"
    if load <= 1.02:
        return "AL LÍMITE"
    return "SATURADO"


def show_server_cards(day_row: pd.Series) -> None:
    cards = st.columns(3)
    for card, server in zip(cards, ["S1", "S2", "S3"]):
        state = server_state(day_row[f"Rho {server}"])
        color = COLORS[state]
        count = int(day_row[f"Atendidos {server}"])
        card.markdown(f"""
        <div class="server-card" style="border-color:{color}">
          <div class="server-title">Servidor {server}</div>
          <div class="server-count">{count:,} atendidos</div>
          <div class="server-state" style="color:{color}">● {state}</div>
        </div>""", unsafe_allow_html=True)
    st.markdown(
        f'<div class="bottleneck-card"><b>Cuello de botella del {str(day_row["Día"]).lower()}:</b> '
        f'{day_row["Cuello de botella"]}</div>', unsafe_allow_html=True,
    )


def open_daily_detail(day_name: str) -> None:
    """Open the daily-analysis section with the requested day selected."""
    st.session_state.selected_day_name = day_name
    st.session_state.active_view = "Estado del sistema por día"


st.title("Tablero de indicadores clave para el Departamento de Urgencias")
st.caption("Red abierta sin retroalimentación · S1 → cola compartida → S2/S3")

with st.sidebar:
    st.header("Carga de datos")
    patient_files = st.file_uploader(
        "Bases de pacientes", type=["csv", "xlsx", "xls"], accept_multiple_files=True,
        help="Puedes seleccionar todos los experimentos al mismo tiempo.",
    )
    st.divider()
    st.markdown("**Regla del semáforo**")
    st.caption("Verde: menor a 0.98. Amarillo: de 0.98 a 1.02. Rojo: mayor a 1.02.")

if not patient_files:
    st.info("Sube las bases de pacientes para comenzar.")
    st.stop()

patients, file_errors = combine_patient_files(patient_files)
for error in file_errors:
    st.warning(error)
if patients.empty:
    st.error("Ningún archivo pudo procesarse.")
    st.stop()

loads = empirical_load_summary(patients)
summary = experiment_summary(patients, loads)
daily = daily_analysis(patients)
available = sorted(patients["Experimento"].unique())

with st.sidebar:
    selected = st.selectbox("Experimento detallado", available)
    compare_count = st.slider(
        "Cantidad de experimentos a comparar", min_value=1, max_value=len(available),
        value=min(10, len(available)), step=1,
    )
    compare = st.multiselect("Experimentos para comparar", available, default=available[:compare_count])

data = patients[patients["Experimento"] == selected].copy()
completed_data = data[data["Completado"]].copy()
row = summary[summary["Experimento"] == selected].iloc[0]
selected_daily = daily[daily["Experimento"] == selected].sort_values("Número_Día")

status = str(row.get("Estado_Teorico", "SIN DATOS")).upper()
bottleneck = str(row.get("Cuello_Botella", "SIN DATOS"))
st.markdown(
    f'<div class="status-card" style="background:{COLORS.get(status, COLORS["SIN DATOS"])}">'
    f'● {selected}: {status} &nbsp;·&nbsp; Cuello de botella: {bottleneck}</div>',
    unsafe_allow_html=True,
)

st.markdown("#### Lambdas analizadas")
for column, (_, day_row) in zip(st.columns(7), selected_daily.iterrows()):
    value = "—" if pd.isna(day_row["Lambda"]) else f"{day_row['Lambda']:.3f}"
    column.markdown(
        f'<div class="lambda-card"><div class="lambda-day">{day_row["Día"]}</div>'
        f'<div class="lambda-value">λ {value}</div></div>', unsafe_allow_html=True,
    )

if "selected_day_name" not in st.session_state:
    st.session_state.selected_day_name = "Lunes"
if "active_view" not in st.session_state:
    st.session_state.active_view = "Vista general"

active_view = st.radio(
    "Sección del dashboard",
    ["Vista general", "Estado del sistema por día", "Comparación", "Datos y calidad"],
    horizontal=True,
    key="active_view",
    label_visibility="collapsed",
)

if active_view == "Vista general":
    left, right = st.columns([1.15, .85])
    system_load = pd.to_numeric(pd.Series([row.get("Carga_Maxima_Semaforo", np.nan)]), errors="coerce").iloc[0]
    with left:
        if pd.notna(system_load):
            st.plotly_chart(make_gauge(system_load, "Carga máxima semanal del sistema", 380), use_container_width=True)
            st.caption("Estable: < 0.98 · Al límite: 0.98–1.02 · Colapsa: > 1.02")
        else:
            st.info("No fue posible calcular la carga del experimento.")
    with right:
        wait_cols = st.columns(2)
        wait_cols[0].metric("Espera promedio en Q1", fmt_duration(row["EsperaQ1Promedio"]))
        wait_cols[1].metric("Espera promedio en cola compartida", fmt_duration(row["EsperaCompartidaPromedio"]))
        routes = (
            completed_data[completed_data["ServidorFinal"].isin(["S2", "S3"])]["ServidorFinal"]
            .value_counts().rename_axis("Servidor").reset_index(name="Pacientes")
        )
        if not routes.empty:
            fig_route = px.pie(
                routes, names="Servidor", values="Pacientes", hole=.58,
                title="Distribución de pacientes entre S2 y S3", color="Servidor", color_discrete_map=COLORS,
            )
            fig_route.update_layout(height=300, margin=dict(l=10, r=10, t=55, b=10))
            st.plotly_chart(fig_route, use_container_width=True)

    st.subheader("Estado del sistema por día")
    st.caption("Pulsa el botón de un día para abrir directamente su análisis detallado.")
    gauge_slots = st.columns(4) + st.columns(3)
    for slot, (_, day_row) in zip(gauge_slots, selected_daily.iterrows()):
        day_name = str(day_row["Día"])
        with slot:
            if pd.notna(day_row["Carga máxima"]):
                st.plotly_chart(
                    make_gauge(day_row["Carga máxima"], day_name, 245), use_container_width=True,
                    key=f"gauge-{selected}-{day_row['Número_Día']}",
                )
                state_color = COLORS.get(day_row["Estado"], COLORS["SIN DATOS"])
                st.markdown(
                    f'<div style="text-align:center;color:{state_color};font-weight:700">● {day_row["Estado"]}</div>',
                    unsafe_allow_html=True,
                )
                st.button(
                    f"Ver detalle de {day_name}",
                    key=f"day-{selected}-{day_name}",
                    use_container_width=True,
                    on_click=open_daily_detail,
                    args=(day_name,),
                )
            else:
                st.metric(day_name, "Sin datos")

    st.subheader("Ocio del servidor")
    st.caption("El ocio semanal estimado corresponde a 1 menos la utilización de máxima demanda de cada servidor.")
    idle_cards = st.columns(3)
    for card, server in zip(idle_cards, ["S1", "S2", "S3"]):
        load = pd.to_numeric(pd.Series([row.get(f"Rho_{server}_Semaforo", np.nan)]), errors="coerce").iloc[0]
        idle = max(0.0, 1 - load) if pd.notna(load) else np.nan
        card.metric(f"Ocio estimado ({server})", "Sin datos" if pd.isna(idle) else f"{idle * 100:.1f}%")

    st.subheader("Utilización por servidor")
    utilization_rows = [
        {"Día": day_row["Día"], "Servidor": server, "Utilización": day_row[f"Rho {server}"]}
        for _, day_row in selected_daily.iterrows() for server in ["S1", "S2", "S3"]
    ]
    utilization_df = pd.DataFrame(utilization_rows)
    fig_utilization = px.line(
        utilization_df.dropna(subset=["Utilización"]), x="Día", y="Utilización", color="Servidor",
        markers=True, title="Utilización por servidor a lo largo de la semana",
        color_discrete_map={"S1": COLORS["S1"], "S2": COLORS["S2"], "S3": COLORS["S3"]},
        category_orders={"Día": DAYS},
    )
    fig_utilization.add_hline(y=.98, line_dash="dash", line_color="#9CA3AF", annotation_text="Límite estable")
    fig_utilization.add_hline(y=1.02, line_dash="dot", line_color="#EB5757", annotation_text="Colapso")
    fig_utilization.update_layout(height=360, xaxis_title="", yaxis_title="Utilización")
    st.plotly_chart(fig_utilization, use_container_width=True)

    st.subheader("Resultados generales del experimento")
    overall = st.columns(5)
    overall[0].metric("Pacientes que entraron", f"{int(row['PacientesIngresados']):,}")
    overall[1].metric("Completaron el sistema", f"{int(row['PacientesCompletados']):,}")
    overall[2].metric("Atrapados al finalizar", f"{int(row['PacientesAtrapados']):,}")
    overall[3].metric("Espera promedio", fmt_duration(row["EsperaPromedio"]))
    overall[4].metric("Servicio promedio", fmt_duration(row["ServicioPromedio"]))
    if data["Completado"].all():
        st.info(
            "Este archivo no contiene pacientes inconclusos. El valor de atrapados es 0 según los registros cargados; "
            "confirma que NetLogo exporta también a quienes permanecen dentro."
        )

if active_view == "Estado del sistema por día":
    st.subheader("Detalle del sistema por día")
    chosen_day = st.radio("Selecciona un día", DAYS, horizontal=True, key="selected_day_name")
    day_row = selected_daily[selected_daily["Día"] == chosen_day].iloc[0]
    day_status = str(day_row["Estado"])
    st.markdown(
        f'<div class="status-card" style="background:{COLORS.get(day_status, COLORS["SIN DATOS"])}">'
        f'● {chosen_day}: {day_status} &nbsp;·&nbsp; Cuello de botella: {day_row["Cuello de botella"]}</div>',
        unsafe_allow_html=True,
    )

    daily_left, daily_right = st.columns([1.05, .95])
    with daily_left:
        if pd.notna(day_row["Carga máxima"]):
            st.plotly_chart(
                make_gauge(day_row["Carga máxima"], f"Carga máxima del sistema — {chosen_day}", 360),
                use_container_width=True,
            )
        else:
            st.info("No hay datos suficientes para calcular la carga de este día.")
    with daily_right:
        counts = st.columns(3)
        counts[0].metric("Entraron", f"{int(day_row['Pacientes que entraron']):,}")
        counts[1].metric("Salieron", f"{int(day_row['Pacientes que salieron']):,}")
        counts[2].metric("Pendientes al cierre", f"{int(day_row['Pendientes al cierre']):,}")
        times = st.columns(2)
        times[0].metric("Espera promedio", fmt_duration(day_row["Espera promedio (h)"]))
        times[1].metric("Servicio promedio", fmt_duration(day_row["Servicio promedio (h)"]))
        daily_routes = pd.DataFrame({
            "Servidor": ["S2", "S3"],
            "Pacientes": [int(day_row["Atendidos S2"]), int(day_row["Atendidos S3"])],
        })
        if daily_routes["Pacientes"].sum() > 0:
            fig_routes = px.pie(
                daily_routes, names="Servidor", values="Pacientes", hole=.58,
                title=f"Distribución entre S2 y S3 — {chosen_day}", color="Servidor", color_discrete_map=COLORS,
            )
            fig_routes.update_layout(height=285, margin=dict(l=10, r=10, t=55, b=5))
            st.plotly_chart(fig_routes, use_container_width=True)

    st.subheader(f"Estado de los servidores — {chosen_day}")
    show_server_cards(day_row)

    st.subheader(f"Ocio de los servidores — {chosen_day}")
    idle_cards = st.columns(3)
    for card, server in zip(idle_cards, ["S1", "S2", "S3"]):
        idle = day_row[f"Ocio {server}"]
        card.metric(f"Ocio estimado ({server})", "Sin datos" if pd.isna(idle) else f"{idle * 100:.1f}%")

    st.subheader(f"Utilización de los servidores — {chosen_day}")
    daily_utilization = pd.DataFrame({
        "Servidor": ["S1", "S2", "S3"],
        "Utilización": [day_row["Rho S1"], day_row["Rho S2"], day_row["Rho S3"]],
    })
    fig_daily_utilization = px.bar(
        daily_utilization, x="Servidor", y="Utilización", color="Servidor", text_auto=".3f",
        color_discrete_map={"S1": COLORS["S1"], "S2": COLORS["S2"], "S3": COLORS["S3"]},
    )
    fig_daily_utilization.add_hline(y=.98, line_dash="dash", line_color="#9CA3AF", annotation_text="Límite estable")
    fig_daily_utilization.add_hline(y=1.02, line_dash="dot", line_color="#EB5757", annotation_text="Colapso")
    fig_daily_utilization.update_layout(height=340, showlegend=False, yaxis_title="Utilización", xaxis_title="")
    st.plotly_chart(fig_daily_utilization, use_container_width=True)
    st.caption("Pendientes al cierre cuenta a quienes entraron ese día y continuaban dentro del sistema a las 12:00 a.m.")

if active_view == "Comparación":
    comparison = summary[summary["Experimento"].isin(compare)].copy() if compare else summary.copy()
    if comparison.empty:
        st.info("Selecciona al menos un experimento.")
    else:
        fig_compare = px.bar(
            comparison, x="Experimento", y="TiempoSistemaPromedio", color="Estado_Teorico",
            title="Tiempo promedio en el sistema por experimento", color_discrete_map=COLORS,
        )
        fig_compare.update_layout(yaxis_title="Horas", xaxis_title="")
        st.plotly_chart(fig_compare, use_container_width=True)
        display_cols = [
            "Experimento", "Estado_Teorico", "Cuello_Botella", "PacientesIngresados",
            "PacientesCompletados", "PacientesAtrapados", "EsperaPromedio",
            "ServicioPromedio", "TiempoSistemaPromedio", "Carga_Maxima_Semaforo",
        ]
        comparison_display = comparison[display_cols].copy()
        comparison_display["Espera promedio"] = comparison_display["EsperaPromedio"].map(fmt_duration)
        comparison_display["Servicio promedio"] = comparison_display["ServicioPromedio"].map(fmt_duration)
        comparison_display["Tiempo promedio en sistema"] = comparison_display["TiempoSistemaPromedio"].map(fmt_duration)
        comparison_display = comparison_display.drop(columns=["EsperaPromedio", "ServicioPromedio", "TiempoSistemaPromedio"])
        st.dataframe(comparison_display, use_container_width=True, hide_index=True)

if active_view == "Datos y calidad":
    quality = st.columns(4)
    quality[0].metric("Archivos válidos", patients["ArchivoOrigen"].nunique())
    quality[1].metric("Registros cargados", f"{len(patients):,}")
    quality[2].metric("Experimentos", summary["Experimento"].nunique())
    quality[3].metric("Registros inconclusos", f"{(~patients['Completado']).sum():,}")

    daily_display = selected_daily[[
        "Día", "Lambda", "Pacientes que entraron", "Pacientes que salieron", "Pendientes al cierre",
        "Espera promedio (h)", "Servicio promedio (h)", "Atendidos S1", "Atendidos S2", "Atendidos S3",
        "Estado", "Cuello de botella",
    ]].copy()
    daily_display["Espera promedio"] = daily_display["Espera promedio (h)"].map(fmt_duration)
    daily_display["Servicio promedio"] = daily_display["Servicio promedio (h)"].map(fmt_duration)
    daily_display = daily_display.drop(columns=["Espera promedio (h)", "Servicio promedio (h)"])
    daily_display["Lambda"] = daily_display["Lambda"].round(3)
    st.subheader("Resumen diario")
    st.dataframe(daily_display, use_container_width=True, hide_index=True)

    st.subheader("Base de pacientes")
    st.dataframe(data, use_container_width=True, hide_index=True)
    st.download_button("Descargar pacientes consolidados", to_csv_bytes(patients), "pacientes_consolidados.csv", "text/csv")
    st.download_button("Descargar análisis diario", to_csv_bytes(selected_daily), f"analisis_diario_{selected}.csv", "text/csv")
    st.download_button("Descargar resumen de experimentos", to_csv_bytes(summary), "resumen_experimentos.csv", "text/csv")
