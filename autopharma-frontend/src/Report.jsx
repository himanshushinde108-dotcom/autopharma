import { Link } from 'react-router-dom';

const STORAGE_KEY = 'autopharma-analysis-results';

function getSavedReport() {
  try {
    const saved = JSON.parse(localStorage.getItem(STORAGE_KEY) || '[]');
    return Array.isArray(saved) ? saved : [];
  } catch {
    return [];
  }
}

function Detail({ label, value }) {
  return (
    <div className="report-detail">
      <span>{label}</span>
      <strong>{value || 'Not available'}</strong>
    </div>
  );
}

export default function Report() {
  const report = getSavedReport();

  return (
    <div className="full-report">
      <div className="report-toolbar">
        <Link className="secondary-btn" to="/">Back to chat</Link>
        {report.length > 0 && (
          <button className="primary-btn" onClick={() => window.print()}>
            Save as PDF
          </button>
        )}
      </div>

      <header className="report-heading">
        <span className="section-tag">AutoPharma · Variant evidence report</span>
        <h1>Clinical review report</h1>
        <p>
          Database-derived variant annotations and drug/literature evidence. This report is for research
          review and is not a diagnosis or treatment recommendation.
        </p>
      </header>

      {report.length === 0 ? (
        <section className="results-panel report-empty">
          <h2>No saved analysis</h2>
          <p>Upload a VCF in the chat to generate a report.</p>
          <Link className="secondary-btn" to="/">Return to chat</Link>
        </section>
      ) : (
        report.map((item, index) => {
          const variant = item.variant_details || {};
          const annotation = item.ensembl_annotation || {};
          const candidates = (item.drug_candidates || []).filter((candidate) => !candidate.error);
          const literature = (item.literature || []).filter((article) => !article.error);
          const lookupErrors = [
            ...(annotation.error ? [annotation.error] : []),
            ...(item.drug_candidates || []).filter((candidate) => candidate.error).map((entry) => entry.error),
            ...(item.literature || []).filter((article) => article.error).map((entry) => entry.error),
          ];

          return (
            <article className="full-report-variant" key={`${item.mutation_id}-${index}`}>
              <div className="report-variant-heading">
                <div>
                  <span className="result-kicker">Variant {index + 1} of {report.length}</span>
                  <h2>{item.mutation_id}</h2>
                </div>
                <span className={`status-badge ${item.wet_lab_recommended || item.analysis_status?.endsWith('_failed') || item.analysis_status === 'gene_unresolved' ? 'warning' : 'success'}`}>
                  {item.analysis_status === 'no_target_drug_found'
                    ? 'Further review suggested'
                    : item.analysis_status === 'evidence_found'
                      ? 'Target evidence found'
                      : item.analysis_status === 'gene_unresolved'
                        ? 'Gene unresolved'
                        : item.analysis_status === 'annotation_failed' || item.analysis_status === 'drug_lookup_failed'
                          ? 'Lookup issue'
                          : 'Review required'}
                </span>
              </div>

              <section className="report-section">
                <h3>Variant details</h3>
                <div className="report-detail-grid">
                  <Detail label="Chromosome" value={variant.chromosome} />
                  <Detail label="Position" value={variant.position} />
                  <Detail label="Reference allele" value={variant.reference_allele} />
                  <Detail label="Alternate allele" value={variant.alternate_allele} />
                  <Detail label="VCF ID" value={variant.vcf_id} />
                  <Detail label="Quality" value={variant.quality} />
                  <Detail label="Filter" value={variant.filter} />
                  <Detail label="INFO" value={variant.info} />
                  <Detail label="Format" value={variant.format} />
                  {Object.entries(variant.sample_genotypes || {}).map(([sample, genotype]) => (
                    <Detail key={sample} label={`Sample · ${sample}`} value={genotype} />
                  ))}
                </div>
              </section>

              <section className="report-section">
                <h3>Ensembl variant annotation</h3>
                <div className="report-detail-grid">
                  <Detail label="Affected gene" value={item.gene_name} />
                  <Detail label="VEP consequence" value={annotation.most_severe_consequence || annotation.mutation_impact} />
                  <Detail label="Gene ID" value={annotation.gene_id} />
                  <Detail label="Transcript ID" value={annotation.transcript_id} />
                  <Detail label="HGVS coding" value={annotation.hgvsc} />
                  <Detail label="HGVS protein" value={annotation.hgvsp} />
                  <Detail label="Alleles" value={annotation.variant_allele} />
                  <Detail label="Lookup note" value={annotation.error} />
                </div>
                {annotation.transcript_consequences?.length > 0 && (
                  <div className="report-transcripts">
                    <h4>Transcript-level consequences</h4>
                    <div className="report-candidate-list">
                      {annotation.transcript_consequences.map((transcript, transcriptIndex) => (
                        <div className="report-candidate" key={`${transcript.transcript_id}-${transcriptIndex}`}>
                          <div className="report-detail-grid">
                            <Detail label="Gene" value={transcript.gene_symbol} />
                            <Detail label="Gene ID" value={transcript.gene_id} />
                            <Detail label="Transcript" value={transcript.transcript_id} />
                            <Detail label="Consequence" value={transcript.consequence_terms?.join(', ')} />
                            <Detail label="Impact" value={transcript.impact} />
                            <Detail label="HGVS coding" value={transcript.hgvsc} />
                            <Detail label="HGVS protein" value={transcript.hgvsp} />
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </section>

              <section className="report-section">
                <h3>Drug target evidence</h3>
                {candidates.length === 0 ? (
                  <p className="report-muted">
                    No usable ChEMBL target-linked drug mechanism was returned for this gene. This does
                    not prove that no treatment exists.
                  </p>
                ) : (
                  <div className="report-candidate-list">
                    {candidates.map((candidate, candidateIndex) => (
                      <div className="report-candidate" key={`${candidate.drug_name}-${candidateIndex}`}>
                        <h4>
                          {candidate.molecule_chembl_id ? (
                            <a
                              href={`https://www.ebi.ac.uk/chembl/compound_report_card/${candidate.molecule_chembl_id}/`}
                              target="_blank"
                              rel="noreferrer"
                            >
                              {candidate.drug_name || 'Unnamed candidate'}
                            </a>
                          ) : candidate.drug_name || 'Unnamed candidate'}
                        </h4>
                        <div className="report-detail-grid">
                          <Detail label="Mechanism" value={candidate.mechanism} />
                          <Detail label="Action type" value={candidate.action_type} />
                          <Detail label="ChEMBL target ID" value={candidate.target_chembl_id} />
                          <Detail label="ChEMBL compound ID" value={candidate.molecule_chembl_id} />
                          <Detail label="ChEMBL maximum phase" value={candidate.max_phase} />
                        </div>
                        <p className="report-muted">
                          Why it is listed: ChEMBL associates this compound and mechanism with the
                          annotated target. The maximum phase is a database development-stage field,
                          not confirmation of approval in a particular country. This association does not establish efficacy
                          for this specific variant or patient.
                        </p>
                      </div>
                    ))}
                  </div>
                )}
              </section>

              <section className="report-section">
                <h3>PubMed literature</h3>
                {literature.length === 0 ? (
                  <p className="report-muted">No PubMed citations were returned for the target and drug search.</p>
                ) : (
                  <ol className="citation-list">
                    {literature.map((article, articleIndex) => (
                      <li key={`${article.pmid}-${articleIndex}`}>
                        <a href={article.url} target="_blank" rel="noreferrer">
                          {article.title || `PMID ${article.pmid}`}
                        </a>
                        <span>
                          PMID {article.pmid}
                          {article.journal ? ` · ${article.journal}` : ''}
                          {article.pub_date ? ` · ${article.pub_date}` : ''}
                          {article.candidate_drug ? ` · Search: ${item.gene_name} + ${article.candidate_drug}` : ''}
                        </span>
                      </li>
                    ))}
                  </ol>
                )}
              </section>

              {lookupErrors.length > 0 && (
                <section className="report-section">
                  <h3>Lookup notes</h3>
                  <ul className="report-error-list">
                    {lookupErrors.map((error, errorIndex) => <li key={errorIndex}>{error}</li>)}
                  </ul>
                </section>
              )}

              <section className="report-section report-interpretation">
                <h3>Finding and limitations</h3>
                <p>{item.clinical_report}</p>
                <p className="report-muted">
                  VEP consequence, target links, and literature are evidence layers—not a validated
                  clinical interpretation. Confirm variant pathogenicity, transcript relevance, drug
                  indication, and patient-specific suitability with a qualified clinical team.
                </p>
              </section>
            </article>
          );
        })
      )}
    </div>
  );
}
