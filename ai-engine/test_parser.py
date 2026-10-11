import io
import pandas as pd

def parse_vcf(file_path: str):
    """Parses a VCF file and returns a cleaned list of variant dictionaries."""
    with open(file_path, "r") as f:
        lines = f.readlines()

    # Find the header row starting with #CHROM
    header_idx = None
    for idx, line in enumerate(lines):
        if line.startswith("#CHROM"):
            header_idx = idx
            break

    if header_idx is None:
        raise ValueError("Invalid VCF: No #CHROM header row found.")

    # Read data into DataFrame starting from the header line
    vcf_df = pd.read_csv(io.StringIO("".join(lines[header_idx:])), sep="\t")
    vcf_df.rename(columns={"#CHROM": "CHROM"}, inplace=True)

    # Filter only high-confidence variants that passed QA
    filtered_df = vcf_df[vcf_df["FILTER"] == "PASS"]

    parsed_records = []
    for _, row in filtered_df.iterrows():
        is_novel = (row["ID"] == ".")
        record = {
            "chrom": str(row["CHROM"]),
            "pos": int(row["POS"]),
            "id": None if is_novel else str(row["ID"]),
            "ref": str(row["REF"]),
            "alt": str(row["ALT"]),
            "qual": float(row["QUAL"]),
            "is_novel": is_novel
        }
        parsed_records.append(record)

    return parsed_records

if __name__ == "__main__":
    records = parse_vcf("data/sample_patient.vcf")
    print(f"Extracted {len(records)} variants successfully:\n")
    for r in records:
        print(r)