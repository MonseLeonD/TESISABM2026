# Dashboard dinámico del sistema de colas

Aplicación en Streamlit para consolidar las bases exportadas desde NetLogo y analizar experimentos de una red abierta sin retroalimentación:

`S1 → cola compartida → S2/S3 → salida`

## Funciones

- Carga simultánea de archivos CSV, XLSX o XLS.
- Vinculación automática con `EXP-001`, `EXP-002`, etc.
- Carga opcional de la matriz Latin Hypercube.
- Semáforo de tres estados replicando NetLogo: `ESTABLE` si la carga máxima es menor que 0.98, `AL LÍMITE` entre 0.98 y 1.02, y `COLAPSA` si supera 1.02.
- Mapa de calor categórico: verde para estable, azul para al límite y rojo para colapso.
- Tarjetas con espera mínima/máxima y tiempo en sistema mínimo/máximo.
- Velocímetro de carga máxima con las franjas verde, azul y roja del semáforo.
- Indicadores de espera, servicio, tiempo en el sistema y asignación S2/S3.
- Salidas por día y mapa de calor de tiempos.
- Comparación entre experimentos.
- Descarga de pacientes consolidados y resumen experimental.

## Instalación

Desde una terminal, entra a la carpeta del proyecto y ejecuta:

```bash
python -m venv .venv
```

En Windows:

```bash
.venv\Scripts\activate
pip install -r requirements.txt
streamlit run app.py
```

En macOS o Linux:

```bash
source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

## Archivos esperados

Las bases de pacientes deben conservar las columnas generadas por NetLogo, entre ellas:

- `IdPaciente`
- `DiaSimulado`
- `LambdaDia`
- `EntradaSistema`
- `EsperaQ1`
- `ServicioS1`
- `EsperaQ2`, `ServicioS2`
- `EsperaQ3`, `ServicioS3`
- `SalidaSistema`

La matriz debe incluir una hoja llamada `Diseno_147` y una columna `Experimento`.

## Limitación actual de los datos

Los CSV revisados se generan mediante `save-patient-record` cuando el paciente sale por S2 o S3. Por ello, solamente contienen pacientes completados. Los pacientes todavía presentes al tick 168 no aparecen y no es posible calcular el remanente exacto a partir de estas bases.

El dashboard:

- muestra el número exacto de pacientes completados;
- utiliza el semáforo teórico de la matriz;
- reporta IDs faltantes anteriores al máximo como diagnóstico, sin presentarlos como remanentes exactos.

Para futuros experimentos, NetLogo debe exportar también los agentes que permanezcan en Q1, S1, cola compartida, S2 o S3 al finalizar.
