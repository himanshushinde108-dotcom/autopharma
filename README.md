# AutoPharma

AutoPharma is a research-oriented web application that analyzes genetic variants
from a VCF file and gathers target, drug, and literature evidence. It includes a
React interface and a FastAPI backend with optional AI-assisted follow-up
questions and in-silico molecular docking.

## Features

- Upload and validate VCF variant files
- Annotate variants with Ensembl VEP
- Match affected genes to ChEMBL target and drug mechanism records
- Search PubMed for target and drug literature
- Stream analysis progress and structured results to the frontend
- Ask follow-up questions about returned findings using Google Gemini
- Run structure preparation and molecular docking for supported gene targets
- Download docking structures, poses, logs, and run metadata

## Project Structure

```text
autopharma/
├── ai-engine/             FastAPI backend and analysis pipeline
│   ├── data/              VCF inputs and wet-lab run artifacts
│   ├── main.py            VCF parsing and evidence pipeline
│   ├── server.py          API endpoints
│   └── wet_lab.py         Docking workflow
└── autopharma-frontend/   React and Vite frontend
```

## Prerequisites

- Python 3.10 or later
- Node.js 18 or later
- Internet access for Ensembl, ChEMBL, PubMed, UniProt, and AlphaFold resources
- A Google API key for the optional drug-chat feature
- Open Babel, fpocket, and AutoDock Vina for wet-lab docking

See [ai-engine/WET_LAB_SETUP.md](ai-engine/WET_LAB_SETUP.md) for platform-specific
docking tool setup.

## Configuration

Create `ai-engine/.env` and set:

```dotenv
GOOGLE_API_KEY=your_google_api_key
```

The API key is only required for the `/api/drug-chat` endpoint. The VCF and
docking workflows can run without it.

## Backend Setup

From the repository root:

```powershell
cd ai-engine
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m uvicorn server:app --host 0.0.0.0 --port 8000
```

The API will be available at `http://localhost:8000`.

To run the local pipeline directly against the bundled sample VCF:

```powershell
python main.py
```

This writes the structured result to
`ai-engine/autopharma_results.json`.

## Frontend Setup

In a separate terminal:

```powershell
cd autopharma-frontend
npm install
npm run dev
```

Open the URL printed by Vite, normally `http://localhost:5173`.

## Running a Production Frontend Build

```powershell
cd autopharma-frontend
npm run build
npm run preview
```

## API Overview

| Method | Endpoint | Purpose |
| --- | --- | --- |
| `POST` | `/api/analyze-vcf` | Analyze an uploaded VCF and return the completed report |
| `POST` | `/api/analyze-vcf/stream` | Stream VCF analysis progress and results |
| `POST` | `/api/drug-chat` | Ask Gemini questions about supplied evidence findings |
| `POST` | `/api/wet-lab/simulate` | Run a docking simulation for a gene symbol |
| `POST` | `/api/wet-lab/simulate/stream` | Stream docking progress and results |
| `GET` | `/api/wet-lab/runs/{run_id}/{artifact_name}` | Download a saved docking artifact |

FastAPI also provides interactive documentation at
`http://localhost:8000/docs`.

## VCF Input

Upload a tab-separated VCF containing at least:

```text
#CHROM  POS  ID  REF  ALT  QUAL  FILTER  INFO
```

VCF files with standard sample/genotype columns are also accepted. A sample file
is available at `ai-engine/data/sample_patient.vcf`.

## Tests

Run the backend test modules from `ai-engine`:

```powershell
python -m pytest
```

Run frontend linting:

```powershell
cd autopharma-frontend
npm run lint
npm run build
```

## Research and Safety Disclaimer

AutoPharma provides research context only. Ensembl consequences, ChEMBL
mechanism records, PubMed references, molecular docking scores, and AI-generated
answers do not establish pathogenicity, treatment effectiveness, drug approval,
or clinical suitability. Docking results are predicted computational values and
require expert review and experimental validation. Do not use the application
for diagnosis or medication decisions.
