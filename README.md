# AmbientIA · Geo-Match ambiental

**AmbientIA** es un prototipo de análisis geoespacial desarrollado para el reto **CoAfina 2026**. Busca comunidades de América Latina y el Caribe con perfiles ambientales parecidos y presenta las razones de cada coincidencia, sus diferencias y la cobertura de datos disponible.

El prototipo permite explorar comunidades de **Argentina, Colombia, Cuba, Ecuador y República Dominicana**. Su objetivo es apoyar la exploración territorial: una similitud ambiental no representa una predicción, una relación causal ni una recomendación de política pública.

## Qué incluye

- **Búsqueda de comunidades afines:** compara una localidad con otras de distintos países y muestra un ranking explicable.
- **Comparación ambiental:** organiza variables en dimensiones como clima, relieve, hidrología, cobertura del suelo, exposición humana, cambio de cobertura, residuos y suelo. Los datos faltantes se tratan como desconocidos, no como valores cero.
- **Exploración de zonas:** incluye una vista para dibujar una zona y explorar información ambiental y mapas 3D, según las capas disponibles.
- **Exploración temporal:** incorpora una vista preliminar de expectativas climáticas y pronóstico, con su método y limitaciones documentados.
- **Modo demostración:** si no hay un perfil real instalado, genera perfiles sintéticos para probar la interfaz. Estos datos no describen comunidades reales y no deben usarse para conclusiones.
- **Modo de conexión flexible:** permite usar servicios dinámicos o datos disponibles localmente; la app informa cuando trabaja con datos de demostración o fuentes precargadas.

## Estado y alcance

Este repositorio contiene el prototipo, su método, catálogos y documentación. La cobertura y calidad de los resultados dependen de los datos disponibles para cada territorio y variable. Los perfiles reales y otros conjuntos de datos no se distribuyen automáticamente con el código; cada fuente conserva sus propios términos y licencias.

Los perfiles locales y la caché de series diarias generada durante el trabajo (`datos/processed/perfiles.csv` y `datos/derived/series_diarias/`) se excluyen del repositorio. La app puede iniciar con datos sintéticos de demostración; para análisis con datos reales, configura los archivos y servicios correspondientes.

El alcance de la primera versión, las limitaciones científicas, la metodología de afinidad y la metodología temporal se describen en:

- [`docs/ALCANCE_PROYECTO.md`](docs/ALCANCE_PROYECTO.md)
- [`docs/METODO.md`](docs/METODO.md)
- [`docs/METODO_PREDICCION.md`](docs/METODO_PREDICCION.md)
- [`docs/LIMITACIONES.md`](docs/LIMITACIONES.md)
- [`docs/FUENTES_Y_LICENCIAS.md`](docs/FUENTES_Y_LICENCIAS.md)

## Requisitos

- Python **3.12** recomendado.
- `pip` y `venv` (incluidos normalmente con Python).
- Conexión a Internet para instalar dependencias y consultar servicios dinámicos. La interfaz puede abrirse sin conexión, pero algunas capas y fuentes en vivo no estarán disponibles.

Las dependencias están listadas en [`requirements.txt`](requirements.txt), incluidas bibliotecas geoespaciales como GeoPandas, Rasterio, Shapely y PyProj. No se requiere Docker.

## Instalación y ejecución en Windows

Abre PowerShell en la carpeta del repositorio:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

Si PowerShell bloquea la activación del entorno, puedes ejecutar los comandos usando directamente `.venv\Scripts\python.exe`.

Inicia la aplicación:

```powershell
python -m streamlit run app/streamlit_app.py
```

Streamlit abrirá la app en el navegador, normalmente en `http://localhost:8501`.

## Instalación y ejecución en macOS o Linux

Desde la carpeta del repositorio:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
python -m streamlit run app/streamlit_app.py
```

## Probar el catálogo

Con el entorno virtual activado:

```bash
python examples/validate_catalog.py
```

La aplicación genera automáticamente `datos/processed/perfiles_demo.csv` cuando no encuentra perfiles reales ni un archivo de demostración. También puedes generarlo manualmente:

```bash
python scripts/generar_demo.py
```

El archivo de demostración contiene **300 registros sintéticos** (60 por país incluido en el MVP). La interfaz señala que se encuentra en modo demo. No presentes los resultados sintéticos como hallazgos sobre lugares reales.

## Usar perfiles propios

Para cargar perfiles reales, prepara un CSV con una fila por comunidad y las columnas definidas en `config/config.yaml`, bajo `perfil` y `dimensiones`. El archivo configurado por defecto es `datos/processed/perfiles.csv`. Como contiene datos del proyecto y puede tener condiciones de uso propias, se excluye del repositorio por defecto.

La configuración del método está en [`config/config.yaml`](config/config.yaml); los países, fuentes, variables y reglas de calidad se documentan en `config/` y `catalog/`. Consulta [`docs/AGREGAR_TERRITORIO.md`](docs/AGREGAR_TERRITORIO.md) antes de ampliar la cobertura.

## Cómo interpretar el ranking

El método de afinidad usa distancia de Gower y presenta una línea base euclídea normalizada para comparación. El ranking resume similitudes entre variables disponibles; su cobertura indica cuánta información pudo contribuir. La app explica qué dimensiones sustentan cada resultado y qué datos faltan.

Una puntuación alta significa que los perfiles comparados son parecidos bajo la configuración actual. No equivale a probabilidad de que ocurra un evento ni prueba que dos comunidades sean idénticas. Revisa [`docs/METODO.md`](docs/METODO.md) y [`docs/LIMITACIONES.md`](docs/LIMITACIONES.md) antes de interpretar resultados.

## Estructura del proyecto

```text
app/                  Aplicación Streamlit y vistas
catalog/              Catálogo de fuentes y variables
config/               Parámetros del método y reglas
datos/                Datos locales; los conjuntos no se publican por defecto
docs/                 Alcance, metodología, fuentes y limitaciones
examples/             Ejemplos y validación del catálogo
schemas/              Esquemas de metadatos y resultados
scripts/              Utilidades y generación de demo
src/ambientia/        Código del motor y módulos de análisis
templates/            Plantillas de metadatos y resultados
tests/                Pruebas automatizadas del proyecto
```

## Fuentes y licencias

El código, los datos y los productos derivados pueden tener licencias distintas. Consulta [`NOTICE.md`](NOTICE.md) y [`docs/FUENTES_Y_LICENCIAS.md`](docs/FUENTES_Y_LICENCIAS.md) antes de redistribuir datos. La información derivada de OpenStreetMap está sujeta a ODbL. Este repositorio no debe interpretarse como una licencia general para los datos de terceros.

En esta versión no se declara una licencia general para el código del equipo. Los datos y servicios de terceros conservan sus propias condiciones.

## Equipo

Representantes de la carrera de Física de la Escuela Superior Politécnica de Chimborazo (ESPOCH):

- **Líder del equipo:** Kevin Urquizo
- Alejandra Vargas
- Anthony Pérez
- Arlane Hackney

## Contexto del reto

AmbientIA se desarrolló como prototipo para **CoAfina 2026**, con el propósito de explorar afinidades ambientales entre comunidades de la región y hacer visibles las evidencias, diferencias e incertidumbres detrás de cada comparación. La documentación del reto y las decisiones del proyecto se encuentran en `docs/` y `CHANGELOG.md`.
