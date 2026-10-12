import { useEffect, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';

const STORAGE_KEY = 'autopharma-analysis-results';
const API_URL = 'http://localhost:8000/api/analyze-vcf/stream';
const CHAT_API_URL = 'http://localhost:8000/api/drug-chat';

const defaultMessages = [
  {
    role: 'assistant',
    text: 'Upload a patient VCF to begin. I will annotate each variant, search target and literature databases, and explain the evidence I find.',
  },
];

function hasSavedReport() {
  try {
    const saved = JSON.parse(localStorage.getItem(STORAGE_KEY) || '[]');
    return Array.isArray(saved) && saved.length > 0;
  } catch {
    return false;
  }
}

export default function FindDrug() {
  const [file, setFile] = useState(null);
  const [loading, setLoading] = useState(false);
  const [report, setReport] = useState([]);
  const [previousReportAvailable, setPreviousReportAvailable] = useState(hasSavedReport);
  const [messages, setMessages] = useState(defaultMessages);
  const [chatHistory, setChatHistory] = useState([]);
  const [chatInput, setChatInput] = useState('');
  const [chatLoading, setChatLoading] = useState(false);
  const [pendingWetLabTarget, setPendingWetLabTarget] = useState(null);
  const navigate = useNavigate();

  useEffect(() => {
    if (report.length > 0) {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(report));
    }
  }, [report]);

  const pushAgentMessage = (text) => {
    setMessages((current) => [...current, { role: 'assistant', text }]);
  };

  const handleChatSubmit = async (event) => {
    event.preventDefault();
    const question = chatInput.trim();
    if (!question || chatLoading || report.length === 0) return;

    setChatInput('');
    setChatLoading(true);
    setMessages((current) => [...current, { role: 'user', text: question }]);

    const findings = report.map((item) => ({
      mutation_id: item.mutation_id || '',
      gene_name: item.gene_name || 'Unknown',
      clinical_report: item.clinical_report || '',
      analysis_status: item.analysis_status || 'unknown',
      drug_candidates: (item.drug_candidates || []).map((candidate) => ({
        drug_name: candidate.drug_name,
        molecule_chembl_id: candidate.molecule_chembl_id,
        target_chembl_id: candidate.target_chembl_id,
        max_phase: candidate.max_phase,
        action_type: candidate.action_type,
        mechanism: candidate.mechanism,
        error: candidate.error,
      })),
      literature: (item.literature || []).map((article) => ({
        pmid: article.pmid,
        title: article.title,
        journal: article.journal,
        pub_date: article.pub_date,
        url: article.url,
        candidate_drug: article.candidate_drug,
        error: article.error,
      })),
    }));

    try {
      const response = await fetch(CHAT_API_URL, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          message: question,
          history: chatHistory.slice(-20),
          findings,
        }),
      });
      const result = await response.json().catch(() => ({}));
      if (!response.ok) {
        throw new Error(result.detail || `Chat request failed (${response.status}).`);
      }
      if (typeof result.answer !== 'string' || !result.answer.trim()) {
        throw new Error('The chat service returned an empty answer.');
      }

      setChatHistory((current) => [
        ...current,
        { role: 'user', content: question },
        { role: 'assistant', content: result.answer },
      ]);
      pushAgentMessage(result.answer);
    } catch (error) {
      console.error('Error chatting about drug findings:', error);
      pushAgentMessage(`Chat failed: ${error.message}`);
    } finally {
      setChatLoading(false);
    }
  };

  const confirmWetLabRedirect = () => {
    if (!pendingWetLabTarget) return;
    navigate(`/wet-lab?gene=${encodeURIComponent(pendingWetLabTarget)}`);
    setPendingWetLabTarget(null);
  };

  const handleUpload = async () => {
    if (!file) return;

    setLoading(true);
    setMessages((current) => [
      ...current,
      { role: 'user', text: `Uploaded ${file.name}` },
      { role: 'assistant', text: 'Uploading the VCF and validating its variant columns...' },
    ]);

    const formData = new FormData();
    formData.append('file', file);

    try {
      const response = await fetch(API_URL, { method: 'POST', body: formData });
      if (!response.ok) {
        const errorBody = await response.json().catch(() => ({}));
        throw new Error(errorBody.detail || `Analysis request failed (${response.status}).`);
      }
      if (!response.body) throw new Error('The analysis server did not provide a progress stream.');

      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = '';
      let completed = false;

      const processEvents = (chunk) => {
        const frames = chunk.split('\n\n');
        buffer = frames.pop() || '';
        for (const frame of frames) {
          const dataLine = frame.split('\n').find((line) => line.startsWith('data: '));
          if (!dataLine) continue;
          const event = JSON.parse(dataLine.slice(6));
          if (event.type === 'progress') {
            pushAgentMessage(event.message);
          } else if (event.type === 'complete') {
            setReport(event.results);
            setChatHistory([]);
            setChatInput('');
            setPreviousReportAvailable(event.results.length > 0);
            localStorage.setItem(STORAGE_KEY, JSON.stringify(event.results));
            completed = true;
            pushAgentMessage(
              event.results.length
                ? 'Evidence collection is complete. Your detailed report is ready. Ask me about the drug candidates or literature findings.'
                : 'The VCF was processed, but it contained no variants to report.'
            );
          } else if (event.type === 'error') {
            throw new Error(event.message);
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

      if (!completed) throw new Error('The analysis stream ended before the report was returned.');
    } catch (error) {
      console.error('Error analyzing VCF:', error);
      pushAgentMessage(`Analysis failed: ${error.message}`);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="page-shell find-drug-page">
      <section className="chat-panel">
        <div className="chat-header">
          <div className="chat-title-wrap">
            <span className={`status-dot ${loading || chatLoading ? 'working' : ''}`} />
            <span>AutoPharma Agent</span>
          </div>
          <span className="chat-subtitle">
            {loading ? 'Evidence review in progress' : chatLoading ? 'Reviewing your question' : 'Clinical review assistant'}
          </span>
        </div>

        <div className="chat-thread" aria-live="polite">
          {messages.map((message, idx) => (
            <div key={idx} className={`message-row ${message.role}`}>
              <div className="message-bubble">{message.text}</div>
            </div>
          ))}

          {(loading || chatLoading) && (
            <div className="message-row assistant" aria-label="Agent is working">
              <div className="message-bubble typing">
                <span /><span /><span />
              </div>
            </div>
          )}
        </div>

        {report.length > 0 && !loading ? (
          <>
            <form className="composer chat-composer" onSubmit={handleChatSubmit}>
              <input
                className="chat-input"
                type="text"
                value={chatInput}
                onChange={(event) => setChatInput(event.target.value)}
                placeholder="Ask about these drug findings..."
                aria-label="Ask a question about the drug findings"
                maxLength={2000}
                disabled={chatLoading}
              />
              <button className="primary-btn" type="submit" disabled={chatLoading || !chatInput.trim()}>
                {chatLoading ? 'Thinking...' : 'Ask'}
              </button>
            </form>
            <div className="composer upload-composer">
              <label className="upload-pill" htmlFor="vcf-upload">
                <input
                  id="vcf-upload"
                  type="file"
                  accept=".vcf"
                  onChange={(event) => setFile(event.target.files?.[0] || null)}
                  disabled={chatLoading}
                />
                {file ? file.name : 'Attach another VCF'}
              </label>
              <button className="secondary-btn" onClick={handleUpload} disabled={chatLoading || !file}>
                Analyze new VCF
              </button>
            </div>
          </>
        ) : (
          <div className="composer upload-composer">
            <label className="upload-pill" htmlFor="vcf-upload">
              <input
                id="vcf-upload"
                type="file"
                accept=".vcf"
                onChange={(event) => setFile(event.target.files?.[0] || null)}
                disabled={loading}
              />
              {file ? file.name : 'Attach VCF'}
            </label>

            <button className="primary-btn" onClick={handleUpload} disabled={loading || !file}>
              {loading ? 'Analyzing...' : 'Send'}
            </button>
          </div>
        )}
      </section>

      {report.length > 0 && (
        <section className="results-panel">
          <div className="section-heading">
            <h2>Findings</h2>
            <span>{report.length} variant{report.length === 1 ? '' : 's'}</span>
          </div>

          {report.map((item, idx) => {
            const requiresWetLab = item.wet_lab_recommended;
            const hasLookupError = [
              ...(item.drug_candidates || []),
              ...(item.literature || []),
            ].some((evidence) => evidence.error);
            const geneTarget = item.gene_name && item.gene_name !== 'Unknown'
              ? item.gene_name
              : item.gene || item.mutation_id || 'unknown-target';

            return (
              <article key={`${item.mutation_id}-${idx}`} className="result-card">
                <div className="result-header">
                  <div>
                    <span className="result-kicker">Variant</span>
                    <h3>{item.mutation_id}</h3>
                  </div>
                  <span className={`status-badge ${requiresWetLab ? 'warning' : 'success'}`}>
                    {requiresWetLab
                      ? 'Needs review'
                      : hasLookupError || item.analysis_status === 'annotation_failed' || item.analysis_status === 'gene_unresolved'
                        ? 'Lookup issue'
                        : 'Evidence found'}
                  </span>
                </div>

                <p className="result-copy">{item.clinical_report}</p>

                {requiresWetLab && (
                  <div className="alert-box">
                    <strong>
                      {hasLookupError
                        ? 'Some evidence lookups failed. Review the detailed report before deciding on next steps.'
                        : 'No target-linked drug record was returned. Wet-lab review is optional.'}
                    </strong>
                    <button className="secondary-btn" onClick={() => setPendingWetLabTarget(geneTarget)}>
                      Open wet lab
                    </button>
                  </div>
                )}
              </article>
            );
          })}

          <Link className="secondary-btn report-link" to="/report">View detailed report</Link>
        </section>
      )}

      {report.length === 0 && previousReportAvailable && (
        <div className="saved-report-notice">
          <span>A previous analysis is saved. No findings are shown until you upload a VCF.</span>
          <Link to="/report">View saved report</Link>
        </div>
      )}

      {pendingWetLabTarget && (
        <div className="permission-modal-backdrop" onClick={() => setPendingWetLabTarget(null)}>
          <div
            className="permission-modal"
            role="dialog"
            aria-modal="true"
            aria-labelledby="wet-lab-confirmation-title"
            onClick={(event) => event.stopPropagation()}
          >
            <h3 id="wet-lab-confirmation-title">Proceed to wet lab?</h3>
            <p>
              No target-linked drug record was found for <strong>{pendingWetLabTarget}</strong>.
              This opens the wet-lab validation workflow. Do you want to continue?
            </p>
            <div className="modal-actions">
              <button className="secondary-btn" onClick={() => setPendingWetLabTarget(null)}>Cancel</button>
              <button className="primary-btn" onClick={confirmWetLabRedirect}>Continue</button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
