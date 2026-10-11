from langchain_core.tools import tool
import requests
import time
from chembl_webresource_client.new_client import new_client
from pathlib import Path

@tool
def ensembl_variant_predictor(chrom: str, pos: int, ref: str, alt: str) -> dict:
    """
    Use this tool when you are given an unknown or novel genetic mutation (where the ID is missing or '.').
    You must provide the chromosome (chrom), position (pos), reference base (ref), and alternate base (alt).
    This tool queries the Ensembl VEP API and returns the name of the affected gene and the biological impact.
    """
    url = "https://rest.ensembl.org/vep/human/region"
    variant_str = f"{chrom}:{pos}-{pos}:1/{alt}"
    
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    payload = {"variants": [variant_str]}
    
    # Retry logic
    for attempt in range(3):
        try:
            response = requests.post(url, headers=headers, json=payload, timeout=15)
            if response.status_code == 429 or response.status_code >= 500:
                time.sleep(2 ** attempt)
                continue
                
            response.raise_for_status()
            data = response.json()
            
            if not data:
                return {"error": "No annotations found"}
                
            result = data[0]
            consequences = result.get("transcript_consequences", [])
            
            return {
                "affected_gene": consequences[0].get("gene_symbol", "Unknown") if consequences else "Unknown",
                "mutation_impact": consequences[0].get("consequence_terms", ["Unknown"])[0] if consequences else "Unknown"
            }
            
        except requests.exceptions.RequestException:
            time.sleep(2 ** attempt)
            
    return {"error": "Failed to connect to Ensembl database."}

@tool
def drug_target_search(gene_name: str) -> list:
    """
    Use this tool to find existing FDA-approved drugs that target a specific gene or protein.
    Provide the gene symbol (e.g., 'TP53' or 'EGFR'). 
    It returns a short list of candidate drugs and how they interact with the target.
    """
    try:
        print(f"  [Pharmacist] Searching ChEMBL for target: {gene_name}...")
        target = new_client.target
        target_results = target.filter(target_synonym__icontains=gene_name).only(['target_chembl_id'])
        
        # Convert lazy queryset to a list to check if it's empty
        target_list = list(target_results)
        if not target_list:
            return [{"error": f"No chemical targets found in ChEMBL for {gene_name}"}]
            
        target_id = target_list[0]['target_chembl_id']
        print(f"  [Pharmacist] Found ChEMBL Target ID: {target_id}. Looking for drugs...")
        
        mechanism = new_client.mechanism
        drug_results = mechanism.filter(target_chembl_id=target_id)
        drug_list = list(drug_results)
        
        if not drug_list:
            return [{"error": f"No known drugs found targeting {gene_name}"}]
        
        drugs = []
        seen = set()
        for entry in drug_list:
            drug_id = entry.get('molecule_chembl_id')
            if not drug_id: continue
                
            # Fetch the human-readable molecule name
            molecule = new_client.molecule.get(drug_id)
            pref_name = molecule.get('pref_name') if molecule else None
            
            if pref_name and pref_name not in seen:
                seen.add(pref_name)
                drugs.append({
                    "drug_name": pref_name,
                    "action_type": entry.get('action_type', 'Unknown'),
                    "mechanism": entry.get('mechanism_of_action', 'Unknown')
                })
            
            if len(drugs) >= 3:
                break
                
        return drugs
        
    except Exception as e:
        print(f"  [Pharmacist] ChEMBL API Error: {e}")
        return [{"error": f"ChEMBL API failed: {str(e)}"}]



@tool
def fetch_alphafold_structure(uniprot_id: str) -> str:
    """
    Fetches the 3D protein structure (.pdb file) for a given UniProt ID or gene identifier
    from the AlphaFold EBI database. Use this tool when no known drugs exist or a novel
    mutant requires structural modeling for molecular docking.
    """
    print(f"  [Wet Lab] -> Querying AlphaFold Database for ID: {uniprot_id}...")
    
    url = f"https://alphafold.ebi.ac.uk/api/prediction/{uniprot_id}"
    
    try:
        response = requests.get(url, timeout=20)
        if response.status_code != 200:
            return f"AlphaFold lookup returned status {response.status_code}. Protein structure not found."
            
        data = response.json()
        if not data or not isinstance(data, list):
            return "No structural data returned by AlphaFold for this identifier."
            
        pdb_url = data[0].get("pdbUrl")
        if not pdb_url:
            return "PDB download URL missing in AlphaFold record."
            
        pdb_response = requests.get(pdb_url, timeout=30)
        
        base_dir = Path(__file__).parent.resolve()
        data_dir = base_dir / "data"
        data_dir.mkdir(parents=True, exist_ok=True)
        save_path = data_dir / f"{uniprot_id}_alphafold.pdb"
        
        with open(save_path, "wb") as f:
            f.write(pdb_response.content)
            
        return f"Success: 3D structure saved to {save_path.name}. Ready for molecular docking."
        
    except Exception as e:
        return f"Error downloading AlphaFold structure: {str(e)}"

@tool
def pubmed_literature_search(query: str) -> str:
    """
    Searches PubMed for scientific literature and clinical trials.
    Use this to find citations and PMIDs to back up drug repurposing claims.
    """
    print(f"  [Literature Layer] -> Searching PubMed for: {query}...")
    
    # NCBI E-utilities API
    url = f"https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi?db=pubmed&term={query}&retmode=json&retmax=3"
    
    try:
        response = requests.get(url, timeout=15)
        data = response.json()
        id_list = data.get("esearchresult", {}).get("idlist", [])
        
        if not id_list:
            return "No literature found for this query."
            
        # Fetch summaries for the found IDs
        ids_str = ",".join(id_list)
        summary_url = f"https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esummary.fcgi?db=pubmed&id={ids_str}&retmode=json"
        sum_response = requests.get(summary_url, timeout=15)
        sum_data = sum_response.json().get("result", {})
        
        results = []
        for uid in id_list:
            article = sum_data.get(uid, {})
            title = article.get("title", "Unknown Title")
            results.append(f"PMID: {uid} | Title: {title}")
            
        return "\n".join(results)
        
    except Exception as e:
        return f"Error connecting to PubMed: {str(e)}"
if __name__ == "__main__":
    # Let's test EGFR this time, which is a highly druggable cancer target
    test_gene = "EGFR"
    
    print(f"\n--- Testing Pharmacist Tool with {test_gene} ---")
    drug_results = drug_target_search.invoke({"gene_name": test_gene})
    
    print("\nResults:")
    for drug in drug_results:
        print(drug)