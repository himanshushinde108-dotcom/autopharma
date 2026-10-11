import requests
import time

def query_variant_effect(chrom: str, pos: int, ref: str, alt: str, max_retries: int = 3):
    url = "https://rest.ensembl.org/vep/human/region"
    variant_str = f"{chrom}:{pos}-{pos}:1/{alt}"
    
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json"
    }
    payload = {"variants": [variant_str]}
    
    for attempt in range(max_retries):
        try:
            print(f"Attempt {attempt + 1}: Connecting to Ensembl for {variant_str}...")
            
            response = requests.post(url, headers=headers, json=payload, timeout=15)
            
            # If server asks us to slow down (429 Too Many Requests) or is busy
            if response.status_code == 429 or response.status_code >= 500:
                print(f"Server busy (Error {response.status_code}). Waiting to retry...")
                time.sleep(2 ** attempt) # Waits 1s, then 2s, then 4s
                continue
                
            response.raise_for_status() # Raise error for other bad responses
            
            data = response.json()
            if not data:
                return {"error": "No annotations found"}
                
            result = data[0]
            consequences = result.get("transcript_consequences", [])
            
            return {
                "input_coordinate": variant_str,
                "affected_gene": consequences[0].get("gene_symbol", "Unknown") if consequences else "Unknown",
                "mutation_impact": consequences[0].get("consequence_terms", ["Unknown"])[0] if consequences else "Unknown",
                "most_severe_consequence": result.get("most_severe_consequence", "Unknown")
            }
            
        except requests.exceptions.RequestException as e:
            print(f"Network error: {e}")
            time.sleep(2 ** attempt)
            
    return {"error": "Failed to connect to Ensembl after multiple attempts."}

if __name__ == "__main__":
    annotation = query_variant_effect(chrom="17", pos=7674220, ref="C", alt="T")
    print("\n--- Ensembl VEP Response ---")
    print(annotation)