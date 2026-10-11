import { BrowserRouter as Router, Routes, Route, Link } from 'react-router-dom';
import FindDrug from './FindDrug';
import WetLab from './WetLab';

function App() {
  return (
    <Router>
      <div style={{ fontFamily: 'system-ui, sans-serif' }}>
        {/* Main Navigation Bar */}
        <nav style={{ display: 'flex', gap: '24px', padding: '16px 24px', background: '#1e293b', color: '#fff' }}>
          <span style={{ fontWeight: 'bold', fontSize: '1.2rem', marginRight: 'auto' }}>AutoPharma Portal</span>
          <Link to="/" style={{ color: '#cbd5e1', textDecoration: 'none', fontWeight: '500' }}>1. Find Drug</Link>
          <Link to="/wet-lab" style={{ color: '#cbd5e1', textDecoration: 'none', fontWeight: '500' }}>2. Wet Lab Simulator</Link>
        </nav>

        {/* Page Routes */}
        <Routes>
          <Route path="/" element={<FindDrug />} />
          <Route path="/wet-lab" element={<WetLab />} />
        </Routes>
      </div>
    </Router>
  );
}

export default App;