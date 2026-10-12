import json
from collections.abc import Callable
from pathlib import Path

import pandas as pd

from agent_tools import (
    drug_target_search,
    ensembl_variant_predictor,
    pubmed_literature_search,
)


def parse_vcf(file_path: str) -> pd.DataFrame:
    """Read VCF records and retain the original columns for the report."""
    with open(file_path, "r", encoding="utf-8") as file:
        skip_lines = 0
        for line in file:
            if line.startswith("##"):
                skip_lines += 1
            else:
                break

    patient_data = pd.read_csv(file_path, sep="\t", skiprows=skip_lines)
    patient_data.rename(columns={"#CHROM": "CHROM"}, inplace=True)
    required_columns = {"CHROM", "POS", "REF", "ALT"}
    missing_columns = required_columns.difference(patient_data.columns)
    if missing_columns:
        raise ValueError(f"VCF is missing required columns: {', '.join(sorted(missing_columns))}")
    return patient_data


def _value_or_empty(value: object) -> str:
    if pd.isna(value):
        return ""
    return str(value)


def _clinical_summary(
    mutation_id: str,
    gene_name: str,
    annotation: dict,
    drug_candidates: list[dict],
    literature: list[dict],
) -> str:
    impact = annotation.get("most_severe_consequence") or annotation.get("mutation_impact", "Unknown")
    usable_candidates = [drug for drug in drug_candidates if not drug.get("error")]
    lookup_errors = [
        entry["error"]
        for entry in [*drug_candidates, *literature]
        if entry.get("error")
    ]
    literature_records = [article for article in literature if not article.get("error")]

    if gene_name == "Unknown":
        if annotation.get("error"):
            return (
                f"{mutation_id}: Ensembl annotation could not be completed: {annotation['error']} "
                "No target-specific drug search was performed."
            )
        return (
            f"{mutation_id}: Ensembl did not resolve an affected gene. "
            "No target-specific drug search was performed. Variant consequence alone does not establish "
            "pathogenicity or a treatment recommendation."
        )

    summary = (
        f"{mutation_id} maps to {gene_name} in Ensembl. The reported consequence is {impact}. "
        "This annotation describes predicted molecular effect; it does not establish that the variant "
        "causes disease or predicts treatment response."
    )
    if not usable_candidates:
        if lookup_errors:
            return (
                f"{summary} Evidence lookup did not complete: {'; '.join(lookup_errors)} "
                "Review the lookup notes before drawing conclusions."
            )
        return (
            f"{summary} ChEMBL returned no target-linked drug mechanism for this lookup. "
            "Further target validation, including wet-lab review, is recommended; this does not establish "
            "that no approved treatment exists."
        )

    mechanisms = [
        f"{drug.get('drug_name', 'Unnamed candidate')}: {drug.get('mechanism') or drug.get('action_type') or 'mechanism not provided'}"
        for drug in usable_candidates
    ]
    summary += " ChEMBL target/mechanism records: " + "; ".join(mechanisms) + "."
    if literature_records:
        summary += f" PubMed returned {len(literature_records)} literature record(s) for the target and candidate compounds."
    else:
        if lookup_errors:
            summary += " PubMed evidence could not be fully collected; see lookup notes."
        else:
            summary += " PubMed returned no matching records for the target and candidate compounds."
    summary += (
        " These records provide research context, not proof that a drug will work for this patient's "
        "variant; clinical review is required."
    )
    return summary


def run_autopharma_pipeline(
    vcf_path: str | Path,
    progress_callback: Callable[[str], None] | None = None,
) -> list[dict]:
    """Annotate each VCF variant, gather target/drug/literature evidence, and build a report."""
    patient_data = parse_vcf(str(vcf_path))
    total = len(patient_data)
    all_results = []

    def report_progress(message: str) -> None:
        print(message)
        if progress_callback:
            progress_callback(message)

    report_progress(f"VCF validated. Found {total} variant(s); beginning Ensembl annotation.")

    for index, row in patient_data.iterrows():
        chrom = _value_or_empty(row["CHROM"]).removeprefix("chr")
        pos = int(row["POS"])
        ref = _value_or_empty(row["REF"])
        alt = _value_or_empty(row["ALT"])
        mutation_id = f"chr{chrom}:{pos}{ref}>{alt}"

        report_progress(f"Variant {index + 1}/{total}: querying Ensembl VEP for gene and consequence...")
        annotation = ensembl_variant_predictor.invoke({
            "chrom": chrom,
            "pos": pos,
            "ref": ref,
            "alt": alt,
        })
        gene_name = annotation.get("affected_gene", "Unknown")
        has_gene = gene_name not in ("", "Unknown")

        drug_candidates: list[dict] = []
        literature: list[dict] = []
        if has_gene:
            report_progress(f"Ensembl mapped {mutation_id} to {gene_name}; checking ChEMBL target mechanisms...")
            drug_candidates = drug_target_search.invoke({"gene_name": gene_name})
            if drug_candidates and not drug_candidates[0].get("error"):
                for candidate in drug_candidates:
                    drug_name = candidate.get("drug_name")
                    if not drug_name:
                        continue
                    report_progress(f"Searching PubMed for {gene_name} and {drug_name}...")
                    matches = pubmed_literature_search.invoke({
                        "query": f'"{gene_name}" AND "{drug_name}"'
                    })
                    literature.extend(
                        {**article, "candidate_drug": drug_name}
                        for article in matches
                    )
            else:
                report_progress(f"ChEMBL found no usable target/drug records for {gene_name}.")
        else:
            report_progress(f"Ensembl could not resolve a gene for {mutation_id}; skipping target lookup.")

        variant_details = {
            "chromosome": chrom,
            "position": pos,
            "reference_allele": ref,
            "alternate_allele": alt,
            "vcf_id": _value_or_empty(row.get("ID", "")),
            "quality": _value_or_empty(row.get("QUAL", "")),
            "filter": _value_or_empty(row.get("FILTER", "")),
            "info": _value_or_empty(row.get("INFO", "")),
            "format": _value_or_empty(row.get("FORMAT", "")),
        }
        sample_columns = [
            column for column in patient_data.columns
            if column not in {"CHROM", "POS", "ID", "REF", "ALT", "QUAL", "FILTER", "INFO", "FORMAT"}
        ]
        variant_details["sample_genotypes"] = {
            str(column): _value_or_empty(row[column]) for column in sample_columns
        }

        summary = _clinical_summary(
            mutation_id, gene_name, annotation, drug_candidates, literature
        )
        drug_lookup_failed = any(candidate.get("error") for candidate in drug_candidates)
        if not has_gene:
            analysis_status = "annotation_failed" if annotation.get("error") else "gene_unresolved"
        elif drug_lookup_failed:
            analysis_status = "drug_lookup_failed"
        elif not drug_candidates:
            analysis_status = "no_target_drug_found"
        else:
            analysis_status = "evidence_found"
        result = {
            "mutation_id": mutation_id,
            "variant_details": variant_details,
            "gene_name": gene_name,
            "ensembl_annotation": annotation,
            "drug_candidates": drug_candidates,
            "literature": literature,
            "analysis_status": analysis_status,
            "wet_lab_recommended": analysis_status == "no_target_drug_found",
            "clinical_report": summary,
        }
        all_results.append(result)
        report_progress(f"Completed evidence collection for {mutation_id}.")

    output_path = Path(__file__).parent.resolve() / "autopharma_results.json"
    with open(output_path, "w", encoding="utf-8") as output_file:
        json.dump(all_results, output_file, indent=2)
    report_progress(f"Analysis complete. Full structured report saved to {output_path.name}.")
    return all_results


if __name__ == "__main__":
    base_dir = Path(__file__).parent.resolve()
    run_autopharma_pipeline(base_dir / "data" / "sample_patient.vcf")
