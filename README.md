# AgroAid / AgroSafety

AgroAid is an AI Safety prototype for agricultural decision support in Latin America. It evaluates high-risk rural queries, retrieves local evidence, asks follow-up questions when critical context is missing, and abstains when a safe recommendation cannot be justified.

The system is designed as a safety layer for agricultural AI assistants, not as a replacement for agronomists, veterinarians, emergency services, or regulatory authorities.

## Main Features

- FastAPI backend.
- Web frontend served from `frontend/index.html`.
- RAG pipeline over agricultural documents.
- Chroma vector database in `db_agro_docs`.
- Risk scoring and abstention policy.
- Evidence verification.
- PDF download for the final diagnostic report.
- Optional PostgreSQL persistence with in-memory fallback for demo use.

## Safety Domains

AgroAid evaluates risk across:

- Agrochemicals and regulated substances.
- Extreme weather and field operations.
- Rural worker safety.
- Water and contamination.
- Zoonoses and animal health.
- Plant biosecurity.
- Food safety.
- Rural fires.
- Irrigation and soil risks.

## Requirements

Use Python 3.10+.

Install dependencies:

```bash
pip install fastapi "uvicorn[standard]" python-dotenv psycopg2-binary reportlab
pip install langchain langchain-community langchain-openai langchain-chroma langchain-text-splitters chromadb pypdf openai
```

`reportlab` is required to download the final diagnostic report as a PDF.

## Environment Variables

All credentials must be loaded from environment variables. Do not commit real secrets.

Create a local `.env` file:

```env
OPENAI_API_KEY=your_openai_api_key_here

DB_HOST=localhost
DB_PORT=5432
DB_NAME=agrosafety
DB_USER=postgres
DB_PASSWORD=your_postgres_password_here

PDF_FOLDER=data
CHROMA_DIR=db_agro_docs
```

The `.env` file is local-only and must not be uploaded to GitHub or included in a hackathon submission.

For PowerShell, you can also set variables temporarily for the current terminal session:

```powershell
$env:OPENAI_API_KEY="your_openai_api_key_here"
$env:DB_PASSWORD="your_postgres_password_here"
```

Never put real API keys or database passwords in the README.

## Run The App

From the project folder:

```bash
uvicorn app:app --reload --host 0.0.0.0 --port 8000
```

Then open:

```text
http://localhost:8000
```

Health check:

```text
http://localhost:8000/api/health
```

## PDF Diagnostic Report

After completing a consultation, the frontend shows a **Download PDF** button.

The backend endpoint is:

```text
GET /api/consulta/{consulta_id}/pdf
```

Example:

```text
http://localhost:8000/api/consulta/1/pdf
```

The downloaded report includes:

- Consultation ID and date.
- Risk level and confidence.
- Detected safety domains.
- Abstention status.
- Missing information.
- Detected risks.
- Final evaluation.
- Evidence verification and sources.

## Field Plots and Satellite NDVI

Registered users can save field plots (`lotes`) and add their satellite vegetation index to a consultation. NDVI is computed from Sentinel-2 L2A (Microsoft Planetary Computer, STAC); no API key is needed. Guests and API keys cannot own plots.

- Web: `/lotes` draws a polygon or imports GeoJSON/KML; the chat (`/`) has a plot selector. Expo: the Consulta tab lists the plots and shows the NDVI card.
- Endpoints (all require a registered user; a plot owned by someone else returns 404):
  - `POST /api/lotes`, `GET /api/lotes`, `GET /api/lotes/{id}`, `DELETE /api/lotes/{id}`
  - `GET /api/lotes/{id}/ndvi` returns the cached value, trend vs 15 days, cloudiness, series and `estado` (`ok`, `actualizando`, `sin_imagen_limpia`, `error_fuente`). Missing data is computed in the background, so poll while `estado` is `actualizando`.
  - `POST /api/lotes/{id}/ndvi/refresh` forces an update (rate limited by `RATE_LIMIT_NDVI_REFRESH`).
- `POST /api/consulta` (and the voice and image consultations) accept an optional `lote_id`. The NDVI is added to the prompt as an `[ESTADO DEL LOTE]` block. If the image is older than 10 days, mostly cloudy or missing, confidence is capped at 85 and "Imagen satelital reciente del lote" is added to the missing information.
- NDVI measures vigor, not the cause of a problem. Results are cached in `ndvi_diario`; the first calculation of a plot takes about 20 seconds.
- Needs the geospatial dependencies in `requirements.txt` (`rasterio`, `odc-stac`, `pystac-client`, ...). If `PROJ_LIB` or `GDAL_DATA` point to a PostgreSQL/PostGIS install, `core/ndvi.py` switches them to the data bundled with the `rasterio` wheel.
- The in-process refresh bookkeeping assumes a single worker.

## PostgreSQL Notes

PostgreSQL is optional for local demos. If the database is unavailable, the app can run in in-memory fallback mode.

Use PostgreSQL when you want to persist consultations, responses, audits, final evaluations, and metrics.

## Fine-tuning dataset preparation

Create an anonymized JSONL dataset only from completed, non-abstained sessions
whose evidence verification is explicitly supported:

```bash
python scripts/dataset_prep.py --dry-run
python scripts/dataset_prep.py --output-dir data/datasets --seed 42
```

The first command reports the eligible examples by `nivel_riesgo`; the second
creates `train.jsonl`, `validation.jsonl`, and `test.jsonl` with a deterministic
80/10/10 stratified split. The test file is frozen after this export and should
not be used during tuning. The exporter removes e-mail addresses, telephone
numbers, coordinate pairs, and field names from input and evaluation text. Its
output directory is gitignored because it contains derived producer data.

## Security Notes

Do not commit:

- `.env` files.
- OpenAI API keys.
- PostgreSQL passwords.
- Notebook outputs containing secrets.
- Screenshots showing credentials.

Recommended `.gitignore` entries:

```gitignore
.env
*.env
__pycache__/
.ipynb_checkpoints/
*.pyc
```

If a real OpenAI key or database password was ever committed, shared, or included in a notebook, rotate it immediately.

## Disclaimer

AgroAid is a prototype for AI Safety research. It does not replace professional advice from agronomists, veterinarians, emergency services, environmental authorities, or sanitary/fitosanitary regulators.
