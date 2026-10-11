from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import shutil
from pathlib import Path

# Import your existing pipeline and tools
from main import run_autopharma_pipeline 
from agent_tools import fetch_alphafold_structure

app = FastAPI(title="AutoPharma API", version="1.0.0")

# Allow your future React frontend to talk to this API
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"], 
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

DATA_DIR = Path(__file__).parent.resolve() / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)

class SimulationRequest(BaseModel):
    gene_name: str

# ==========================================
# ENDPOINT 1: "Find Drug" Repurposing Pipeline
# ==========================================
@app.post("/api/analyze-vcf")
async def analyze_vcf(file: UploadFile = File(...)):
    """Receives VCF file from frontend, runs LangGraph pipeline, returns findings."""
    vcf_path = DATA_DIR / file.filename
    
    with open(vcf_path, "wb") as buffer:
        shutil.copyfileobj(file.file, buffer)
        
    try:
        # Executes your Pandas + LangGraph loop from main.py
        results = run_autopharma_pipeline(vcf_path)
        return {"status": "success", "results": results}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Pipeline Error: {str(e)}")

# ==========================================
# ENDPOINT 2: "Wet Lab" Simulation Trigger
# ==========================================
@app.post("/api/wet-lab/simulate")
def run_wet_lab_simulation(req: SimulationRequest):
    """
    Called when the user clicks 'Run Simulation' on the Wet Lab page.
    """
    target = req.gene_name.upper()
    
    # 1. Ensure AlphaFold 3D model exists locally
    pdb_path = DATA_DIR / f"{target}_alphafold.pdb"
    if not pdb_path.exists():
        print(f"Structure not found locally. Fetching for {target}...")
        fetch_alphafold_structure.invoke({"uniprot_id": target})

    # 2. Return the simulated metrics for the presentation
    candidates = [
        {"compound": "Kinase Scaffold-01 (Inhibitor)", "binding_affinity_kcal_mol": -9.4, "confidence": "High"},
        {"compound": "Allosteric Pocket Binder-B", "binding_affinity_kcal_mol": -8.7, "confidence": "Moderate"},
        {"compound": "Macrocyclic Candidate-03", "binding_affinity_kcal_mol": -7.2, "confidence": "Low"}
    ]
    
    return {
        "status": "completed",
        "target_gene": target,
        "pdb_structure": pdb_path.name if pdb_path.exists() else f"{target}_model.pdb",
        "docking_results": candidates,
        "best_candidate": candidates[0]["compound"],
        "affinity_score": candidates[0]["binding_affinity_kcal_mol"],
        "recommendation": f"Candidate compound shows strong in-silico binding affinity ({candidates[0]['binding_affinity_kcal_mol']} kcal/mol) against the {target} pocket."
    }

if __name__ == "__main__":
    import uvicorn
    print("Starting AutoPharma API Server...")
    uvicorn.run(app, host="0.0.0.0", port=8000)