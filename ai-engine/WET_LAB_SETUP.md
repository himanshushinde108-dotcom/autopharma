# In-silico docking setup

The Wet Lab page runs computational docking; it does not perform or record physical
laboratory experiments. The backend requires these command-line programs on `PATH`:

- Open Babel (`obabel`) to prepare protein and ligand PDBQT files
- fpocket (`fpocket`) to detect a predicted binding pocket
- AutoDock Vina (`vina`) to run molecular docking

## Windows

The backend is easiest to run in WSL2 because fpocket and scientific command-line
tools are most consistently available on Linux. Install the three programs in the
WSL distribution and install the backend packages in its Python environment:

```sh
conda create -n autopharma-docking -c conda-forge python=3.12 openbabel fpocket vina
conda activate autopharma-docking
python -m pip install -r ai-engine/requirements.txt
cd ai-engine
python -m uvicorn server:app --host 0.0.0.0 --port 8000
```

Use the frontend from Windows as usual. The WSL backend process must be able to run
all three commands from its `PATH`.

For a native Windows backend, install Windows builds of each program and add their
executable directories to `PATH` before starting the backend. Restart the backend
after updating `PATH`. If the server reports a missing tool, the error names the
required commands.

## Linux

Install Open Babel and AutoDock Vina using the distribution's package manager.
Install fpocket using the instructions for the official
[fpocket repository](https://github.com/Discngine/fpocket), then ensure its
executable is on `PATH`. Install the backend Python packages with
`python -m pip install -r ai-engine/requirements.txt` before starting the server.

## What a run does

1. Matches the supplied symbol to a human UniProt entry.
2. Downloads the corresponding AlphaFold PDB model.
3. Retrieves up to three target-linked ChEMBL compounds that have canonical SMILES.
4. Predicts pockets with fpocket and uses its highest-ranked pocket.
5. Uses Open Babel to prepare the receptor and generate ligand structures.
6. Runs AutoDock Vina for each candidate and saves the pose, log, structures, and
   run metadata under `ai-engine/data/wet_lab_runs/<run-id>/`.

The score is a predicted docking energy in kcal/mol, not an experimentally measured
binding affinity. AlphaFold structure quality, pocket prediction, protonation,
ligand preparation, receptor flexibility, and docking score limitations all affect
the result. A successful run is not evidence of clinical benefit and should be
followed by expert review and experimental validation.
