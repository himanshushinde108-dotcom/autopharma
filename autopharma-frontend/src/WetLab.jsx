import { useState } from 'react';
import { useSearchParams } from 'react-router-dom';

export default function WetLab() {
  const [searchParams] = useSearchParams();
  
  // Initialize state directly from the URL parameter to avoid double-renders
  const [gene, setGene] = useState(searchParams.get("gene") || "");
  const [simulating, setSimulating] = useState(false);
  const [results, setResults] = useState(null);

  const runSimulation = async () => {
    if (!gene) return;
    setSimulating(true);
    try {
      const res = await fetch("http://localhost:8000/api/wet-lab/simulate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ gene_name: gene })
      });
      const data = await res.json();
      setResults(data);
    } catch (error) {
      console.error("Simulation failed:", error);
      alert("Simulation failed. Is the backend server running?");
    }
    setSimulating(false);
  };

  return (
    <div style={{ padding: '32px', maxWidth: '800px', margin: '0 auto' }}>
      <h2>In-Silico Molecular Docking</h2>
      
      <div style={{ background: '#f8fafc', padding: '24px', borderRadius: '8px', border: '1px solid #e2e8f0', marginBottom: '24px' }}>
        <label style={{ display: 'block', marginBottom: '8px', fontWeight: 'bold' }}>Protein Target (Gene/UniProt ID): </label>
        <input 
          type="text" 
          value={gene} 
          onChange={e => setGene(e.target.value)} 
          placeholder="e.g. TP53" 
          style={{ padding: '10px', width: '200px', marginRight: '16px', borderRadius: '4px', border: '1px solid #cbd5e1' }}
        />
        <button 
          onClick={runSimulation} 
          disabled={simulating || !gene}
          style={{ background: "#4f46e5", color: "#fff", border: "none", padding: "10px 20px", borderRadius: "6px", cursor: "pointer", fontWeight: 'bold' }}
        >
          {simulating ? "Executing Docking Physics..." : "Run Docking Simulation"}
        </button>
      </div>

      {results && (
        <div style={{ background: "#f0fdf4", border: '1px solid #bbf7d0', padding: '24px', borderRadius: '8px' }}>
          <h3 style={{ color: '#166534', marginTop: 0 }}>Simulation Complete: {results.target_gene}</h3>
          <p><strong>AlphaFold Model Used:</strong> {results.pdb_structure}</p>
          <p><strong>Top Candidate:</strong> {results.best_candidate} ({results.affinity_score} kcal/mol)</p>
          
          <table style={{ width: '100%', marginTop: '20px', borderCollapse: 'collapse' }}>
            <thead>
              <tr style={{ background: '#dcfce7', textAlign: 'left' }}>
                <th style={{ padding: '12px', borderBottom: '2px solid #bbf7d0' }}>Compound Scaffold</th>
                <th style={{ padding: '12px', borderBottom: '2px solid #bbf7d0' }}>Binding Energy</th>
                <th style={{ padding: '12px', borderBottom: '2px solid #bbf7d0' }}>Confidence</th>
              </tr>
            </thead>
            <tbody>
              {results.docking_results.map((c, i) => (
                <tr key={i} style={{ borderBottom: '1px solid #bbf7d0' }}>
                  <td style={{ padding: '12px' }}>{c.compound}</td>
                  <td style={{ padding: '12px', fontWeight: 'bold' }}>{c.binding_affinity_kcal_mol}</td>
                  <td style={{ padding: '12px' }}>{c.confidence}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}