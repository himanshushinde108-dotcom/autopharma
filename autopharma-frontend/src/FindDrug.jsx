import  { useState } from 'react';
import { useNavigate } from 'react-router-dom';

export default function FindDrug() {
  const [file, setFile] = useState(null);
  const [loading, setLoading] = useState(false);
  const [report, setReport] = useState([]);
  const navigate = useNavigate();

  const handleUpload = async () => {
    if (!file) return;
    setLoading(true);
    const formData = new FormData();
    formData.append("file", file);

    try {
      // Hits your running FastAPI server
      const res = await fetch("http://localhost:8000/api/analyze-vcf", {
        method: "POST",
        body: formData
      });
      const data = await res.json();
      setReport(data.results || []);
    } catch (error) {
      console.error("Error analyzing VCF:", error);
      alert("Failed to connect to AI Engine. Is the FastAPI server running?");
    }
    setLoading(false);
  };

  return (
    <div style={{ padding: '32px', maxWidth: '800px', margin: '0 auto' }}>
      <h2>Clinical Genomic Repurposing</h2>
      <div style={{ background: '#f8fafc', padding: '24px', borderRadius: '8px', border: '1px solid #e2e8f0', marginBottom: '24px' }}>
        <input type="file" accept=".vcf" onChange={e => setFile(e.target.files[0])} style={{ marginBottom: '16px', display: 'block' }} />
        <button 
          onClick={handleUpload} 
          disabled={loading || !file}
          style={{ background: '#2563eb', color: 'white', padding: '10px 20px', border: 'none', borderRadius: '6px', cursor: 'pointer' }}
        >
          {loading ? "AI is Analyzing Mutations (May take a few minutes)..." : "Analyze Patient VCF"}
        </button>
      </div>

      <div>
        {report.map((item, idx) => {
          // The trigger logic looking for the agent's specific phrase
          const requiresWetLab = item.clinical_report?.includes("Transfer to Wet Lab recommended");
          
          return (
            <div key={idx} style={{ border: "1px solid #cbd5e1", padding: '20px', marginBottom: '16px', borderRadius: '8px' }}>
              <h4 style={{ margin: '0 0 12px 0', color: '#0f172a' }}>Variant: {item.mutation_id}</h4>
              <p style={{ whiteSpace: 'pre-wrap', lineHeight: '1.6', color: '#334155' }}>{item.clinical_report}</p>

              {requiresWetLab && (
                <div style={{ background: "#fffbeb", borderLeft: '4px solid #f59e0b', padding: '16px', marginTop: '16px', borderRadius: '0 8px 8px 0' }}>
                  <strong style={{ color: '#b45309' }}>⚠️ No approved drug matched. Target candidate detected.</strong>
                  <br />
                  <button 
                    style={{ marginTop: '12px', background: "#10b981", color: "#fff", border: "none", padding: "10px 16px", borderRadius: "6px", cursor: "pointer", fontWeight: 'bold' }}
                    onClick={() => navigate(`/wet-lab?gene=TP53`)} 
                  >
                    Approve Transfer to Wet Lab ➔
                  </button>
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}