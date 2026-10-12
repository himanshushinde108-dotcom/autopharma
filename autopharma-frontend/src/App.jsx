import { BrowserRouter as Router, Routes, Route, NavLink } from 'react-router-dom';
import './App.css';
import FindDrug from './FindDrug';
import Report from './Report';
import WetLab from './WetLab';

function App() {
  return (
    <Router>
      <div className="app-shell">
        <header className="topbar">
          <div className="brand-wrap">
            <div className="brand-mark" aria-label="AutoPharma logo">
              <svg viewBox="0 0 64 64" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
                <rect width="64" height="64" rx="18" fill="#0b1220"/>
                <g fill="none" stroke="#e2e8f0" strokeWidth="3" strokeLinecap="round">
                  <path d="M19 16c8 0 10 6 10 16s-2 16-10 16"/>
                  <path d="M45 16c-8 0-10 6-10 16s2 16 10 16"/>
                  <path d="M24 16c8 7 8 14 0 22s-8 15 0 22"/>
                  <path d="M40 16c-8 7-8 14 0 22s8 15 0 22"/>
                </g>
                <circle cx="32" cy="32" r="4" fill="#94a3b8"/>
              </svg>
            </div>
            <div className="brand-copy">
              <strong>AutoPharma</strong>
            </div>
          </div>

          <nav className="main-nav" aria-label="Main navigation">
            <NavLink to="/" className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}>
              Find Drug
            </NavLink>
            <NavLink to="/wet-lab" className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}>
              Wet Lab
            </NavLink>
          </nav>
        </header>

        <main className="page-body">
          <Routes>
            <Route path="/" element={<FindDrug />} />
            <Route path="/wet-lab" element={<WetLab />} />
            <Route path="/report" element={<Report />} />
          </Routes>
        </main>
      </div>
    </Router>
  );
}

export default App;