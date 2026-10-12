import json
import logging
import re
import shutil
import subprocess
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path

import requests
from fastapi import HTTPException

logger = logging.getLogger(__name__)

UNIPROT_SEARCH_URL = "https://rest.uniprot.org/uniprotkb/search"
ALPHAFOLD_API_URL = "https://alphafold.ebi.ac.uk/api/prediction"
CHEMBL_API_URL = "https://www.ebi.ac.uk/chembl/api/data"
TOOL_NAMES = ("obabel", "fpocket", "vina")
MAX_CANDIDATES = 3
DOCKING_TIMEOUT_SECONDS = 300
DOCKING_EXHAUSTIVENESS = 8
DOCKING_CPU_COUNT = 2
DOCKING_LOCK = threading.Lock()


def _require_tools() -> dict[str, str]:
    tools = {name: shutil.which(name) for name in TOOL_NAMES}
    missing = [name for name, path in tools.items() if path is None]
    if missing:
        raise HTTPException(
            status_code=503,
            detail=(
                f"Required docking tools are not installed or not on PATH: {', '.join(missing)}. "
                "See ai-engine/WET_LAB_SETUP.md for installation instructions."
            ),
        )
    return {name: path for name, path in tools.items() if path is not None}


def _get_uniprot_record(gene_name: str) -> dict:
    try:
        response = requests.get(
            UNIPROT_SEARCH_URL,
            params={
                "query": f"(gene_exact:{gene_name}) AND (organism_id:9606)",
                "format": "json",
                "fields": "accession,gene_primary,protein_name",
                "size": 100,
            },
            timeout=20,
        )
        response.raise_for_status()
        results = response.json().get("results", [])
    except requests.RequestException as error:
        logger.exception("UniProt target lookup failed for %s", gene_name)
        raise HTTPException(status_code=502, detail="UniProt target lookup failed.") from error
    except ValueError as error:
        logger.exception("UniProt returned invalid target data for %s", gene_name)
        raise HTTPException(status_code=502, detail="UniProt returned invalid target data.") from error
    exact_matches = [
        record for record in results
        if any(
            gene.get("geneName", {}).get("value", "").casefold() == gene_name.casefold()
            for gene in record.get("genes", [])
        )
    ]
    if not exact_matches:
        raise HTTPException(
            status_code=404,
            detail=f"UniProt did not find a human protein with the exact gene symbol '{gene_name}'.",
        )

    record = min(
        exact_matches,
        key=lambda item: (
            item.get("entryType") != "UniProtKB reviewed (Swiss-Prot)",
            item.get("proteinDescription", {}).get("flag") == "Fragment",
            "-" in item.get("primaryAccession", ""),
        ),
    )
    protein_name = (
        record.get("proteinDescription", {})
        .get("recommendedName", {})
        .get("fullName", {})
        .get("value", "")
    )
    return {
        "accession": record["primaryAccession"],
        "gene_name": gene_name,
        "protein_name": protein_name,
    }


def _fetch_alphafold_structure(accession: str, run_dir: Path) -> tuple[Path, str]:
    try:
        response = requests.get(f"{ALPHAFOLD_API_URL}/{accession}", timeout=20)
        response.raise_for_status()
        records = response.json()
        pdb_url = next(
            (record.get("pdbUrl") for record in records if record.get("pdbUrl")),
            None,
        )
        if not pdb_url:
            raise HTTPException(
                status_code=404,
                detail=f"AlphaFold has no PDB structure for UniProt accession {accession}.",
            )
        pdb_response = requests.get(pdb_url, timeout=30)
        pdb_response.raise_for_status()
    except HTTPException:
        raise
    except (requests.RequestException, ValueError) as error:
        logger.exception("AlphaFold structure lookup failed for %s", accession)
        raise HTTPException(status_code=502, detail="AlphaFold structure download failed.") from error

    structure_path = run_dir / "protein_alphafold.pdb"
    run_dir.mkdir(parents=True, exist_ok=True)
    structure_path.write_bytes(pdb_response.content)
    if not any(line.startswith(("ATOM  ", "HETATM")) for line in pdb_response.text.splitlines()):
        raise HTTPException(status_code=502, detail="AlphaFold returned an invalid PDB structure.")
    return structure_path, pdb_url


def _get_drug_candidates(gene_name: str) -> list[dict]:
    try:
        targets_response = requests.get(
            f"{CHEMBL_API_URL}/target.json",
            params={"target_components__accession": gene_name, "limit": 20},
            timeout=30,
        )
        targets_response.raise_for_status()
        targets = targets_response.json().get("targets", [])
    except (requests.RequestException, ValueError) as error:
        logger.exception("ChEMBL target lookup failed for %s", gene_name)
        raise HTTPException(status_code=502, detail="ChEMBL candidate lookup failed.") from error

    targets = [
        target for target in targets
        if target.get("target_type") == "SINGLE PROTEIN"
        and target.get("organism") == "Homo sapiens"
        and any(
            component.get("accession") == gene_name
            for component in target.get("target_components", [])
        )
    ]
    targets.sort(key=lambda target: target.get("confidence_score") or 0, reverse=True)
    if not targets:
        raise HTTPException(
            status_code=404,
            detail=f"ChEMBL has no single-protein target record for UniProt accession {gene_name}.",
        )

    target_id = targets[0]["target_chembl_id"]
    try:
        mechanisms_response = requests.get(
            f"{CHEMBL_API_URL}/mechanism.json",
            params={"target_chembl_id": target_id, "limit": 100},
            timeout=30,
        )
        mechanisms_response.raise_for_status()
        mechanisms = mechanisms_response.json().get("mechanisms", [])
    except (requests.RequestException, ValueError) as error:
        logger.exception("ChEMBL mechanism lookup failed for %s", target_id)
        raise HTTPException(status_code=502, detail="ChEMBL mechanism lookup failed.") from error

    usable = []
    seen = set()
    for mechanism in mechanisms:
        molecule_id = mechanism.get("molecule_chembl_id")
        if not molecule_id or molecule_id in seen:
            continue
        seen.add(molecule_id)
        try:
            molecule_response = requests.get(
                f"{CHEMBL_API_URL}/molecule/{molecule_id}.json",
                timeout=30,
            )
            molecule_response.raise_for_status()
            molecule = molecule_response.json()
        except (requests.RequestException, ValueError) as error:
            logger.exception("ChEMBL molecule lookup failed for %s", molecule_id)
            raise HTTPException(status_code=502, detail="ChEMBL molecule lookup failed.") from error

        structures = molecule.get("molecule_structures") or {}
        smiles = structures.get("canonical_smiles")
        name = molecule.get("pref_name")
        if not smiles or not name:
            continue
        usable.append({
            "drug_name": name,
            "molecule_chembl_id": molecule_id,
            "target_chembl_id": target_id,
            "max_phase": molecule.get("max_phase"),
            "action_type": mechanism.get("action_type"),
            "mechanism": mechanism.get("mechanism_of_action"),
            "canonical_smiles": smiles,
        })
        if len(usable) >= MAX_CANDIDATES:
            break

    if not usable:
        raise HTTPException(
            status_code=404,
            detail=(
                f"ChEMBL did not return any target-linked compounds with usable molecular "
                f"structures for UniProt accession {gene_name}."
            ),
        )
    return usable


def _find_top_pocket(fpocket: str, structure_path: Path, run_dir: Path) -> tuple[int, Path]:
    try:
        result = subprocess.run(
            [fpocket, "-f", str(structure_path)],
            cwd=run_dir,
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
    except subprocess.TimeoutExpired as error:
        raise HTTPException(status_code=504, detail="Binding-pocket detection timed out.") from error
    if result.returncode:
        logger.error("fpocket failed: %s", result.stderr[-2000:])
        raise HTTPException(status_code=502, detail="Binding-pocket detection failed.")

    pocket_files = list((run_dir / "protein_alphafold_out" / "pockets").glob("pocket*_atm.pdb"))
    pocket_ids = []
    for path in pocket_files:
        match = re.fullmatch(r"pocket(\d+)_atm\.pdb", path.name)
        if match and path.stat().st_size:
            pocket_ids.append((int(match.group(1)), path))
    if not pocket_ids:
        raise HTTPException(status_code=422, detail="fpocket did not identify any usable binding pockets.")
    return min(pocket_ids, key=lambda item: item[0])


def _pocket_box(pocket_path: Path) -> dict[str, float]:
    coordinates = []
    with pocket_path.open(encoding="ascii", errors="replace") as structure:
        for line in structure:
            if line.startswith(("ATOM  ", "HETATM")):
                try:
                    coordinates.append(
                        (float(line[30:38]), float(line[38:46]), float(line[46:54]))
                    )
                except ValueError:
                    continue
    if not coordinates:
        raise HTTPException(status_code=422, detail="The detected pocket has no valid atom coordinates.")

    axes = list(zip(*coordinates))
    box = {}
    for index, axis in enumerate(("x", "y", "z")):
        minimum, maximum = min(axes[index]), max(axes[index])
        box[f"center_{axis}"] = round((minimum + maximum) / 2, 3)
        box[f"size_{axis}"] = round(min(40.0, max(20.0, maximum - minimum + 8.0)), 3)
    return box


def _run_command(
    command: list[str],
    *,
    timeout: int,
    failure: str,
    log_path: Path | None = None,
) -> str:
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired as error:
        raise HTTPException(status_code=504, detail=f"{failure} timed out.") from error
    output = "\n".join(part for part in (result.stdout, result.stderr) if part).strip()
    if log_path is not None and output:
        log_path.write_text(output + "\n", encoding="utf-8")
    if result.returncode:
        details = result.stderr.strip()
        if not details and result.stdout.strip():
            stdout = result.stdout.strip()
            if "usage:" in stdout.lower() or "configuration file" in stdout.lower():
                details = (
                    f"Vina exited with code {result.returncode}; "
                    f"see {log_path.name if log_path else 'the backend log'} for full output."
                )
            else:
                details = stdout
        if details:
            details = " ".join(details.split())
            logger.error("%s (exit %s): %s", failure, result.returncode, details[-2000:])
            raise RuntimeError(f"{failure}: {details[-500:]}")
        logger.error("%s exited with code %s without diagnostic output.", failure, result.returncode)
        raise RuntimeError(f"{failure} (exit code {result.returncode}; no diagnostic output).")
    return result.stdout


def _center_ligand_in_box(ligand_path: Path, box: dict[str, float]) -> None:
    lines = ligand_path.read_text(encoding="utf-8", errors="replace").splitlines(keepends=True)
    atom_coordinates = []
    for line in lines:
        if line.startswith(("ATOM  ", "HETATM")):
            try:
                atom_coordinates.append(
                    (float(line[30:38]), float(line[38:46]), float(line[46:54]))
                )
            except ValueError:
                continue
    if not atom_coordinates:
        raise RuntimeError("Prepared ligand has no readable atom coordinates.")

    center = tuple(
        (min(axis) + max(axis)) / 2
        for axis in zip(*atom_coordinates)
    )
    offsets = tuple(box[f"center_{axis}"] - value for axis, value in zip("xyz", center))
    translated_lines = []
    for line in lines:
        if line.startswith(("ATOM  ", "HETATM")):
            try:
                coordinates = tuple(
                    float(line[start:end])
                    for start, end in ((30, 38), (38, 46), (46, 54))
                )
            except ValueError:
                translated_lines.append(line)
                continue
            line = (
                line[:30]
                + "".join(f"{value + offset:8.3f}" for value, offset in zip(coordinates, offsets))
                + line[54:]
            )
        translated_lines.append(line)
    ligand_path.write_text("".join(translated_lines), encoding="utf-8")


def _normalize_receptor_pdbqt(receptor_path: Path) -> None:
    allowed_records = ("ATOM  ", "HETATM", "TER", "END", "REMARK")
    lines = receptor_path.read_text(encoding="utf-8", errors="replace").splitlines()
    pdbqt_lines = [
        line
        for line in lines
        if line.startswith(allowed_records)
    ]
    if not any(line.startswith(("ATOM  ", "HETATM")) for line in pdbqt_lines):
        raise RuntimeError("Protein preparation produced no usable PDBQT atom records.")
    receptor_path.write_text("\n".join(pdbqt_lines) + "\n", encoding="utf-8")


def _dock_candidate(
    candidate: dict,
    *,
    obabel: str,
    vina: str,
    receptor_path: Path,
    box: dict[str, float],
    run_dir: Path,
    progress_callback=None,
) -> dict:
    chembl_id = candidate["molecule_chembl_id"]
    safe_id = re.sub(r"[^A-Za-z0-9_-]", "_", chembl_id)
    ligand_path = run_dir / f"{safe_id}_ligand.pdbqt"
    output_path = run_dir / f"{safe_id}_docked.pdbqt"
    log_path = run_dir / f"{safe_id}_vina.log"
    try:
        if progress_callback:
            progress_callback(f"Preparing ligand {candidate['drug_name']} ({chembl_id}) with Open Babel.")
        _run_command(
            [
                obabel,
                f"-:{candidate['canonical_smiles']}",
                "-O",
                str(ligand_path),
                "--gen3d",
                "-h",
                "-p",
                "7.4",
                "-r",
            ],
            timeout=120,
            failure=f"Ligand preparation failed for {chembl_id}",
        )
        if not ligand_path.exists() or not ligand_path.stat().st_size:
            raise RuntimeError(f"Ligand preparation produced no structure for {chembl_id}.")
        _center_ligand_in_box(ligand_path, box)
        if progress_callback:
            progress_callback(
                f"Positioned ligand {candidate['drug_name']} at the center of the docking search box."
            )

        if progress_callback:
            progress_callback(f"Docking {candidate['drug_name']} ({chembl_id}) with AutoDock Vina.")
        vina_output = _run_command(
            [
                vina,
                "--receptor", str(receptor_path),
                "--ligand", str(ligand_path),
                "--center_x", str(box["center_x"]),
                "--center_y", str(box["center_y"]),
                "--center_z", str(box["center_z"]),
                "--size_x", str(box["size_x"]),
                "--size_y", str(box["size_y"]),
                "--size_z", str(box["size_z"]),
                "--exhaustiveness", str(DOCKING_EXHAUSTIVENESS),
                "--cpu", str(DOCKING_CPU_COUNT),
                "--out", str(output_path),
            ],
            timeout=DOCKING_TIMEOUT_SECONDS,
            failure=f"Vina docking failed for {chembl_id}",
            log_path=log_path,
        )
        log_content = log_path.read_text(encoding="utf-8", errors="replace") if log_path.exists() else ""
        affinity = _extract_affinity(log_content + "\n" + vina_output)
        if affinity is None or not output_path.exists() or not output_path.stat().st_size:
            raise RuntimeError(f"Vina returned no valid pose or affinity for {chembl_id}.")
    except (RuntimeError, HTTPException) as error:
        detail = str(error.detail if isinstance(error, HTTPException) else error)
        logger.warning("Docking failed for %s: %s", chembl_id, error)
        if progress_callback:
            progress_callback(f"Docking failed for {candidate['drug_name']} ({chembl_id}): {detail}")
        return {
            "compound": candidate["drug_name"],
            "molecule_chembl_id": chembl_id,
            "error": detail,
            **({"vina_log": log_path.name} if log_path.is_file() else {}),
        }

    if progress_callback:
        progress_callback(
            f"Docking finished for {candidate['drug_name']} ({chembl_id}): "
            f"{affinity} kcal/mol."
        )
    return {
        "compound": candidate["drug_name"],
        "molecule_chembl_id": chembl_id,
        "binding_affinity_kcal_mol": affinity,
        "docked_pose": output_path.name,
        "vina_log": log_path.name,
    }


def _extract_affinity(text: str) -> float | None:
    for line in text.splitlines():
        match = re.match(r"\s*1\s+(-?\d+(?:\.\d+)?)\s+", line)
        if match:
            return float(match.group(1))
    return None


def run_docking(gene_name: str, progress_callback=None) -> dict:
    """Find a human target and compounds, then dock them in its top fpocket pocket."""
    if not DOCKING_LOCK.acquire(blocking=False):
        return _make_failed_run(
            gene_name,
            "Queue docking run",
            "A docking run is already in progress. Please wait for it to finish.",
            progress_callback,
        )
    try:
        return _run_docking(gene_name, progress_callback)
    finally:
        DOCKING_LOCK.release()


def _emit_progress(steps: list[str], callback, message: str) -> None:
    steps.append(message)
    if callback:
        callback(message)


def _persist_run(run_dir: Path, result: dict) -> dict:
    run_dir.mkdir(parents=True, exist_ok=True)
    result["artifacts_url"] = f"/api/wet-lab/runs/{run_dir.name}"
    (run_dir / "run_metadata.json").write_text(
        json.dumps(result, indent=2),
        encoding="utf-8",
    )
    return result


def _make_failed_run(
    gene_name: str,
    stage: str,
    message: str,
    progress_callback=None,
    *,
    run_id: str | None = None,
    run_dir: Path | None = None,
    steps: list[str] | None = None,
    target: dict | None = None,
    candidates: list[dict] | None = None,
    docking_results: list[dict] | None = None,
    extra: dict | None = None,
) -> dict:
    generated_steps = steps if steps is not None else []
    if not generated_steps or generated_steps[-1] != f"Run stopped: {message}":
        _emit_progress(generated_steps, progress_callback, f"Run stopped: {message}")
    result = {
        "status": "failed",
        "run_id": run_id or uuid.uuid4().hex,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "requested_gene": gene_name.strip().upper(),
        "target": target or {"gene_name": gene_name.strip().upper()},
        "error_stage": stage,
        "error_message": message,
        "steps": generated_steps,
        "docking_engine": "AutoDock Vina",
        "docking_parameters": {
            "scoring": "vina",
            "exhaustiveness": DOCKING_EXHAUSTIVENESS,
            "cpu_count": DOCKING_CPU_COUNT,
        },
        "docking_results": docking_results or [],
    }
    if candidates:
        result["candidate_count"] = len(candidates)
    if extra:
        result.update(extra)
    if run_dir:
        return _persist_run(run_dir, result)
    return result


def _run_docking(gene_name: str, progress_callback=None) -> dict:
    clean_gene = gene_name.strip().upper()
    run_id = uuid.uuid4().hex
    run_dir = Path(__file__).parent.resolve() / "data" / "wet_lab_runs" / run_id
    steps: list[str] = []
    current_stage = "Validate target"
    target: dict | None = None
    candidates: list[dict] = []
    docking_results: list[dict] = []

    try:
        if not re.fullmatch(r"[A-Z0-9][A-Z0-9.-]{0,19}", clean_gene):
            raise HTTPException(status_code=400, detail="Enter a valid human gene symbol.")

        current_stage = "Check docking software"
        _emit_progress(steps, progress_callback, "Checking Open Babel, fpocket, and AutoDock Vina.")
        tools = _require_tools()

        current_stage = "Resolve human target"
        _emit_progress(steps, progress_callback, f"Looking up human gene {clean_gene} in UniProt.")
        target = _get_uniprot_record(clean_gene)
        _emit_progress(
            steps,
            progress_callback,
            f"Resolved {clean_gene} to UniProt {target['accession']} ({target['protein_name'] or 'protein name unavailable'}).",
        )

        current_stage = "Find target-linked compounds"
        _emit_progress(
            steps,
            progress_callback,
            f"Looking up ChEMBL mechanisms and molecular structures for UniProt {target['accession']}.",
        )
        candidates = _get_drug_candidates(target["accession"])
        _emit_progress(steps, progress_callback, f"Found {len(candidates)} usable ChEMBL compound(s).")

        current_stage = "Download protein structure"
        _emit_progress(steps, progress_callback, "Downloading the AlphaFold reference protein structure.")
        structure_path, structure_url = _fetch_alphafold_structure(target["accession"], run_dir)
        _emit_progress(steps, progress_callback, "AlphaFold structure downloaded and validated.")

        current_stage = "Detect binding pocket"
        _emit_progress(steps, progress_callback, "Running fpocket to detect binding pockets.")
        pocket_id, pocket_path = _find_top_pocket(tools["fpocket"], structure_path, run_dir)
        box = _pocket_box(pocket_path)
        _emit_progress(
            steps,
            progress_callback,
            f"Selected fpocket pocket #{pocket_id}; docking box is "
            f"{box['size_x']} × {box['size_y']} × {box['size_z']} Å.",
        )

        current_stage = "Prepare protein receptor"
        receptor_path = run_dir / "protein_receptor.pdbqt"
        _emit_progress(steps, progress_callback, "Preparing the protein receptor with Open Babel.")
        _run_command(
            [tools["obabel"], str(structure_path), "-O", str(receptor_path), "-xr", "-h", "-p", "7.4"],
            timeout=120,
            failure="Protein preparation failed",
        )
        if not receptor_path.exists() or not receptor_path.stat().st_size:
            raise HTTPException(status_code=422, detail="Protein preparation produced no receptor structure.")
        _normalize_receptor_pdbqt(receptor_path)
        _emit_progress(steps, progress_callback, "Prepared protein receptor.")

        current_stage = "Dock compounds"
        for index, candidate in enumerate(candidates, start=1):
            _emit_progress(
                steps,
                progress_callback,
                f"Processing compound {index} of {len(candidates)}: {candidate['drug_name']}.",
            )
            docking_results.append(
                _dock_candidate(
                    candidate,
                    obabel=tools["obabel"],
                    vina=tools["vina"],
                    receptor_path=receptor_path,
                    box=box,
                    run_dir=run_dir,
                    progress_callback=lambda message: _emit_progress(steps, progress_callback, message),
                )
            )

        successful = [
            result for result in docking_results
            if "binding_affinity_kcal_mol" in result
        ]
        detailed_results = [
            {
                **result,
                "max_phase": candidate.get("max_phase"),
                "action_type": candidate.get("action_type"),
                "mechanism": candidate.get("mechanism"),
                "target_chembl_id": candidate.get("target_chembl_id"),
            }
            for result, candidate in zip(docking_results, candidates, strict=True)
        ]
        if not successful:
            error_message = "No candidate completed docking successfully."
            return _make_failed_run(
                clean_gene,
                current_stage,
                error_message,
                progress_callback,
                run_id=run_id,
                run_dir=run_dir,
                steps=steps,
                target=target,
                candidates=candidates,
                docking_results=detailed_results,
                extra={
                    "structure_url": structure_url,
                    "pdb_structure": structure_path.name,
                    "receptor_structure": receptor_path.name,
                    "pocket_structure": pocket_path.name,
                    "pocket_id": pocket_id,
                    "box": box,
                },
            )

        successful.sort(key=lambda result: result["binding_affinity_kcal_mol"])
        status = "completed" if len(successful) == len(candidates) else "partial"
        interpretation = (
            "These are computational docking scores (predicted binding energies), not measured "
            "binding affinities or evidence of clinical effectiveness. This run docks against the "
            "reference AlphaFold protein and does not model any patient-specific variant. The "
            "protein model and highest-ranked fpocket site are predictions."
        )
        result = {
            "status": status,
            "run_id": run_id,
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "requested_gene": clean_gene,
            "target": target,
            "structure_url": structure_url,
            "pocket_id": pocket_id,
            "box": box,
            "docking_engine": "AutoDock Vina",
            "docking_parameters": {
                "scoring": "vina",
                "exhaustiveness": DOCKING_EXHAUSTIVENESS,
                "cpu_count": DOCKING_CPU_COUNT,
            },
            "docking_results": detailed_results,
            "steps": steps,
            "pdb_structure": structure_path.name,
            "receptor_structure": receptor_path.name,
            "pocket_structure": pocket_path.name,
            "best_candidate": successful[0]["compound"],
            "affinity_score": successful[0]["binding_affinity_kcal_mol"],
            "interpretation": interpretation,
        }
        if status == "partial":
            result["error_message"] = (
                f"{len(candidates) - len(successful)} of {len(candidates)} compound(s) failed; "
                "successful docking results are included."
            )
            result["error_stage"] = current_stage
        _emit_progress(
            steps,
            progress_callback,
            "Docking run completed." if status == "completed" else result["error_message"],
        )
        result["steps"] = steps
        return _persist_run(run_dir, result)
    except HTTPException as error:
        detail = error.detail
        message = detail if isinstance(detail, str) else json.dumps(detail)
        return _make_failed_run(
            clean_gene,
            current_stage,
            message,
            progress_callback,
            run_id=run_id,
            run_dir=run_dir,
            steps=steps,
            target=target,
            candidates=candidates,
            docking_results=docking_results,
        )
    except (requests.RequestException, OSError, RuntimeError, ValueError) as error:
        logger.exception("Wet-lab run failed during %s for %s", current_stage, clean_gene)
        return _make_failed_run(
            clean_gene,
            current_stage,
            str(error) or f"An error occurred during {current_stage.lower()}.",
            progress_callback,
            run_id=run_id,
            run_dir=run_dir,
            steps=steps,
            target=target,
            candidates=candidates,
            docking_results=docking_results,
        )
    except Exception as error:
        logger.exception("Unexpected wet-lab run failure during %s for %s", current_stage, clean_gene)
        return _make_failed_run(
            clean_gene,
            current_stage,
            f"Unexpected error: {error}",
            progress_callback,
            run_id=run_id,
            run_dir=run_dir,
            steps=steps,
            target=target,
            candidates=candidates,
            docking_results=docking_results,
        )
