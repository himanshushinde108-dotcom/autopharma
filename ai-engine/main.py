import pandas as pd
import time
import json
from ai_agent import initialize_agent, run_analysis
from pathlib import Path

def parse_vcf(file_path: str) -> pd.DataFrame:
    """Reads a VCF file using Pandas and extracts the critical columns."""
    print(f"Loading patient data from {file_path}...")
    
    # Read the VCF, skipping the metadata header lines (which start with '##')
    with open(file_path, 'r') as file:
        skip_lines = 0
        for line in file:
            if line.startswith('##'):
                skip_lines += 1
            else:
                break
                
    # Load into a Pandas DataFrame
    df = pd.read_csv(file_path, sep='\t', skiprows=skip_lines)
    
    # Rename columns to make them easier to work with
    df.rename(columns={'#CHROM': 'CHROM'}, inplace=True)
    
    return df

def run_autopharma_pipeline(vcf_path: str):
    """The main production loop that feeds VCF data to the AI Agent."""
    
    # 1. Parse the VCF File
    try:
        patient_data = parse_vcf(vcf_path)
    except FileNotFoundError:
        print(f"[ERROR] Could not find the VCF file at {vcf_path}")
        return []

    # 2. Boot up the AI Agent
    print("\nBooting AutoPharma AI Agent...")
    agent = initialize_agent()
    
    print(f"\nFound {len(patient_data)} mutations in patient file. Starting analysis...\n")
    print("=" * 60)
    
    # This list will hold all the reports to send back to the web frontend
    all_results = []
    
    # 3. Loop through every mutation in the Pandas DataFrame
    for index, row in patient_data.iterrows():
        chrom = row['CHROM']
        pos = row['POS']
        ref = row['REF']
        alt = row['ALT']
        
        mutation_id = f"chr{chrom}:{pos}{ref}>{alt}"
        print(f"\n>>> Analyzing Mutation {index + 1}: {mutation_id}")
        
        # Format the dynamic prompt for the AI
        dynamic_prompt = (
            f"Analyze this genetic mutation: Chromosome {chrom}, Position {pos}, "
            f"Reference allele {ref}, Alternate allele {alt}. "
            "First identify the broken gene, then find FDA-approved drugs for it."
        )
        
        # Feed it to the agent and capture the returned report
        report = run_analysis(agent, dynamic_prompt)
        
        # Package the result for the frontend
        result_data = {
            "mutation_id": mutation_id,
            "clinical_report": report
        }
        all_results.append(result_data)
        
        print("=" * 60)
        
        # Rate limit protection (don't sleep after the very last mutation)
        if index < len(patient_data) - 1:
            print("Sleeping for 15 seconds to respect API rate limits...")
            time.sleep(15)

    # 4. Save results to local JSON for backup
    output_path = Path(__file__).parent.resolve() / "autopharma_results.json"
    with open(output_path, "w") as f:
        json.dump(all_results, f, indent=4)
    print(f"\n[INFO] Saved full report to {output_path.name}")
        
    # 5. Return the results so the FastAPI server can send them to React
    return all_results

if __name__ == "__main__":
    # 1. Create the Path object pointing to the ai-engine folder
    BASE_DIR = Path(__file__).parent.resolve()
    
    # 2. Chain the folders together using the Path object
    VCF_FILE_PATH = BASE_DIR / "data" / "sample_patient.vcf" 
    
    # Run the pipeline locally from the terminal
    run_autopharma_pipeline(VCF_FILE_PATH)