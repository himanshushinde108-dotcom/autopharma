import json
import tempfile
import unittest
from types import SimpleNamespace
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException

import wet_lab


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self.payload


class FakeStructureResponse(FakeResponse):
    def __init__(self, payload=None, content=b"", text=""):
        super().__init__(payload)
        self.content = content
        self.text = text


class WetLabTests(unittest.TestCase):
    def test_centers_ligand_coordinates_on_docking_box_without_changing_conformation(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            ligand = Path(temp_dir) / "ligand.pdbqt"
            ligand.write_text(
                "ROOT\n"
                "ATOM      1  C   UNL     1       1.000   2.000   3.000  1.00  0.00    +0.000 C \n"
                "ATOM      2  C   UNL     1       5.000   6.000   7.000  1.00  0.00    +0.000 C \n"
                "ENDROOT\n",
                encoding="ascii",
            )

            wet_lab._center_ligand_in_box(
                ligand,
                {"center_x": -12.0, "center_y": -1.0, "center_z": 4.0},
            )

            atom_lines = [
                line for line in ligand.read_text(encoding="ascii").splitlines()
                if line.startswith("ATOM  ")
            ]
            coordinates = [
                tuple(float(line[start:end]) for start, end in ((30, 38), (38, 46), (46, 54)))
                for line in atom_lines
            ]
            self.assertEqual(coordinates, [(-14.0, -3.0, 2.0), (-10.0, 1.0, 6.0)])

    def test_normalizes_openbabel_receptor_by_removing_pdb_header_records(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            receptor = Path(temp_dir) / "receptor.pdbqt"
            receptor.write_text(
                "HEADER                                            01-AUG-25\n"
                "TITLE     AlphaFold receptor\n"
                "REMARK x y z vdW Elec q Type\n"
                "ATOM      1  C   GLY A   1       1.000   2.000   3.000  1.00  0.00 +0.000 C\n"
                "END\n",
                encoding="ascii",
            )

            wet_lab._normalize_receptor_pdbqt(receptor)

            content = receptor.read_text(encoding="ascii")
            self.assertNotIn("HEADER", content)
            self.assertNotIn("TITLE", content)
            self.assertIn("REMARK x y z", content)
            self.assertIn("ATOM      1", content)
            self.assertTrue(content.endswith("END\n"))

    @patch("wet_lab.subprocess.run")
    def test_command_failure_includes_tool_diagnostic(self, run):
        run.return_value = SimpleNamespace(returncode=2, stderr="Vina could not parse ligand.", stdout="")

        with self.assertRaisesRegex(RuntimeError, "Vina could not parse ligand"):
            wet_lab._run_command(["vina"], timeout=10, failure="Docking failed")

    @patch("wet_lab.subprocess.run")
    def test_command_failure_saves_full_tool_output_and_summarizes_usage_text(self, run):
        run.return_value = SimpleNamespace(
            returncode=2,
            stderr="",
            stdout="Usage: vina [options]\nConfiguration file (optional): --config\n",
        )
        with tempfile.TemporaryDirectory() as temp_dir:
            log_path = Path(temp_dir) / "CHEMBL123_vina.log"
            with self.assertRaisesRegex(RuntimeError, "see CHEMBL123_vina.log for full output"):
                wet_lab._run_command(
                    ["vina"],
                    timeout=10,
                    failure="Vina docking failed",
                    log_path=log_path,
                )
            self.assertIn("Usage: vina", log_path.read_text(encoding="utf-8"))

    @patch("wet_lab.requests.get")
    def test_alpha_fold_download_creates_run_directory_before_saving_structure(self, get):
        pdb_data = "ATOM      1  CA  GLY A   1       1.000   2.000   3.000\n"
        get.side_effect = [
            FakeStructureResponse([{"pdbUrl": "https://example.test/model.pdb"}]),
            FakeStructureResponse(content=pdb_data.encode("ascii"), text=pdb_data),
        ]

        with tempfile.TemporaryDirectory() as temp_dir:
            run_dir = Path(temp_dir) / "nested" / "run"
            structure_path, structure_url = wet_lab._fetch_alphafold_structure("P15056", run_dir)

            self.assertTrue(structure_path.is_file())
            self.assertEqual(structure_path.read_text(encoding="ascii"), pdb_data)
            self.assertEqual(structure_url, "https://example.test/model.pdb")

    @patch("wet_lab.requests.get")
    def test_resolves_exact_gene_and_prefers_full_reviewed_uniprot_record(self, get):
        get.return_value = FakeResponse({"results": [
            {
                "primaryAccession": "A0A000",
                "entryType": "UniProtKB unreviewed (TrEMBL)",
                "genes": [{"geneName": {"value": "EGFR"}}],
                "proteinDescription": {"flag": "Fragment"},
            },
            {
                "primaryAccession": "P00533",
                "entryType": "UniProtKB reviewed (Swiss-Prot)",
                "genes": [{"geneName": {"value": "EGFR"}}],
                "proteinDescription": {
                    "recommendedName": {"fullName": {"value": "EGFR protein"}}
                },
            },
            {
                "primaryAccession": "P00001",
                "entryType": "UniProtKB reviewed (Swiss-Prot)",
                "genes": [{"geneName": {"value": "NOT_EGFR"}}],
            },
        ]})

        result = wet_lab._get_uniprot_record("EGFR")

        self.assertEqual(result["accession"], "P00533")
        self.assertEqual(result["protein_name"], "EGFR protein")

    def test_extracts_best_mode_affinity_from_vina_output(self):
        output = "-----+------------+----------+----------\n  1       -8.4      0.000      0.000\n"
        self.assertEqual(wet_lab._extract_affinity(output), -8.4)
        self.assertIsNone(wet_lab._extract_affinity("No docking modes found"))

    @patch("wet_lab._persist_run", side_effect=lambda _run_dir, result: result)
    @patch("wet_lab.shutil.which", return_value=None)
    def test_missing_docking_tools_return_a_failed_report(self, _which, _persist):
        result = wet_lab.run_docking("EGFR")
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["error_stage"], "Check docking software")
        self.assertIn("obabel, fpocket, vina", result["error_message"])
        self.assertEqual(result["docking_results"], [])
        self.assertTrue(result["steps"])

    def test_builds_box_from_pocket_atoms(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            pocket = Path(temp_dir) / "pocket1_atm.pdb"
            pocket.write_text(
                "ATOM      1  C   GLY A   1       1.000   2.000   3.000  1.00 20.00           C\n"
                "ATOM      2  C   GLY A   1      11.000  12.000  13.000  1.00 20.00           C\n",
                encoding="ascii",
            )

            self.assertEqual(
                wet_lab._pocket_box(pocket),
                {
                    "center_x": 6.0,
                    "size_x": 20.0,
                    "center_y": 7.0,
                    "size_y": 20.0,
                    "center_z": 8.0,
                    "size_z": 20.0,
                },
            )

    @patch("wet_lab._run_command")
    def test_prepares_ligand_and_runs_vina_with_the_detected_box(self, run_command):
        with tempfile.TemporaryDirectory() as temp_dir:
            run_dir = Path(temp_dir)
            box = {
                "center_x": 1.0,
                "center_y": 2.0,
                "center_z": 3.0,
                "size_x": 20.0,
                "size_y": 21.0,
                "size_z": 22.0,
            }

            def create_outputs(command, **kwargs):
                if command[0] == "obabel":
                    Path(command[3]).write_text(
                        "ROOT\n"
                        "ATOM      1  C   UNL     1       1.000   2.000   3.000  1.00  0.00    +0.000 C \n"
                        "ENDROOT\n",
                        encoding="ascii",
                    )
                    return ""
                output = Path(command[command.index("--out") + 1])
                output.write_text("docked pose\n", encoding="ascii")
                kwargs["log_path"].write_text("  1       -8.4      0.000      0.000\n", encoding="ascii")
                return ""

            run_command.side_effect = create_outputs
            progress = []
            result = wet_lab._dock_candidate(
                {
                    "drug_name": "Example",
                    "molecule_chembl_id": "CHEMBL123",
                    "canonical_smiles": "CCO",
                },
                obabel="obabel",
                vina="vina",
                receptor_path=run_dir / "receptor.pdbqt",
                box=box,
                run_dir=run_dir,
                progress_callback=progress.append,
            )

            self.assertEqual(result["binding_affinity_kcal_mol"], -8.4)
            vina_command = run_command.call_args_list[1].args[0]
            self.assertNotIn("--log", vina_command)
            self.assertEqual(vina_command[vina_command.index("--center_x") + 1], "1.0")
            self.assertEqual(vina_command[vina_command.index("--size_z") + 1], "22.0")
            self.assertEqual(vina_command[vina_command.index("--exhaustiveness") + 1], "8")
            ligand_command = run_command.call_args_list[0].args[0]
            self.assertIn("-r", ligand_command)
            self.assertTrue(any("Positioned ligand" in step for step in progress))

    @patch("wet_lab.requests.get")
    def test_uses_exact_uniprot_accession_for_chembl_compound_lookup(self, get):
        get.side_effect = [
            FakeResponse({"targets": [
                {
                    "target_chembl_id": "CHEMBL_WRONG",
                    "target_type": "SINGLE PROTEIN",
                    "organism": "Homo sapiens",
                    "target_components": [{"accession": "P00000"}],
                },
                {
                    "target_chembl_id": "CHEMBL_TARGET",
                    "target_type": "SINGLE PROTEIN",
                    "organism": "Homo sapiens",
                    "confidence_score": 9,
                    "target_components": [{"accession": "P00533"}],
                },
            ]}),
            FakeResponse({"mechanisms": [{
                "molecule_chembl_id": "CHEMBL123",
                "action_type": "INHIBITOR",
                "mechanism_of_action": "Blocks the target",
            }]}),
            FakeResponse({"pref_name": "Example compound", "max_phase": 4,
                          "molecule_structures": {"canonical_smiles": "CCO"}}),
        ]

        result = wet_lab._get_drug_candidates("P00533")

        self.assertEqual(result[0]["target_chembl_id"], "CHEMBL_TARGET")
        self.assertEqual(result[0]["canonical_smiles"], "CCO")
        self.assertEqual(get.call_args_list[0].kwargs["params"]["target_components__accession"], "P00533")

    @patch("wet_lab._dock_candidate")
    @patch("wet_lab._run_command")
    @patch("wet_lab._pocket_box", return_value={"center_x": 1, "center_y": 2, "center_z": 3,
                                               "size_x": 20, "size_y": 20, "size_z": 20})
    @patch("wet_lab._find_top_pocket")
    @patch("wet_lab._fetch_alphafold_structure")
    @patch("wet_lab._get_drug_candidates")
    @patch("wet_lab._get_uniprot_record")
    @patch("wet_lab._require_tools", return_value={"obabel": "obabel", "fpocket": "fpocket", "vina": "vina"})
    def test_docking_run_saves_manifest_and_ranks_actual_results(
        self,
        _tools,
        get_target,
        get_candidates,
        fetch_structure,
        find_pocket,
        _box,
        run_command,
        dock_candidate,
    ):
        self.addCleanup(setattr, wet_lab, "__file__", wet_lab.__file__)
        with tempfile.TemporaryDirectory() as temp_dir:
            wet_lab.__file__ = str(Path(temp_dir) / "wet_lab.py")
            get_target.return_value = {
                "accession": "P00533",
                "gene_name": "EGFR",
                "protein_name": "Epidermal growth factor receptor",
            }
            get_candidates.return_value = [
                {"drug_name": "A", "molecule_chembl_id": "CHEMBL1", "target_chembl_id": "CHEMBL_TARGET",
                 "canonical_smiles": "CC"},
                {"drug_name": "B", "molecule_chembl_id": "CHEMBL2", "target_chembl_id": "CHEMBL_TARGET",
                 "canonical_smiles": "CCC"},
            ]

            def make_structure(accession, run_dir):
                run_dir.mkdir(parents=True, exist_ok=True)
                structure = run_dir / "protein_alphafold.pdb"
                structure.write_text("ATOM structure\n", encoding="ascii")
                return structure, "https://example.test/structure.pdb"

            fetch_structure.side_effect = make_structure
            pocket_path = Path(temp_dir) / "pocket1_atm.pdb"
            pocket_path.write_text("ATOM pocket\n", encoding="ascii")
            find_pocket.return_value = (1, pocket_path)
            dock_candidate.side_effect = [
                {"compound": "A", "molecule_chembl_id": "CHEMBL1",
                 "binding_affinity_kcal_mol": -7.1, "docked_pose": "CHEMBL1_docked.pdbqt"},
                {"compound": "B", "molecule_chembl_id": "CHEMBL2",
                 "binding_affinity_kcal_mol": -8.2, "docked_pose": "CHEMBL2_docked.pdbqt"},
            ]

            def make_receptor(command, **kwargs):
                Path(command[3]).write_text(
                    "HEADER                                            01-AUG-25\n"
                    "TITLE     AlphaFold receptor\n"
                    "ATOM      1  C   GLY A   1       1.000   2.000   3.000  1.00  0.00 +0.000 C\n"
                    "END\n",
                    encoding="ascii",
                )
                return ""

            run_command.side_effect = make_receptor
            result = wet_lab.run_docking(" egfr ")

            self.assertEqual(result["best_candidate"], "B")
            self.assertEqual(result["affinity_score"], -8.2)
            self.assertTrue(result["generated_at"])
            self.assertEqual(result["docking_results"][0]["target_chembl_id"], "CHEMBL_TARGET")
            manifest_path = (
                Path(temp_dir) / "data" / "wet_lab_runs" / result["run_id"] / "run_metadata.json"
            )
            receptor = manifest_path.parent / "protein_receptor.pdbqt"
            self.assertNotIn("HEADER", receptor.read_text(encoding="ascii"))
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            self.assertEqual(manifest["pocket_id"], 1)
            self.assertEqual(manifest["docking_results"][0]["max_phase"], None)

            dock_candidate.side_effect = [
                {"compound": "A", "molecule_chembl_id": "CHEMBL1", "error": "Vina failed for CHEMBL1"},
                {"compound": "B", "molecule_chembl_id": "CHEMBL2", "error": "Vina failed for CHEMBL2"},
            ]
            failed_result = wet_lab.run_docking("EGFR")

            self.assertEqual(failed_result["status"], "failed")
            self.assertEqual(failed_result["error_message"], "No candidate completed docking successfully.")
            self.assertEqual(len(failed_result["docking_results"]), 2)
            self.assertEqual(failed_result["docking_results"][0]["error"], "Vina failed for CHEMBL1")
            failed_manifest = (
                Path(temp_dir) / "data" / "wet_lab_runs" / failed_result["run_id"] / "run_metadata.json"
            )
            self.assertTrue(failed_manifest.is_file())

    @patch("wet_lab._require_tools", side_effect=HTTPException(status_code=503, detail="Install docking tools."))
    def test_failed_run_streams_steps_and_persists_a_report(self, _tools):
        original_file = wet_lab.__file__
        self.addCleanup(setattr, wet_lab, "__file__", original_file)
        with tempfile.TemporaryDirectory() as temp_dir:
            wet_lab.__file__ = str(Path(temp_dir) / "wet_lab.py")
            streamed_steps = []
            result = wet_lab.run_docking("EGFR", progress_callback=streamed_steps.append)

            self.assertEqual(result["status"], "failed")
            self.assertEqual(result["error_stage"], "Check docking software")
            self.assertTrue(any("Checking Open Babel" in step for step in streamed_steps))
            self.assertEqual(result["steps"], streamed_steps)
            manifest_path = (
                Path(temp_dir) / "data" / "wet_lab_runs" / result["run_id"] / "run_metadata.json"
            )
            self.assertTrue(manifest_path.is_file())
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            self.assertEqual(manifest["error_message"], "Install docking tools.")


if __name__ == "__main__":
    unittest.main()
