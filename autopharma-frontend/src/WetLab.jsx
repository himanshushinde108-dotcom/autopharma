import { useState } from 'react';
import { useSearchParams } from 'react-router-dom';

export default function WetLab() {
  const [searchParams] = useSearchParams();
  const [gene, setGene] = useState(() => searchParams.get('gene') || '');
  const [simulating, setSimulating] = useState(false);
  const [results, setResults] = useState(null);
  const [error, setError] = useState('');
  const [progress, setProgress] = useState([]);

  const runSimulation = async (targetGene = gene) => {
    const cleanGene = (targetGene || '').trim();
    if (!cleanGene) return;

    setSimulating(true);
    setError('');
    setResults(null);
    setProgress([]);
    let progressSteps = [];

    try {
      const res = await fetch('http://localhost:8000/api/wet-lab/simulate/stream', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ gene_name: cleanGene }),
      });

      if (!res.ok) {
        const data = await res.json().catch(() => ({}));
        const detail = typeof data.detail === 'string'
          ? data.detail
          : data.detail?.message || JSON.stringify(data.detail);
        throw new Error(detail || `Docking request failed (${res.status}).`);
      }
      if (!res.body) throw new Error('The backend did not provide a progress stream.');

      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buffer = '';
      let completed = false;

      const processEvents = (chunk) => {
        const frames = chunk.split(/\r?\n\r?\n/);
        buffer = frames.pop() || '';
        for (const frame of frames) {
          const dataLine = frame.split(/\r?\n/).find((line) => line.startsWith('data: '));
          if (!dataLine) continue;
          const event = JSON.parse(dataLine.slice(6));
          if (event.type === 'progress') {
            progressSteps = [...progressSteps, event.message];
            setProgress(progressSteps);
          } else if (event.type === 'complete') {
            const run = event.result;
            setResults(run);
            progressSteps = run.steps || progressSteps;
            setProgress(progressSteps);
            if (run.status === 'failed') {
              setError(`${run.error_stage}: ${run.error_message}`);
            } else if (run.status === 'partial') {
              setError(run.error_message || '');
            }
            completed = true;
          } else if (event.type === 'error') {
            throw new Error(event.message || 'The docking stream failed unexpectedly.');
          }
        }
      };

      try {
        while (true) {
          const { value, done } = await reader.read();
          if (done) break;
          buffer += decoder.decode(value, { stream: true });
          processEvents(buffer);
        }
        buffer += decoder.decode();
        if (buffer.trim()) processEvents(`${buffer}\n\n`);
      } finally {
        reader.releaseLock();
      }

      if (!completed) throw new Error('The docking stream ended before the report was returned.');

    } catch (err) {
      console.error('Docking run failed:', err);
      const message = err.message || 'Docking run failed.';
      const failedRun = {
        status: 'failed',
        generated_at: new Date().toISOString(),
        requested_gene: cleanGene.toUpperCase(),
        target: { gene_name: cleanGene.toUpperCase() },
        error_stage: 'Docking request',
        error_message: message,
        steps: [...progressSteps, `Run stopped: ${message}`],
        docking_results: [],
      };
      setResults(failedRun);
      setProgress(failedRun.steps);
      setError(`${failedRun.error_stage}: ${message}`);
    } finally {
      setSimulating(false);
    }
  };

  const targetName = results?.target?.gene_name || results?.requested_gene || gene.trim().toUpperCase();
  const dockingResults = results?.docking_results || [];
  const successfulDockings = dockingResults.filter(
    (candidate) => candidate.binding_affinity_kcal_mol !== undefined
  ).length;

  return (
    <div className="page-shell wet-lab-page">
      <section className="hero-card compact-hero">
        <div className="hero-copy">
          <span className="section-tag">In-silico docking</span>
          <h1>Dock target-linked compounds against a predicted protein pocket.</h1>
          <p>
            AutoPharma resolves a human gene to UniProt, retrieves its AlphaFold structure,
            detects a pocket with fpocket, and docks up to three ChEMBL candidates with AutoDock
            Vina. It uses the reference protein, not a patient-specific variant model. This is
            computational research, not a laboratory experiment or treatment advice.
          </p>
        </div>

        <div className="wet-lab-controls">
          <label htmlFor="gene-target">Protein target</label>
          <div className="input-row">
            <input
              id="gene-target"
              type="text"
              value={gene}
              onChange={(e) => setGene(e.target.value)}
              placeholder="Human gene symbol (e.g. EGFR)"
              maxLength={20}
              disabled={simulating}
            />
            <button
              className="primary-btn"
              onClick={() => runSimulation()}
              disabled={simulating || !gene.trim()}
            >
              {simulating ? 'Preparing and docking...' : 'Find compounds and dock'}
            </button>
          </div>
        </div>
      </section>

      {simulating && (
        <section className="results-panel docking-panel docking-progress" aria-live="polite">
          <div className="section-heading">
            <h2>Docking run in progress</h2>
            <span>{progress.length} step{progress.length === 1 ? '' : 's'} completed</span>
          </div>
          {progress.length === 0 ? (
            <p className="result-copy">Starting docking workflow...</p>
          ) : (
            <ol className="docking-progress-list">
              {progress.map((step, index) => <li key={`${index}-${step}`}>{step}</li>)}
              <li className="docking-progress-current">Working on the next step...</li>
            </ol>
          )}
        </section>
      )}

      {error && (
        <section className="results-panel docking-panel no-print" role="alert">
          <div className="alert-box">
            <strong>{error}</strong>
          </div>
        </section>
      )}

      {results && (
        <section className="results-panel docking-panel wet-lab-report">
          <div className="report-toolbar no-print">
            <span className="section-tag">AutoPharma · In-silico docking report</span>
            <div className="wet-lab-export-actions">
              <span>Select “Save as PDF” in the print dialog.</span>
              <button
                className="primary-btn"
                onClick={() => window.print()}
                aria-label="Save Wet Lab report as PDF"
              >
                Save as PDF
              </button>
            </div>
          </div>

          <header className="wet-lab-report-heading">
            <span className="result-kicker">Computational research report</span>
            <h1>{targetName} docking study</h1>
            <p>
              Generated {new Date(results.generated_at).toLocaleString()} · Run {results.run_id || 'not assigned'}
            </p>
            <span className={`status-badge ${results.status === 'completed' ? 'success' : 'warning'}`}>
              {results.status === 'completed'
                ? 'Docking completed'
                : results.status === 'partial'
                  ? 'Docking partially completed'
                  : 'Docking failed'}
            </span>
            <p>
              This report describes an in-silico docking run. It is not a physical wet-lab experiment,
              clinical assessment, or treatment recommendation.
            </p>
          </header>

          <section className="wet-lab-report-section">
            <h2>Executive summary</h2>
            {results.status === 'failed' ? (
              <p>
                The run stopped during <strong>{results.error_stage || 'docking'}</strong>:
                {' '}{results.error_message || 'The workflow did not complete.'}
              </p>
            ) : (
              <p>
                {successfulDockings} of {dockingResults.length} target-linked compounds completed
                docking against predicted pocket #{results.pocket_id} of the reference {targetName} protein.
                {results.best_candidate
                  ? ` The lowest predicted Vina score was ${results.affinity_score} kcal/mol for ${results.best_candidate}.`
                  : ''}
                {results.error_message ? ` ${results.error_message}` : ''}
              </p>
            )}
            <p className="report-muted">
              A more negative Vina score is a computational ranking signal under the selected setup,
              not a measured binding affinity.
            </p>
          </section>

          {(results.status === 'failed' || results.status === 'partial') && (
            <section className="wet-lab-report-section wet-lab-report-caveats">
              <h2>Failure details</h2>
              <p><strong>Stage:</strong> {results.error_stage || 'Docking workflow'}</p>
              <p><strong>Reason:</strong> {results.error_message || 'One or more steps did not complete.'}</p>
            </section>
          )}

          <div className="metric-grid">
            <div className="metric-card">
              <span>UniProt accession</span>
              <strong>{results.target?.accession || 'Not resolved'}</strong>
            </div>
            <div className="metric-card">
              <span>Protein model</span>
              <strong>{results.pdb_structure ? `AlphaFold · ${results.pdb_structure}` : 'Not downloaded'}</strong>
            </div>
            <div className="metric-card">
              <span>Predicted pocket</span>
              <strong>{results.pocket_id ? `fpocket #${results.pocket_id}` : 'Not detected'}</strong>
            </div>
            <div className="metric-card">
              <span>Docking configuration</span>
              <strong>
                Vina · exhaustiveness {results.docking_parameters?.exhaustiveness ?? '—'} ·{' '}
                {results.docking_parameters?.cpu_count ?? '—'} CPU
              </strong>
            </div>
          </div>

          <section className="wet-lab-report-section">
            <h2>Compound results</h2>
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Compound</th>
                    <th>Vina score (kcal/mol)</th>
                    <th>Max clinical phase (ChEMBL)</th>
                    <th>ChEMBL ID</th>
                  </tr>
                </thead>
                <tbody>
                  {dockingResults.length === 0 && (
                    <tr>
                      <td colSpan="4">
                        {results.candidate_count
                          ? `${results.candidate_count} target-linked compounds were found, but no docking results are available.`
                          : 'No target-linked compounds were available to dock.'}
                      </td>
                    </tr>
                  )}
                  {dockingResults.map((candidate, i) => (
                    <tr key={i}>
                      <td>{candidate.compound}</td>
                      <td>{candidate.binding_affinity_kcal_mol ?? `Not docked: ${candidate.error}`}</td>
                      <td>{candidate.max_phase ?? 'Not available'}</td>
                      <td>{candidate.molecule_chembl_id || 'Not available'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {dockingResults.length > 0 && (
              <div className="report-candidate-list wet-lab-compound-details">
                {dockingResults.map((candidate, i) => (
                  <article className="report-candidate" key={`${candidate.molecule_chembl_id}-${i}`}>
                    <h3>{candidate.compound}</h3>
                    <div className="report-detail-grid">
                      <div className="report-detail">
                        <span>Docking score</span>
                        <strong>
                          {candidate.binding_affinity_kcal_mol !== undefined
                            ? `${candidate.binding_affinity_kcal_mol} kcal/mol`
                            : candidate.error || 'No score returned'}
                        </strong>
                      </div>
                      <div className="report-detail">
                        <span>ChEMBL ID</span>
                        <strong>{candidate.molecule_chembl_id || 'Not available'}</strong>
                      </div>
                      <div className="report-detail">
                        <span>Target action</span>
                        <strong>{candidate.action_type || 'Not available'}</strong>
                      </div>
                      <div className="report-detail">
                        <span>Mechanism</span>
                        <strong>{candidate.mechanism || 'Not available'}</strong>
                      </div>
                      <div className="report-detail">
                        <span>Maximum clinical phase in ChEMBL</span>
                        <strong>{candidate.max_phase ?? 'Not available'}</strong>
                      </div>
                    </div>
                  </article>
                ))}
              </div>
            )}
          </section>

          <section className="wet-lab-report-section">
            <h2>Methods and reproducibility</h2>
            <div className="report-detail-grid">
              <div className="report-detail">
                <span>Target resolution</span>
                <strong>
                  {results.target?.accession
                    ? `Exact human gene match in UniProt; accession ${results.target.accession}`
                    : results.error_stage === 'Resolve human target'
                      ? `Could not resolve a UniProt accession for ${targetName}`
                      : `Target resolution not reached for ${targetName}`}
                </strong>
              </div>
              <div className="report-detail">
                <span>Protein structure</span>
                <strong>
                  {results.pdb_structure
                    ? 'AlphaFold predicted structure; reference protein sequence'
                    : 'Not downloaded'}
                </strong>
              </div>
              <div className="report-detail">
                <span>Binding site</span>
                <strong>
                  {results.pocket_id
                    ? `Highest-ranked fpocket site, pocket #${results.pocket_id}`
                    : 'Not detected'}
                </strong>
              </div>
              <div className="report-detail">
                <span>Scoring function</span>
                <strong>
                  {results.docking_parameters?.scoring
                    ? `${results.docking_parameters.scoring} · kcal/mol`
                    : 'Not run'}
                </strong>
              </div>
              <div className="report-detail">
                <span>Search exhaustiveness</span>
                <strong>{results.docking_parameters?.exhaustiveness ?? 'Not run'}</strong>
              </div>
              <div className="report-detail">
                <span>Docking box center (x, y, z)</span>
                <strong>
                  {results.box
                    ? `${results.box.center_x}, ${results.box.center_y}, ${results.box.center_z} Å`
                    : 'Not defined'}
                </strong>
              </div>
              <div className="report-detail">
                <span>Docking box size (x, y, z)</span>
                <strong>
                  {results.box
                    ? `${results.box.size_x}, ${results.box.size_y}, ${results.box.size_z} Å`
                    : 'Not defined'}
                </strong>
              </div>
              <div className="report-detail">
                <span>CPU threads</span>
                <strong>{results.docking_parameters?.cpu_count ?? 'Not run'}</strong>
              </div>
              <div className="report-detail">
                <span>Ligand source</span>
                <strong>Target-linked ChEMBL mechanism records and canonical SMILES</strong>
              </div>
              <div className="report-detail">
                <span>Run identifier</span>
                <strong>{results.run_id || 'Not assigned'}</strong>
              </div>
            </div>
          </section>

          {results.steps?.length > 0 && (
            <section className="wet-lab-report-section">
              <h2>Run activity log</h2>
              <ol className="docking-progress-list report-progress-list">
                {results.steps.map((step, index) => <li key={`${index}-${step}`}>{step}</li>)}
              </ol>
            </section>
          )}

          {results.interpretation && (
            <section className="wet-lab-report-section wet-lab-report-caveats">
              <h2>Interpretation and limitations</h2>
              <p className="result-copy">{results.interpretation}</p>
              <p>
                AlphaFold structure confidence, protein preparation, ligand protonation and generated
                conformers, pocket selection, receptor rigidity, and Vina search settings can affect
                rankings. Results require expert review and experimental validation.
              </p>
            </section>
          )}

          <section className="wet-lab-report-section">
            <h2>Data sources and downloadable artifacts</h2>
            <div className="wet-lab-artifacts">
              {results.target?.accession && (
                <a
                  href={`https://www.uniprot.org/uniprotkb/${encodeURIComponent(results.target.accession)}`}
                  target="_blank"
                  rel="noreferrer"
                >
                  UniProt target record ({results.target.accession})
                </a>
              )}
              {results.structure_url && (
                <a href={results.structure_url} target="_blank" rel="noreferrer">
                  AlphaFold structure source
                </a>
              )}
              {dockingResults[0]?.target_chembl_id && (
                <a
                  href={`https://www.ebi.ac.uk/chembl/target_report_card/${encodeURIComponent(dockingResults[0].target_chembl_id)}/`}
                  target="_blank"
                  rel="noreferrer"
                >
                  ChEMBL target record ({dockingResults[0].target_chembl_id})
                </a>
              )}
              {results.artifacts_url && (
                <>
                  {results.pdb_structure && (
                    <a className="no-print" href={`http://localhost:8000${results.artifacts_url}/${results.pdb_structure}`}>
                      Original protein structure
                    </a>
                  )}
                  {results.receptor_structure && (
                    <a className="no-print" href={`http://localhost:8000${results.artifacts_url}/${results.receptor_structure}`}>
                      Prepared receptor
                    </a>
                  )}
                  {results.pocket_structure && (
                    <a className="no-print" href={`http://localhost:8000${results.artifacts_url}/${results.pocket_structure}`}>
                      Detected pocket
                    </a>
                  )}
                  <a className="no-print" href={`http://localhost:8000${results.artifacts_url}/run_metadata.json`}>
                    Run metadata (JSON)
                  </a>
                </>
              )}
              {dockingResults.map((candidate) => (
                <div className="wet-lab-compound-links no-print" key={candidate.molecule_chembl_id}>
                  {candidate.molecule_chembl_id && (
                    <a
                      href={`https://www.ebi.ac.uk/chembl/compound_report_card/${encodeURIComponent(candidate.molecule_chembl_id)}/`}
                      target="_blank"
                      rel="noreferrer"
                    >
                      {candidate.molecule_chembl_id} ChEMBL record
                    </a>
                  )}
                  {results.artifacts_url && candidate.docked_pose && (
                    <a href={`http://localhost:8000${results.artifacts_url}/${candidate.docked_pose}`}>
                      {candidate.molecule_chembl_id} docked pose
                    </a>
                  )}
                  {results.artifacts_url && candidate.vina_log && (
                    <a href={`http://localhost:8000${results.artifacts_url}/${candidate.vina_log}`}>
                      {candidate.molecule_chembl_id} Vina log
                    </a>
                  )}
                </div>
              ))}
            </div>
          </section>
        </section>
      )}
    </div>
  );
}