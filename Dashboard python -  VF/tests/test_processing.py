import io

import pandas as pd

from processing import experiment_id_from_name, read_patient_file


def test_experiment_id_names():
    assert experiment_id_from_name("patient_database1.csv") == "EXP-001"
    assert experiment_id_from_name("patient_database_EXP-027.csv") == "EXP-027"


def test_derived_metrics():
    row = {
        "IdPaciente": 1, "DiaSimulado": 1, "LambdaDia": 2.5,
        "EntradaSistema": 1.0, "LlegadaQ1": 1.0, "EsperaQ1": 2.0,
        "SalidaQ1": 3.0, "LlegadaS1": 3.0, "ServicioS1": 0.5, "SalidaS1": 3.5,
        "LlegadaQ2": 3.5, "EsperaQ2": 0.25, "SalidaQ2": 3.75,
        "LlegadaS2": 3.75, "ServicioS2": 0.5, "SalidaS2": 4.25,
        "LlegadaQ3": None, "EsperaQ3": None, "SalidaQ3": None,
        "LlegadaS3": None, "ServicioS3": None, "SalidaS3": None,
        "SalidaSistema": 4.25,
    }
    raw = pd.DataFrame([row]).to_csv(index=False).encode()
    file_obj = io.BytesIO(raw)
    file_obj.name = "patient_database1.csv"
    df = read_patient_file(file_obj)
    assert df.loc[0, "ServidorFinal"] == "S2"
    assert df.loc[0, "EsperaTotal"] == 2.25
    assert df.loc[0, "TiempoSistema"] == 3.25

