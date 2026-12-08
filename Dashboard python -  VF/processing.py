from __future__ import annotations

import io
import re
from pathlib import Path
from typing import Iterable

import numpy as np
import pandas as pd


REQUIRED_COLUMNS = {
    "IdPaciente", "DiaSimulado", "LambdaDia", "EntradaSistema",
    "EsperaQ1", "ServicioS1", "SalidaSistema",
    "EsperaQ2", "ServicioS2", "EsperaQ3", "ServicioS3",
}

NUMERIC_COLUMNS = [
    "IdPaciente", "DiaSimulado", "LambdaDia", "EntradaSistema",
    "LlegadaQ1", "EsperaQ1", "SalidaQ1", "LlegadaS1", "ServicioS1", "SalidaS1",
    "LlegadaQ2", "EsperaQ2", "SalidaQ2", "LlegadaS2", "ServicioS2", "SalidaS2",
    "LlegadaQ3", "EsperaQ3", "SalidaQ3", "LlegadaS3", "ServicioS3", "SalidaS3",
    "SalidaSistema",
]


def experiment_id_from_name(filename: str, fallback: int = 1) -> str:
    """Extract EXP-001 from common NetLogo export names."""
    stem = Path(filename).stem
    explicit = re.search(r"EXP[-_ ]?(\d+)", stem, re.IGNORECASE)
    if explicit:
        number = int(explicit.group(1))
    else:
        database_number = re.search(r"(?:database|experimento)[-_ ]?(\d+)", stem, re.IGNORECASE)
        any_number = re.search(r"(\d+)", stem)
        match = database_number or any_number
        number = int(match.group(1)) if match else fallback
    return f"EXP-{number:03d}"


def read_patient_file(file_obj, fallback: int = 1) -> pd.DataFrame:
    name = getattr(file_obj, "name", str(file_obj))
    suffix = Path(name).suffix.lower()
    if hasattr(file_obj, "seek"):
        file_obj.seek(0)
    if suffix == ".csv":
        df = pd.read_csv(file_obj)
    elif suffix in {".xlsx", ".xls"}:
        df = pd.read_excel(file_obj)
    else:
        raise ValueError(f"Formato no compatible: {name}")

    df.columns = [str(c).strip() for c in df.columns]
    missing = sorted(REQUIRED_COLUMNS - set(df.columns))
    if missing:
        raise ValueError(f"{name}: faltan columnas requeridas: {', '.join(missing)}")

    for col in NUMERIC_COLUMNS:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")
        else:
            df[col] = np.nan

    exp_id = experiment_id_from_name(name, fallback)
    df.insert(0, "Experimento", exp_id)
    df.insert(1, "ArchivoOrigen", Path(name).name)
    df["Completado"] = df["SalidaSistema"].notna()
    df["ServidorFinal"] = np.select(
        [
            df["LlegadaS2"].notna() | df["ServicioS2"].notna(),
            df["LlegadaS3"].notna() | df["ServicioS3"].notna(),
        ],
        ["S2", "S3"],
        default="Pendiente",
    )
    df["EsperaColaCompartida"] = df[["EsperaQ2", "EsperaQ3"]].sum(axis=1, min_count=1).fillna(0)
    df["EsperaTotal"] = df["EsperaQ1"].fillna(0) + df["EsperaColaCompartida"]
    df["ServicioFinal"] = df[["ServicioS2", "ServicioS3"]].sum(axis=1, min_count=1)
    df["ServicioTotal"] = df["ServicioS1"].fillna(0) + df["ServicioFinal"].fillna(0)
    df["TiempoSistema"] = df["SalidaSistema"] - df["EntradaSistema"]
    df["DiaEntrada"] = np.floor(df["EntradaSistema"] / 24).astype("Int64") + 1
    df["DiaEntrada"] = df["DiaEntrada"].clip(lower=1, upper=7)
    df["DiaSalida"] = np.floor(df["SalidaSistema"] / 24).astype("Int64") + 1
    df["DiaSalida"] = df["DiaSalida"].clip(lower=1, upper=7)
    return df


def combine_patient_files(files: Iterable) -> tuple[pd.DataFrame, list[str]]:
    frames, errors = [], []
    for index, file_obj in enumerate(files, start=1):
        try:
            frames.append(read_patient_file(file_obj, index))
        except Exception as exc:  # show every invalid file without blocking valid uploads
            errors.append(str(exc))
    if not frames:
        return pd.DataFrame(), errors
    return pd.concat(frames, ignore_index=True), errors


def read_design_file(file_obj) -> pd.DataFrame:
    if hasattr(file_obj, "seek"):
        file_obj.seek(0)
    excel = pd.ExcelFile(file_obj)
    sheet = "Diseno_147" if "Diseno_147" in excel.sheet_names else excel.sheet_names[0]
    design = pd.read_excel(excel, sheet_name=sheet)
    design.columns = [str(c).strip() for c in design.columns]
    if "Experimento" not in design.columns:
        raise ValueError("La matriz debe contener la columna Experimento.")
    design["Experimento"] = design["Experimento"].astype(str).str.upper().str.strip()
    design = classify_design_status(design)
    return design


def classify_design_status(design: pd.DataFrame, tolerance: float = 0.02) -> pd.DataFrame:
    """Replicate the NetLogo traffic-light rule with a ±2% boundary.

    Stable: maximum utilization < 0.98
    Limit:  0.98 <= maximum utilization <= 1.02
    Collapse: maximum utilization > 1.02
    """
    result = design.copy()
    lambda_cols = [f"Lambda_D{i}" for i in range(1, 8)]
    required = set(lambda_cols + ["Servicio_S1_ticks", "Servicio_S2_ticks", "Servicio_S3_ticks"])
    if not required.issubset(result.columns):
        return result

    for col in required:
        result[col] = pd.to_numeric(result[col], errors="coerce")
    lambda_max = result[lambda_cols].max(axis=1)
    t1 = result["Servicio_S1_ticks"]
    t2 = result["Servicio_S2_ticks"]
    t3 = result["Servicio_S3_ticks"]
    mu2 = 1 / t2
    mu3 = 1 / t3
    probability_s2 = mu2 / (mu2 + mu3)
    rho1 = lambda_max * t1
    rho2 = lambda_max * probability_s2 * t2
    rho3 = lambda_max * (1 - probability_s2) * t3
    maximum_load = pd.concat([rho1, rho2, rho3], axis=1).max(axis=1)

    if "Estado_Teorico" in result.columns:
        result["Estado_Teorico_Original"] = result["Estado_Teorico"]
    result["Probabilidad_Ruta_S2"] = probability_s2
    result["Rho_S1_Semaforo"] = rho1
    result["Rho_S2_Semaforo"] = rho2
    result["Rho_S3_Semaforo"] = rho3
    result["Carga_Maxima_Semaforo"] = maximum_load
    result["Estado_Teorico"] = np.select(
        [maximum_load < (1 - tolerance), maximum_load <= (1 + tolerance)],
        ["ESTABLE", "AL LÍMITE"],
        default="COLAPSA",
    )
    return result


def experiment_summary(patients: pd.DataFrame, design: pd.DataFrame | None = None) -> pd.DataFrame:
    if patients.empty:
        return pd.DataFrame()
    rows = []
    for exp_id, data in patients.groupby("Experimento", sort=True):
        completed_data = data[data["Completado"]].copy()
        route_counts = completed_data["ServidorFinal"].value_counts()
        attended_s1 = data.loc[data["SalidaS1"].notna(), "IdPaciente"].nunique()
        attended_s2 = data.loc[data["SalidaS2"].notna(), "IdPaciente"].nunique()
        attended_s3 = data.loc[data["SalidaS3"].notna(), "IdPaciente"].nunique()
        entered = data["IdPaciente"].nunique()
        completed = completed_data["IdPaciente"].nunique()
        trapped = max(entered - completed, 0)
        max_observed_id = int(data["IdPaciente"].max()) if data["IdPaciente"].notna().any() else completed
        missing_before_max = max(max_observed_id - data["IdPaciente"].nunique(), 0)
        rows.append({
            "Experimento": exp_id,
            "PacientesIngresados": entered,
            "PacientesCompletados": completed,
            "PacientesAtrapados": trapped,
            "MaxIdObservado": max_observed_id,
            "FaltantesAntesMaxId": missing_before_max,
            "EsperaPromedio": completed_data["EsperaTotal"].mean(),
            "EsperaQ1Promedio": completed_data["EsperaQ1"].mean(),
            "EsperaCompartidaPromedio": completed_data["EsperaColaCompartida"].mean(),
            "TiempoSistemaPromedio": completed_data["TiempoSistema"].mean(),
            "TiempoSistemaP95": completed_data["TiempoSistema"].quantile(0.95),
            "ServicioPromedio": completed_data["ServicioTotal"].mean(),
            "ServicioS1PromedioEmp": data["ServicioS1"].mean(),
            "ServicioS2PromedioEmp": data["ServicioS2"].mean(),
            "ServicioS3PromedioEmp": data["ServicioS3"].mean(),
            "AtendidosS1": int(attended_s1),
            "AtendidosS2": int(attended_s2),
            "AtendidosS3": int(attended_s3),
            "PorcentajeS2": route_counts.get("S2", 0) / completed if completed else np.nan,
            "PorcentajeS3": route_counts.get("S3", 0) / completed if completed else np.nan,
            "UltimaSalida": completed_data["SalidaSistema"].max(),
        })
    result = pd.DataFrame(rows)
    if design is not None and not design.empty:
        result = result.merge(design, on="Experimento", how="left", suffixes=("", "_Diseno"))
    return result


def empirical_load_summary(patients: pd.DataFrame, tolerance: float = 0.02) -> pd.DataFrame:
    """Calculate the NetLogo semaphore using only the experiment exports.

    Lambda is read from LambdaDia and service times are estimated with the
    observed mean of each service column. The S2 routing probability follows
    the same capacity-based rule used by the NetLogo model.
    """
    if patients.empty:
        return pd.DataFrame()

    rows = []
    for exp_id, data in patients.groupby("Experimento", sort=True):
        lambdas = (
            data.groupby("DiaSimulado")["LambdaDia"]
            .median()
            .reindex(range(1, 8))
        )
        lambda_max = lambdas.max()
        t1 = data["ServicioS1"].mean()
        t2 = data["ServicioS2"].mean()
        t3 = data["ServicioS3"].mean()
        mu2 = 1 / t2 if pd.notna(t2) and t2 > 0 else np.nan
        mu3 = 1 / t3 if pd.notna(t3) and t3 > 0 else np.nan
        p2 = mu2 / (mu2 + mu3) if pd.notna(mu2) and pd.notna(mu3) else np.nan
        rho1 = lambda_max * t1
        rho2 = lambda_max * p2 * t2
        rho3 = lambda_max * (1 - p2) * t3
        maximum_load = pd.Series([rho1, rho2, rho3]).max()
        loads = {"S1": rho1, "S2": rho2, "S3": rho3}
        bottlenecks = [
            server for server, load in loads.items()
            if pd.notna(load) and np.isclose(load, maximum_load, rtol=0, atol=1e-6)
        ]
        status = (
            "ESTABLE" if maximum_load < (1 - tolerance)
            else "AL LÍMITE" if maximum_load <= (1 + tolerance)
            else "COLAPSA"
        )
        row = {
            "Experimento": exp_id,
            "Probabilidad_Ruta_S2": p2,
            "Rho_S1_Semaforo": rho1,
            "Rho_S2_Semaforo": rho2,
            "Rho_S3_Semaforo": rho3,
            "Carga_Maxima_Semaforo": maximum_load,
            "Estado_Teorico": status,
            "Cuello_Botella": " y ".join(bottlenecks) if bottlenecks else "SIN DATOS",
        }
        row.update({f"Lambda_D{day}": lambdas.loc[day] for day in range(1, 8)})
        rows.append(row)
    return pd.DataFrame(rows)


def server_recommendations(
    patients: pd.DataFrame,
    target_utilization: float = 0.98,
) -> pd.DataFrame:
    """Recommend staffing and maximum service time per day for S1, S2, and S3.

    The effective arrival rate for each downstream server follows the same share
    used by the simulated routing logic: S2 receives a fraction p2 of the total
    load and S3 receives the remaining fraction.
    """
    if not 0 < target_utilization < 1:
        raise ValueError("La utilización objetivo debe estar entre 0 y 1.")
    if patients.empty:
        return pd.DataFrame()

    day_names = {
        1: "Lunes", 2: "Martes", 3: "Miércoles", 4: "Jueves",
        5: "Viernes", 6: "Sábado", 7: "Domingo",
    }
    rows = []
    for exp_id, data in patients.groupby("Experimento", sort=True):
        daily_lambdas = data.groupby("DiaSimulado")["LambdaDia"].median()
        t1 = data["ServicioS1"].mean()
        t2 = data["ServicioS2"].mean()
        t3 = data["ServicioS3"].mean()
        mu2 = 1 / t2 if pd.notna(t2) and t2 > 0 else np.nan
        mu3 = 1 / t3 if pd.notna(t3) and t3 > 0 else np.nan
        p2 = mu2 / (mu2 + mu3) if pd.notna(mu2) and pd.notna(mu3) else np.nan
        p3 = 1 - p2 if pd.notna(p2) else np.nan

        for day in range(1, 8):
            daily_lambda = daily_lambdas.get(day, np.nan)
            for server_name, service_time, share in [
                ("S1", t1, 1.0),
                ("S2", t2, p2),
                ("S3", t3, p3),
            ]:
                if pd.isna(daily_lambda) or daily_lambda <= 0 or pd.isna(service_time) or pd.isna(share) or share <= 0:
                    resources = pd.NA
                    maximum_time = np.nan
                    current_load = np.nan
                    state = "SIN DATOS"
                    description = "No hay datos suficientes para generar una recomendación."
                else:
                    effective_lambda = daily_lambda * share
                    current_load = effective_lambda * service_time
                    resources = max(1, int(np.ceil(current_load / target_utilization)))
                    maximum_time = target_utilization / effective_lambda
                    state = (
                        "ESTABLE" if current_load < 0.98
                        else "AL LÍMITE" if current_load <= 1.02
                        else "COLAPSA"
                    )
                    maximum_minutes = maximum_time * 60
                    resource_label = "recurso" if resources == 1 else "recursos"
                    description = (
                        f"Para una lambda efectiva de {effective_lambda:.2f} pacientes por hora en {server_name}, "
                        f"este servidor debe tardar menos de {maximum_minutes:.2f} minutos por paciente para "
                        f"mantenerse estable. Si conserva el tiempo promedio observado, se recomiendan "
                        f"{resources} {resource_label}."
                    )
                rows.append({
                    "Experimento": exp_id,
                    "Día": day_names[day],
                    "Número_Día": day,
                    "Lambda": daily_lambda,
                    "Servidor": server_name,
                    "Recursos recomendados": resources,
                    "Tiempo máx. recomendado (h)": maximum_time,
                    "Tiempo máx. recomendado (min)": maximum_time * 60 if pd.notna(maximum_time) else np.nan,
                    "Utilización actual": current_load,
                    "Estado actual": state,
                    "Descripción": description,
                })
    result = pd.DataFrame(rows)
    result["Recursos recomendados"] = result["Recursos recomendados"].astype("Int64")
    return result


def resource_recommendations(
    patients: pd.DataFrame,
    target_utilization: float = 0.98,
) -> pd.DataFrame:
    """Backward-compatible recommendation table for S1 only."""
    return server_recommendations(patients, target_utilization=target_utilization)[
        lambda df: df["Servidor"] == "S1"
    ]


def daily_analysis(patients: pd.DataFrame) -> pd.DataFrame:
    """Build daily cohort metrics and the maximum system load for each day."""
    if patients.empty:
        return pd.DataFrame()
    day_names = {
        1: "Lunes", 2: "Martes", 3: "Miércoles", 4: "Jueves",
        5: "Viernes", 6: "Sábado", 7: "Domingo",
    }
    rows = []
    for exp_id, data in patients.groupby("Experimento", sort=True):
        t1 = data["ServicioS1"].mean()
        t2 = data["ServicioS2"].mean()
        t3 = data["ServicioS3"].mean()
        mu2 = 1 / t2 if pd.notna(t2) and t2 > 0 else np.nan
        mu3 = 1 / t3 if pd.notna(t3) and t3 > 0 else np.nan
        p2 = mu2 / (mu2 + mu3) if pd.notna(mu2) and pd.notna(mu3) else np.nan
        daily_lambdas = data.groupby("DiaSimulado")["LambdaDia"].median()

        for day in range(1, 8):
            start, end = (day - 1) * 24, day * 24
            cohort = data[(data["EntradaSistema"] >= start) & (data["EntradaSistema"] < end)]
            departures = data[(data["SalidaSistema"] >= start) & (data["SalidaSistema"] < end)]
            attended_s1 = data[(data["SalidaS1"] >= start) & (data["SalidaS1"] < end)]
            attended_s2 = data[(data["SalidaS2"] >= start) & (data["SalidaS2"] < end)]
            attended_s3 = data[(data["SalidaS3"] >= start) & (data["SalidaS3"] < end)]
            pending_at_close = cohort[
                cohort["SalidaSistema"].isna() | (cohort["SalidaSistema"] >= end)
            ]
            daily_lambda = daily_lambdas.get(day, np.nan)
            rho1 = daily_lambda * t1 if pd.notna(daily_lambda) else np.nan
            rho2 = daily_lambda * p2 * t2 if pd.notna(daily_lambda) and pd.notna(p2) else np.nan
            rho3 = daily_lambda * (1 - p2) * t3 if pd.notna(daily_lambda) and pd.notna(p2) else np.nan
            maximum_load = pd.Series([rho1, rho2, rho3], dtype="float64").max()
            server_loads = {"S1": rho1, "S2": rho2, "S3": rho3}
            bottlenecks = [
                server for server, load in server_loads.items()
                if pd.notna(load) and np.isclose(load, maximum_load, rtol=0, atol=1e-6)
            ]
            state = (
                "ESTABLE" if maximum_load < 0.98
                else "AL LÍMITE" if maximum_load <= 1.02
                else "COLAPSA"
            ) if pd.notna(maximum_load) else "SIN DATOS"
            rows.append({
                "Experimento": exp_id,
                "Número_Día": day,
                "Día": day_names[day],
                "Lambda": daily_lambda,
                "Pacientes que entraron": cohort["IdPaciente"].nunique(),
                "Pacientes que salieron": departures["IdPaciente"].nunique(),
                "Pendientes al cierre": pending_at_close["IdPaciente"].nunique(),
                "Espera promedio (h)": cohort["EsperaTotal"].mean(),
                "Servicio promedio (h)": cohort["ServicioTotal"].mean(),
                "Atendidos S1": attended_s1["IdPaciente"].nunique(),
                "Atendidos S2": attended_s2["IdPaciente"].nunique(),
                "Atendidos S3": attended_s3["IdPaciente"].nunique(),
                "Rho S1": rho1,
                "Rho S2": rho2,
                "Rho S3": rho3,
                "Ocio S1": max(0.0, 1 - rho1) if pd.notna(rho1) else np.nan,
                "Ocio S2": max(0.0, 1 - rho2) if pd.notna(rho2) else np.nan,
                "Ocio S3": max(0.0, 1 - rho3) if pd.notna(rho3) else np.nan,
                "Carga máxima": maximum_load,
                "Estado": state,
                "Cuello de botella": " y ".join(bottlenecks) if bottlenecks else "SIN DATOS",
            })
    return pd.DataFrame(rows)


def to_csv_bytes(df: pd.DataFrame) -> bytes:
    return df.to_csv(index=False).encode("utf-8-sig")
