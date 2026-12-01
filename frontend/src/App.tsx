import { useEffect, useState } from "react";
import { NavLink, Navigate, Route, Routes, useLocation, useNavigate, useParams } from "react-router-dom";
import {
  Activity, ArrowDownToLine, ArrowLeft, ArrowRight, Bell, BookOpen, Check, CheckCircle2,
  CircleHelp, ClipboardCheck, Clock3, FileCheck2, FileText, Fingerprint,
  Gauge, LayoutDashboard, LogOut, Menu, Plus, Search, ShieldCheck, Sparkles, UploadCloud, X,
} from "lucide-react";
import {
  Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";
import api, { Application, AuditEvent, errorMessage } from "./api";

type DashboardData = {
  metrics: { total: number; in_review: number; needs_information: number; approved: number; high_risk: number };
  weekly: { label: string; applications: number; approved: number }[];
  recent: Application[];
  agents: { name: string; status: string }[];
};

const DOCUMENT_SECTIONS = [
  { type: "aadhaar", label: "Aadhaar card", description: "Identity proof" },
  { type: "pan_card", label: "PAN card", description: "Tax identity proof" },
  { type: "passport", label: "Passport", description: "Identity and address proof" },
  { type: "driving_licence", label: "Driving licence", description: "Identity and address proof" },
  { type: "voter_id", label: "Voter ID", description: "Identity and address proof" },
  { type: "utility_bill", label: "Utility bill", description: "Address proof" },
  { type: "bank_statement", label: "Bank statement", description: "Address and account proof" },
  { type: "address_proof", label: "Other address proof", description: "Supporting address document" },
  { type: "identity_document", label: "Other identity document", description: "Supporting identity document" },
] as const;
type DocumentType = typeof DOCUMENT_SECTIONS[number]["type"];

function useAuth() {
  const [authenticated, setAuthenticated] = useState(() => Boolean(localStorage.getItem("verity_token")));
  useEffect(() => {
    const syncAuth = () => setAuthenticated(Boolean(localStorage.getItem("verity_token")));
    window.addEventListener("storage", syncAuth);
    window.addEventListener("verity-auth-expired", syncAuth);
    return () => {
      window.removeEventListener("storage", syncAuth);
      window.removeEventListener("verity-auth-expired", syncAuth);
    };
  }, []);
  return authenticated;
}

function App() {
  const authenticatedFromStorage = useAuth();
  const [authenticated, setAuthenticated] = useState(authenticatedFromStorage);
  useEffect(() => setAuthenticated(authenticatedFromStorage), [authenticatedFromStorage]);
  const signOut = () => {
    localStorage.removeItem("verity_token");
    setAuthenticated(false);
  };
  if (!authenticated) return <Login onLogin={() => setAuthenticated(true)} />;
  return (
    <div className="app-shell">
      <Sidebar onSignOut={signOut} />
      <main className="main-area">
        <Topbar />
        <div className="page-wrap">
          <Routes>
            <Route path="/" element={<Dashboard />} />
            <Route path="/applications" element={<ApplicationsPage />} />
            <Route path="/applications/new" element={<NewApplicationPage />} />
            <Route path="/applications/:id" element={<ReviewPage />} />
            <Route path="/regulations" element={<RegulationsPage />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </div>
      </main>
    </div>
  );
}

function Login({ onLogin }: { onLogin: () => void }) {
  const [email, setEmail] = useState("reviewer@verity.demo");
  const [password, setPassword] = useState("demo1234!");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const navigate = useNavigate();
  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const { data } = await api.post("/auth/login", { username: email, password });
      localStorage.setItem("verity_token", data.access_token);
      onLogin();
      navigate("/");
    } catch (reason) {
      setError(errorMessage(reason));
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="login-screen">
      <div className="login-brand"><span className="brand-mark"><ShieldCheck size={23} /></span><span>verity<span className="brand-period">.</span></span></div>
      <div className="login-card">
        <div className="eyebrow">REVIEWER WORKSPACE</div>
        <h1>Welcome back</h1>
        <p className="muted">Sign in to your secure verification desk.</p>
        <form onSubmit={submit} className="login-form">
          <label>Email address<input type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} required /></label>
          <label>Password<input type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required /></label>
          {error && <div className="error-banner">{error}</div>}
          <button className="button button-primary full-button" disabled={busy}>{busy ? "Signing in..." : "Sign in"}<ArrowRight size={16} /></button>
        </form>
        <div className="demo-hint"><Sparkles size={14} /> Demo credentials are prefilled for you</div>
      </div>
      <div className="login-foot">A human-first approach to identity verification</div>
    </div>
  );
}

function Sidebar({ onSignOut }: { onSignOut: () => void }) {
  const [mobileOpen, setMobileOpen] = useState(false);
  const nav = [
    { to: "/", label: "Overview", icon: LayoutDashboard },
    { to: "/applications", label: "Applications", icon: FileCheck2, badge: "queue" },
    { to: "/regulations", label: "Regulations", icon: BookOpen },
  ];
  return (
    <>
      <button className="mobile-menu" onClick={() => setMobileOpen(!mobileOpen)} aria-label="Toggle navigation"><Menu size={20} /></button>
      <aside className={`sidebar ${mobileOpen ? "sidebar-open" : ""}`}>
        <div className="sidebar-brand"><span className="brand-mark"><ShieldCheck size={21} /></span><span>verity<span className="brand-period">.</span></span><span className="brand-tag">KYC</span></div>
        <div className="workspace-label">WORKSPACE</div>
        <nav className="side-nav">
          {nav.map(({ to, label, icon: Icon, badge }) => (
            <NavLink key={to} to={to} end={to === "/"} onClick={() => setMobileOpen(false)} className={({ isActive }) => `nav-link ${isActive ? "nav-active" : ""}`}>
              <Icon size={18} strokeWidth={1.8} /><span>{label}</span>{badge && <span className="nav-badge">5</span>}
            </NavLink>
          ))}
        </nav>
        <div className="sidebar-bottom">
          <div className="compliance-mini">
            <span className="compliance-icon"><ShieldCheck size={17} /></span>
            <div><strong>Compliance ready</strong><small>RBI KYC · reference mode</small></div>
            <span className="online-dot" />
          </div>
          <button className="profile-button" onClick={onSignOut}>
            <div className="avatar">AM</div>
            <div className="profile-text"><strong>Alex Morgan</strong><small>Senior reviewer</small></div>
            <LogOut size={15} className="logout-icon" />
          </button>
        </div>
      </aside>
    </>
  );
}

function Topbar() {
  const location = useLocation();
  const [openMenu, setOpenMenu] = useState<"help" | "notifications" | null>(null);
  const title = location.pathname === "/applications/new" ? "New application" :
    location.pathname.startsWith("/applications/") ? "Application review" :
    location.pathname.startsWith("/applications") ? "Applications" :
      location.pathname.startsWith("/regulations") ? "Regulatory library" : "Overview";
  return (
    <header className="topbar">
      <div className="breadcrumbs"><span>Workspace</span><span className="crumb-slash">/</span><strong>{title}</strong></div>
      <div className="topbar-right">
        <span className="environment-pill"><span />Local environment</span>
        <div className="topbar-popover-wrap">
          <button className="icon-button" aria-label="Help" aria-expanded={openMenu === "help"} onClick={() => setOpenMenu(openMenu === "help" ? null : "help")}><CircleHelp size={18} /></button>
          {openMenu === "help" && <div className="topbar-popover"><strong>Reviewer help</strong><p>Open an application to review extracted fields, findings, references, and then record a final human decision.</p></div>}
        </div>
        <div className="topbar-popover-wrap">
          <button className="icon-button notification-button" aria-label="Notifications" aria-expanded={openMenu === "notifications"} onClick={() => setOpenMenu(openMenu === "notifications" ? null : "notifications")}><Bell size={18} /><i /></button>
          {openMenu === "notifications" && <div className="topbar-popover"><strong>Workspace notifications</strong><p>No unread alerts. Your locally seeded application queue is ready for review.</p></div>}
        </div>
        <div className="topbar-avatar">AM</div>
      </div>
    </header>
  );
}

function Dashboard() {
  const [data, setData] = useState<DashboardData | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const today = new Intl.DateTimeFormat("en-IN", { weekday: "long", day: "2-digit", month: "long", year: "numeric" }).format(new Date()).toUpperCase();
  useEffect(() => {
    api.get<DashboardData>("/dashboard").then((response) => setData(response.data)).catch((reason) => setError(errorMessage(reason))).finally(() => setLoading(false));
  }, []);
  if (error) return <ErrorState message={error} />;
  if (!data || loading) return <LoadingState />;
  const metrics = [
    { label: "Total applications", value: data.metrics.total, icon: FileText, tone: "blue", change: "Across all reviews" },
    { label: "Awaiting review", value: data.metrics.in_review, icon: Clock3, tone: "amber", change: "Ready for your attention" },
    { label: "Approved", value: data.metrics.approved, icon: CheckCircle2, tone: "green", change: "Human-reviewed cases" },
    { label: "High-risk flags", value: data.metrics.high_risk, icon: ShieldCheck, tone: "rose", change: "Requires closer inspection" },
  ];
  return (
    <>
      <div className="welcome-row">
        <div><div className="eyebrow">{today}</div><h1>Good morning, Alex <span className="wave">✦</span></h1><p className="muted">Here’s what’s happening across your verification desk.</p></div>
        <NavLink to="/applications/new" className="button button-primary"><Plus size={17} /> New application</NavLink>
      </div>
      <div className="metrics-grid">
        {metrics.map(({ label, value, icon: Icon, tone, change }) => (
          <div className="metric-card" key={label}>
            <div className="metric-top"><span>{label}</span><span className={`metric-icon ${tone}`}><Icon size={17} /></span></div>
            <div className="metric-value">{value.toString().padStart(2, "0")}</div>
            <div className="metric-foot"><span className={`metric-dot ${tone}`} />{change}</div>
          </div>
        ))}
      </div>
      <div className="dashboard-grid">
        <section className="panel trend-panel">
          <div className="panel-heading"><div><h2>Application activity</h2><p>Intake overview for the last 7 days</p></div><div className="chart-legend"><span><i className="legend-blue" /> Applications</span><span><i className="legend-green" /> Approved</span></div></div>
          <div className="chart-wrap">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={data.weekly} margin={{ top: 14, right: 4, left: -22, bottom: 0 }}>
                <defs><linearGradient id="blueFill" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor="#5375e9" stopOpacity={0.17} /><stop offset="100%" stopColor="#5375e9" stopOpacity={0} /></linearGradient><linearGradient id="greenFill" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stopColor="#38b98d" stopOpacity={0.12} /><stop offset="100%" stopColor="#38b98d" stopOpacity={0} /></linearGradient></defs>
                <CartesianGrid stroke="#edf0f5" vertical={false} />
                <XAxis dataKey="label" axisLine={false} tickLine={false} tick={{ fill: "#9199aa", fontSize: 11 }} dy={10} />
                <YAxis axisLine={false} tickLine={false} tick={{ fill: "#9199aa", fontSize: 11 }} />
                <Tooltip contentStyle={{ border: "1px solid #e8ebf1", borderRadius: 10, fontSize: 12, boxShadow: "0 8px 24px #172b4d12" }} />
                <Area type="monotone" dataKey="applications" name="Applications" stroke="#5476e8" strokeWidth={2.2} fill="url(#blueFill)" />
                <Area type="monotone" dataKey="approved" name="Approved" stroke="#39b88e" strokeWidth={2} fill="url(#greenFill)" />
              </AreaChart>
            </ResponsiveContainer>
          </div>
          <div className="chart-summary"><span><strong>{data.metrics.total}</strong> applications in your queue</span><span className="chart-summary-right"><span className="online-dot" /> Live workspace data</span></div>
        </section>
        <section className="panel agents-panel">
          <div className="panel-heading"><div><h2>Verification pipeline</h2><p>AI-assisted · human-led</p></div><span className="pipeline-count">07 / 07</span></div>
          <div className="agent-list">{data.agents.map((agent, index) => {
            const AgentIcon = [UploadCloud, FileText, ClipboardCheck, Fingerprint, BookOpen, Gauge, CheckCircle2][index] || Activity;
            return <div className="agent-row" key={agent.name}><span className="agent-icon"><AgentIcon size={15} /></span><span className="agent-name">{agent.name}</span><span className="agent-status"><i /> Ready</span></div>;
          })}</div>
          <div className="pipeline-note"><Sparkles size={14} /> Automated checks support reviewers — they never make final decisions.</div>
        </section>
      </div>
      <section className="panel recent-panel">
        <div className="panel-heading"><div><h2>Recent applications</h2><p>Your latest case activity</p></div><NavLink to="/applications" className="text-link">View all applications <ArrowRight size={15} /></NavLink></div>
        <ApplicationTable applications={data.recent.slice(0, 5)} />
      </section>
      <div className="disclaimer-strip"><ShieldCheck size={16} /><span><strong>Designed for careful decisions.</strong> Authenticity indicators are not proof of fraud. Every application requires qualified human review.</span><NavLink to="/regulations">How it works <ArrowRight size={14} /></NavLink></div>
    </>
  );
}

function ApplicationsPage() {
  const navigate = useNavigate();
  const [applications, setApplications] = useState<Application[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState("all");
  const load = () => api.get<Application[]>("/applications").then((response) => setApplications(response.data)).catch((reason) => setError(errorMessage(reason))).finally(() => setLoading(false));
  useEffect(() => { load(); }, []);
  const filtered = applications.filter((app) => (filter === "all" || app.status === filter) && `${app.applicant_name} ${app.email}`.toLowerCase().includes(query.toLowerCase()));
  return (
    <>
      <div className="welcome-row"><div><div className="eyebrow">CASE MANAGEMENT</div><h1>Applications</h1><p className="muted">Review submissions and follow every decision.</p></div><button className="button button-primary" onClick={() => navigate("/applications/new")}><Plus size={17} /> New application</button></div>
      <section className="panel applications-panel">
        <div className="table-toolbar"><div className="searchbox"><Search size={16} /><input placeholder="Search applicants..." value={query} onChange={(e) => setQuery(e.target.value)} /></div><select className="filter-select" value={filter} onChange={(e) => setFilter(e.target.value)}><option value="all">All statuses</option><option value="in_review">In review</option><option value="needs_information">Needs information</option><option value="approved">Approved</option><option value="rejected">Rejected</option></select></div>
        {error ? <ErrorState message={error} /> : loading ? <LoadingState /> : <ApplicationTable applications={filtered} />}
      </section>
    </>
  );
}

function ApplicationTable({ applications }: { applications: Application[] }) {
  const navigate = useNavigate();
  if (!applications.length) return <div className="empty-state"><FileText size={25} /><strong>No applications found</strong><span>Try adjusting your search or add a new application.</span></div>;
  return (
    <div className="table-scroll"><table className="data-table"><thead><tr><th>APPLICANT</th><th>APPLICATION ID</th><th>SUBMITTED</th><th>RISK SCORE</th><th>STATUS</th><th /></tr></thead><tbody>
      {applications.map((app) => <tr key={app.id} onClick={() => navigate(`/applications/${app.id}`)} className="clickable-row">
        <td><div className="applicant-cell"><div className="applicant-avatar">{initials(app.applicant_name)}</div><div><strong>{app.applicant_name}</strong><small>{app.email || "No email provided"}</small></div></div></td>
        <td><span className="id-text">VRT-{app.id.slice(0, 6).toUpperCase()}</span></td><td>{formatDate(app.created_at)}</td>
        <td><RiskPill score={app.risk_score} /></td><td><StatusPill status={app.status} /></td><td><ArrowRight size={15} className="row-arrow" /></td>
      </tr>)}
    </tbody></table></div>
  );
}

function NewApplicationPage() {
  const navigate = useNavigate();
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [filesByType, setFilesByType] = useState<Record<DocumentType, File[]>>({
    aadhaar: [],
    pan_card: [],
    passport: [],
    driving_licence: [],
    voter_id: [],
    utility_bill: [],
    bank_statement: [],
    address_proof: [],
    identity_document: [],
  });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const selectedDocuments = DOCUMENT_SECTIONS.flatMap(({ type }) =>
    filesByType[type].map((file) => ({ file, type })),
  );
  function addFiles(type: DocumentType, files: FileList | File[]) {
    const addedFiles = Array.from(files);
    if (!addedFiles.length) return;
    setFilesByType((current) => ({ ...current, [type]: [...current[type], ...addedFiles] }));
  }
  function removeFile(type: DocumentType, index: number) {
    setFilesByType((current) => ({
      ...current,
      [type]: current[type].filter((_, fileIndex) => fileIndex !== index),
    }));
  }
  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setError("");
    if (!selectedDocuments.length) { setError("Choose at least one PDF, JPG, or PNG document."); return; }
    if (selectedDocuments.length > 8) { setError("Upload up to 8 documents per application."); return; }
    const oversizedFile = selectedDocuments.find(({ file }) => file.size > 12 * 1024 * 1024);
    if (oversizedFile) { setError(`${oversizedFile.file.name} exceeds the 12 MB per-file limit.`); return; }
    const form = new FormData();
    form.append("applicant_name", name);
    form.append("email", email);
    selectedDocuments.forEach(({ file, type }) => {
      form.append("files", file);
      form.append("document_types", type);
    });
    setBusy(true);
    try {
      const response = await api.post<Application>("/applications", form);
      navigate(`/applications/${response.data.id}`);
    } catch (reason) { setError(errorMessage(reason)); }
    finally { setBusy(false); }
  }
  function acceptDroppedFiles(event: React.DragEvent<HTMLLabelElement>, type: DocumentType) {
    event.preventDefault();
    addFiles(type, event.dataTransfer.files);
  }
  return <>
    <button className="back-link" onClick={() => navigate("/applications")}><ArrowLeft size={15} /> Back to applications</button>
    <div className="welcome-row"><div><div className="eyebrow">START A REVIEW</div><h1>New application</h1><p className="muted">Add documents to their matching sections for same-person consistency checks. Use synthetic or authorized documents.</p></div></div>
    <section className="panel new-application-panel">
    <form onSubmit={submit} className="modal-form">
      <label>Applicant name<input value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. Sam Taylor" minLength={2} required /></label>
      <label>Email address <span className="optional">(optional)</span><input type="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="sam@example.test" /></label>
      <div className="document-upload-grid">
        {DOCUMENT_SECTIONS.map((section) => {
          const sectionFiles = filesByType[section.type];
          return <section className="document-upload-section" key={section.type}>
            <div className="document-upload-heading">
              <div><strong>{section.label}</strong><small>{section.description}</small></div>
              <span className="document-upload-count">{sectionFiles.length} selected</span>
            </div>
            <label className="upload-zone" onDragOver={(event) => event.preventDefault()} onDrop={(event) => acceptDroppedFiles(event, section.type)}>
              <input
                type="file"
                accept=".pdf,.jpg,.jpeg,.png,application/pdf,image/jpeg,image/png"
                multiple
                onChange={(event) => {
                  addFiles(section.type, event.currentTarget.files || []);
                  event.currentTarget.value = "";
                }}
              />
              <UploadCloud size={21} />
              <strong>Drop files here or browse</strong>
              <span>PDF, JPG or PNG · up to 12 MB each</span>
            </label>
            {!!sectionFiles.length && <div className="selected-files">{sectionFiles.map((file, index) =>
              <div className="selected-file-row" key={`${file.name}-${index}`}>
                <span><FileText size={14} /><strong>{file.name}</strong><small>{formatBytes(file.size)}</small></span>
                <button type="button" className="remove-file" aria-label={`Remove ${file.name}`} onClick={() => removeFile(section.type, index)}><X size={14} /></button>
              </div>,
            )}</div>}
          </section>;
        })}
      </div>
      <p className="upload-limit-note">{selectedDocuments.length} of 8 documents selected. Each section is optional; you can add multiple files to a section.</p>
      {error && <div className="error-banner">{error}</div>}
      <div className="modal-disclaimer"><ShieldCheck size={14} /> Files are processed for this review and are not stored by the demo.</div>
      <div className="modal-actions"><button type="button" className="button button-quiet" onClick={() => navigate("/applications")}>Cancel</button><button className="button button-primary" disabled={busy}>{busy ? "Analyzing documents..." : "Run verification"}<ArrowRight size={15} /></button></div>
    </form>
    </section>
  </>;
}

function ReviewPage() {
  const { id = "" } = useParams();
  const navigate = useNavigate();
  const [app, setApp] = useState<Application | null>(null);
  const [error, setError] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [toast, setToast] = useState("");
  const [corrections, setCorrections] = useState<Record<string, string>>({});
  const [correctionNote, setCorrectionNote] = useState("");
  const [correctionBusy, setCorrectionBusy] = useState(false);
  const [correctionError, setCorrectionError] = useState("");
  const [audit, setAudit] = useState<AuditEvent[]>([]);
  const [auditError, setAuditError] = useState("");
  async function refreshAudit() {
    try {
      const response = await api.get<AuditEvent[]>(`/applications/${id}/audit`);
      setAudit(response.data);
      setAuditError("");
    } catch (reason) {
      setAuditError(errorMessage(reason));
    }
  }
  useEffect(() => {
    api.get<Application>(`/applications/${id}`)
      .then((res) => { setApp(res.data); setNote(res.data.reviewer_note || ""); })
      .catch((reason) => setError(errorMessage(reason)));
    refreshAudit();
  }, [id]);
  async function saveCorrections() {
    if (!app || !Object.keys(corrections).length || !correctionNote.trim()) return;
    setCorrectionBusy(true);
    setCorrectionError("");
    try {
      const response = await api.put<Application>(`/applications/${id}/corrections`, {
        corrections,
        note: correctionNote.trim(),
      });
      setApp(response.data);
      setCorrections({});
      setCorrectionNote("");
      setToast("Reviewer corrections saved to the audit trail.");
      await refreshAudit();
    } catch (reason) {
      setCorrectionError(errorMessage(reason));
    } finally {
      setCorrectionBusy(false);
    }
  }
  async function decide(decision: "approved" | "needs_information" | "rejected") {
    if (!app) return;
    setBusy(true);
    try {
      const response = await api.post<Application>(`/applications/${id}/review`, { decision, note });
      setApp(response.data); setToast(`Application marked ${decision.replace("_", " ")}.`);
      await refreshAudit();
    } catch (reason) { setError(errorMessage(reason)); }
    finally { setBusy(false); }
  }
  async function downloadReport() {
    try {
      const response = await api.get(`/applications/${id}/report`, { responseType: "blob" });
      const url = URL.createObjectURL(response.data);
      const link = document.createElement("a"); link.href = url; link.download = `verity-review-${id.slice(0, 8)}.pdf`; link.click(); URL.revokeObjectURL(url);
    } catch (reason) { setError(errorMessage(reason)); }
  }
  function downloadChecklist() {
    if (!app) return;
    const rows = [
      ["Application", "Review item", "Complete", "Reviewer notes"],
      [app.id, `Applicant: ${app.applicant_name}`, "", ""],
      [app.id, `Documents: ${app.documents.map((document) => document.filename).join("; ")}`, "", ""],
      [app.id, "Compare original documents with extracted fields", "", ""],
      [app.id, "Confirm identity details match across submitted documents", "", ""],
      [app.id, "Resolve mismatches, missing fields, and duplicate-document warnings", "", ""],
      [app.id, "Review expiry dates and document-specific requirements", "", ""],
      [app.id, "Manually inspect authenticity indicators", "", ""],
      [app.id, "Confirm current applicable regulatory requirements", "", ""],
      [app.id, "Record the human decision and rationale", "", ""],
    ];
    const csv = rows.map((row) => row.map((cell) => `"${cell.replace(/"/g, '""')}"`).join(",")).join("\r\n");
    const url = URL.createObjectURL(new Blob([`\uFEFF${csv}`], { type: "text/csv;charset=utf-8" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = `verity-checklist-${id.slice(0, 8)}.csv`;
    link.click();
    URL.revokeObjectURL(url);
  }
  if (error && !app) return <ErrorState message={error} />;
  if (!app) return <LoadingState />;
  const result = app.result || {};
  const fields = result.extracted || {};
  const findings = result.validation?.errors || [];
  const crossDocumentChecks = result.validation?.cross_document_checks || [];
  const duplicates = result.duplicate_documents || [];
  const documentIssueCount = (result.validation?.document_checks || []).reduce((total, item) => total + item.findings.length, 0);
  const issueCount = findings.length + documentIssueCount;
  const hasCorrectionChanges = Object.entries(corrections).some(([key, value]) =>
    value !== (result.reviewer_corrections?.[key] ?? fields[key]?.value ?? ""),
  );
  return (
    <>
      <button className="back-link" onClick={() => navigate("/applications")}><ArrowLeft size={15} /> Back to applications</button>
      <div className="review-title-row"><div><div className="eyebrow">VRT-{app.id.slice(0, 6).toUpperCase()} · SUBMITTED {formatDate(app.created_at)}</div><h1>{app.applicant_name}</h1><p className="muted">{app.email || "No email provided"} <span className="middle-dot">·</span> {app.documents.length} document{app.documents.length === 1 ? "" : "s"}</p></div><div className="review-title-actions"><button className="button button-secondary" onClick={downloadChecklist}><ClipboardCheck size={15} /> Export checklist</button><button className="button button-secondary" onClick={downloadReport}><ArrowDownToLine size={16} /> Export report</button><StatusPill status={app.status} /></div></div>
      {error && <div className="error-banner">{error}</div>}
      {toast && <div className="success-banner"><CheckCircle2 size={16} />{toast}<button onClick={() => setToast("")}><X size={15} /></button></div>}
      <div className="review-layout">
        <div className="review-main">
          <section className="panel review-section">
            <div className="panel-heading"><div><h2>Extracted information</h2><p>Structured fields and source confidence</p></div><span className="section-tag"><Sparkles size={13} /> AI-assisted</span></div>
            <div className="fields-grid">{Object.entries({ full_name: "Full name", date_of_birth: "Date of birth", id_number: "Government ID", address: "Address", email: "Email address", issue_date: "Issue date", expiry_date: "Expiry date" }).map(([key, label]) => {
              const field = fields[key];
              const reviewedValue = corrections[key] ?? result.reviewer_corrections?.[key] ?? field?.value ?? "";
              return <div className="field-card" key={key}>
                <span>{label}</span>
                <div className="field-original"><small>Original extraction</small><strong>{field?.value || "Not extracted"}</strong></div>
                <label className="field-correction">Reviewed value<input value={reviewedValue} maxLength={500} onChange={(event) => setCorrections((current) => ({ ...current, [key]: event.target.value }))} /></label>
                <div className="field-evidence">{field?.value ? `${Math.round(field.confidence * 100)}% extraction confidence` : "Manual verification required"}</div>
              </div>;
            })}</div>
            {Object.values(fields).some((field) => field?.evidence?.length) && <div className="evidence-list"><strong>Source references</strong>{Object.entries(fields).flatMap(([key, field]) => (field?.evidence || []).map((item, index) => <div key={`${key}-${index}`}><FileText size={14} /><span><b>{labelFor(key)}</b> · {item.document}{item.page ? ` · page ${item.page}` : ""}{item.excerpt ? ` — “${item.excerpt}”` : ""}</span></div>))}</div>}
            <div className="correction-editor">
              <div><strong>Save reviewer corrections</strong><small>Original extraction is retained. Add a reason to create an audit entry.</small></div>
              <label className="note-label">Correction reason<textarea value={correctionNote} onChange={(event) => setCorrectionNote(event.target.value)} minLength={3} maxLength={500} rows={2} placeholder="e.g. Checked against the original document" /></label>
              {correctionError && <div className="error-banner">{correctionError}</div>}
              <button className="button button-primary correction-save" disabled={correctionBusy || !hasCorrectionChanges || correctionNote.trim().length < 3} onClick={saveCorrections}>{correctionBusy ? "Saving corrections..." : "Save corrections"}<Check size={15} /></button>
            </div>
          </section>
          <section className="panel review-section">
            <div className="panel-heading"><div><h2>Documents reviewed</h2><p>Classification, readability, and per-document checks</p></div><span className="section-tag"><FileCheck2 size={13} />{app.documents.length} file{app.documents.length === 1 ? "" : "s"}</span></div>
            <div className="document-review-list">
              {app.documents.map((document, index) => {
                const check = (result.validation?.document_checks || []).find((item) => item.filename === document.filename);
                const details = (result.documents || []).find((item) => item.filename === document.filename);
                const status = check?.status || document.status || "attention";
                return <article className="document-review-card" key={`${document.filename}-${index}`}>
                  <div className="document-review-top">
                    <span className="document-file-icon"><FileText size={16} /></span>
                    <span className="document-file-name"><strong>{document.filename}</strong><small>{documentTypeLabel(check?.document_type || details?.document_type || document.type)} · {document.page_count || details?.page_count || 1} page{(document.page_count || details?.page_count || 1) === 1 ? "" : "s"} · {formatBytes(document.size_bytes)}</small></span>
                    <span className={`document-status ${status}`}>{status === "checked" ? <Check size={12} /> : <Activity size={12} />}{status === "checked" ? "Checked" : "Attention"}</span>
                  </div>
                  {check?.findings.length ? <div className="document-findings">{check.findings.map((item, findingIndex) => <p key={findingIndex}><i className={item.severity} />{item.message}</p>)}</div> :
                    details?.warnings.length ? <div className="document-findings">{details.warnings.map((warning, warningIndex) => <p key={warningIndex}><i className="medium" />{warning}</p>)}</div> :
                      <div className="document-findings document-clear"><Check size={12} />No document-specific issues were detected.</div>}
                  {!!Object.keys(details?.extracted || {}).length && <div className="document-fields">{Object.entries(details?.extracted || {}).map(([key, field]) => <span key={key}><b>{labelFor(key)}</b>{field.value || "Not extracted"}</span>)}</div>}
                </article>;
              })}
            </div>
            {!!duplicates.length && <div className="duplicate-warning"><Activity size={15} /><span><strong>Exact duplicate file detected</strong>{duplicates.map((duplicate) => <small key={`${duplicate.filename}-${duplicate.duplicate_of}`}>{duplicate.filename} is an exact copy of {duplicate.duplicate_of}.</small>)}<small>Only byte-for-byte copies are detected; this is a review flag, not proof of fraud.</small></span></div>}
            <div className="inline-disclaimer"><CircleHelp size={14} />Document type and text extraction are automated suggestions. Confirm every important field against the original document.</div>
          </section>
          {app.documents.length > 1 && <section className="panel review-section">
            <div className="panel-heading"><div><h2>Cross-document consistency</h2><p>Compares extracted name and date of birth across submitted documents</p></div><span className="section-tag"><Fingerprint size={13} />{app.documents.length} documents</span></div>
            {crossDocumentChecks.length ? <div className="consistency-list">{crossDocumentChecks.map((check) => <article className="consistency-row" key={check.field}>
              <div className="consistency-heading"><strong>{labelFor(check.field)}</strong><span className={`consistency-status consistency-${check.status}`}>{consistencyStatusLabel(check.status)}</span></div>
              <div className="consistency-observations">{check.observations.map((observation) => <div key={observation.document}><span>{observation.document}</span><strong>{observation.value || "Not extracted"}</strong></div>)}</div>
              {check.status === "mismatch" && <p className="consistency-note">Values differ. Compare the source evidence and request clarification if needed.</p>}
              {(check.status === "partial" || check.status === "insufficient_data") && <p className="consistency-note">Not enough readable values were extracted from every document to confirm consistency.</p>}
            </article>)}</div> : <div className="positive-note validation-attention"><Activity size={15} />Cross-document comparison is unavailable for this application. Manually compare the documents.</div>}
            <div className="inline-disclaimer"><ShieldCheck size={14} />A match is a consistency signal, not proof the documents are genuine or that no fraud occurred. Different ID numbers are expected for different document types.</div>
          </section>}
          <section className="panel review-section">
            <div className="panel-heading"><div><h2>Validation checks</h2><p>Format and completeness review</p></div><span className={`check-summary ${issueCount ? "check-warn" : ""}`}>{issueCount ? `${issueCount} item${issueCount === 1 ? "" : "s"} flagged` : "No flags"}</span></div>
            {findings.length ? <div className="finding-list">{findings.map((item, index) => <div className="finding-row" key={index}><span className={`finding-marker ${item.severity}`}><Activity size={14} /></span><div><strong>{item.field.replace(/_/g, " ")}</strong><p>{item.message}</p></div><span className={`severity-label ${item.severity}`}>{item.severity}</span></div>)}</div> : issueCount ? <div className="positive-note validation-attention"><Activity size={15} /> Review the per-document findings above before making a decision.</div> : <div className="positive-note"><Check size={15} /> No completeness or format issues were flagged by automated checks.</div>}
          </section>
          <section className="panel review-section">
            <div className="panel-heading"><div><h2>Document indicators</h2><p>Metadata and image analysis signals</p></div><span className="section-tag muted-tag"><Fingerprint size={13} /> Indicative only</span></div>
            {(result.authenticity?.indicators || []).length ? <div className="finding-list">{result.authenticity!.indicators.map((item, index) => <div className="finding-row" key={index}><span className="finding-marker warning"><Fingerprint size={14} /></span><div><strong>{item.indicator}</strong><p>{item.document} — {item.detail}</p></div></div>)}</div> : <div className="positive-note"><Check size={15} /> No elevated image indicators were reported. This does not verify authenticity.</div>}
            <div className="inline-disclaimer"><ShieldCheck size={14} />{result.authenticity?.disclaimer || "Image and metadata indicators are not proof of authenticity or forgery."}</div>
          </section>
          <section className="panel review-section">
            <div className="panel-heading"><div><h2>Regulatory references</h2><p>RBI KYC source retrieval · reference only</p></div><BookOpen size={17} className="heading-icon" /></div>
            <p className="compliance-summary">{result.compliance?.summary || "No reference data available for this application."}</p>
            {result.compliance?.commentary && <div className="llm-commentary"><Sparkles size={14} /><span><strong>Optional LLM commentary · {result.compliance.commentary.status}</strong><small>{result.compliance.commentary.text}</small></span></div>}
            {(result.compliance?.citations || []).map((citation, index) => <a className="citation-card" key={index} href={citation.url} target="_blank" rel="noreferrer"><span className="citation-mark"><BookOpen size={15} /></span><span><strong>{citation.reference}</strong><small>{citation.source} · {citation.excerpt}</small></span><ArrowRight size={15} /></a>)}
          </section>
        </div>
        <aside className="review-aside">
          <section className="panel risk-panel"><div className="panel-heading"><div><h2>Risk overview</h2><p>Decision support only</p></div><Gauge size={17} className="heading-icon" /></div><div className={`risk-score ${riskClass(app.risk_score)}`}><strong>{app.risk_score}</strong><span>/ 100</span></div><div className={`risk-label ${riskClass(app.risk_score)}`}>{riskName(app.risk_score)} risk</div><div className="risk-meter"><span style={{ width: `${app.risk_score}%` }} className={riskClass(app.risk_score)} /></div><div className="risk-factors"><strong>Key considerations</strong>{(result.risk?.factors || ["No model factors are available."]).map((factor, index) => <p key={index}><i />{factor}</p>)}</div><div className="risk-disclaimer">Score supports triage only. Do not use it as the sole basis for an adverse decision.</div></section>
          <section className="panel reviewer-panel"><div className="panel-heading"><div><h2>Human review</h2><p>Your decision is final</p></div><ClipboardCheck size={17} className="heading-icon" /></div><label className="note-label">Reviewer notes<textarea value={note} onChange={(e) => setNote(e.target.value)} placeholder="Add context for the audit trail..." rows={4} maxLength={2000} /></label><div className="decision-buttons"><button className="button button-success" disabled={busy} onClick={() => decide("approved")}><Check size={15} /> Approve</button><button className="button button-warning" disabled={busy} onClick={() => decide("needs_information")}>Request info</button><button className="button button-danger" disabled={busy} onClick={() => decide("rejected")}>Reject</button></div></section>
          <section className="panel audit-panel">
            <div className="panel-heading"><div><h2>Audit trail</h2><p>Recorded reviewer actions</p></div><Activity size={17} className="heading-icon" /></div>
            {auditError && <div className="error-banner">{auditError}</div>}
            {audit.length ? <div className="audit-list">{audit.map((event) => <article className="audit-event" key={event.id}>
              <strong>{auditActionLabel(event.action)}</strong>
              <small>{event.reviewer} · {event.created_at ? new Date(event.created_at).toLocaleString() : "Time unavailable"}</small>
              <p>{auditDetailsText(event)}</p>
            </article>)}</div> : !auditError && <div className="empty-audit">No audit events have been recorded yet.</div>}
          </section>
          <div className="workflow-card"><div className="workflow-mark"><Sparkles size={16} /></div><div><strong>7-stage pipeline complete</strong><span>AI assists. You decide.</span></div></div>
        </aside>
      </div>
    </>
  );
}

function RegulationsPage() {
  const [data, setData] = useState<{ sources: { title: string; publisher: string; url: string; updated: string; status: string }[]; references: { id: string; title: string; text: string; reference: string }[]; retrieval_mode: string } | null>(null);
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<{ title: string; reference: string; text: string; score: number }[] | null>(null);
  const [error, setError] = useState("");
  useEffect(() => { api.get("/regulations").then((response) => setData(response.data)).catch((reason) => setError(errorMessage(reason))); }, []);
  async function search(event: React.FormEvent) {
    event.preventDefault();
    try { const response = await api.get("/regulations/search", { params: { q: query } }); setResults(response.data.results); setError(""); }
    catch (reason) { setError(errorMessage(reason)); }
  }
  return <>
    <div className="welcome-row"><div><div className="eyebrow">SOURCE-LINKED RETRIEVAL</div><h1>Regulatory library</h1><p className="muted">Explore the RBI KYC reference material used by the demo.</p></div><span className="source-count"><BookOpen size={15} />{data?.references.length || 0} reference excerpts</span></div>
    {error && <div className="error-banner">{error}</div>}
    <section className="panel source-panel"><div className="panel-heading"><div><h2>Connected sources</h2><p>Official sources to verify against current requirements</p></div><span className="source-status"><i /> Source linked</span></div>
      {data?.sources.map((source) => <div className="source-card" key={source.url}><div className="source-seal"><ShieldCheck size={20} /></div><div className="source-details"><span className="source-type">PRIMARY REFERENCE · {source.publisher.toUpperCase()}</span><strong>{source.title}</strong><small>{source.updated}</small></div><a className="button button-secondary" href={source.url} target="_blank" rel="noreferrer">Open RBI source <ArrowRight size={14} /></a></div>)}
      <div className="source-caveat"><ShieldCheck size={15} /> This prototype stores limited illustrative excerpts; it does not automatically sync RBI amendments. Confirm applicable rules on the official source.</div>
    </section>
    <section className="panel source-panel search-panel"><div className="panel-heading"><div><h2>Search reference excerpts</h2><p>{data?.retrieval_mode === "semantic" ? "Sentence-transformer vector retrieval with source citations" : "Keyword retrieval with source citations"}</p></div></div>
      <form className="reg-search" onSubmit={search}><div className="searchbox"><Search size={16} /><input placeholder="Try “identity verification” or “ongoing due diligence”" value={query} onChange={(e) => setQuery(e.target.value)} required /></div><button className="button button-primary">Search</button></form>
      <div className="reference-list">{(results || data?.references || []).map((item) => <article className="reference-card" key={"id" in item ? item.id : item.title}><div className="reference-top"><span className="reference-tag"><BookOpen size={13} /> RBI KYC reference</span>{"score" in item && <span className="relevance">Match {Math.round(item.score * 100)}%</span>}</div><h3>{item.title}</h3><p>{item.text}</p><small>{item.reference}</small></article>)}</div>
    </section>
  </>;
}

function StatusPill({ status }: { status: string }) {
  const label = status.replace(/_/g, " ");
  const icon = status === "approved" ? <Check size={12} /> : status === "in_review" ? <Clock3 size={12} /> : status === "rejected" ? <X size={12} /> : <Activity size={12} />;
  return <span className={`status-pill status-${status}`}>{icon}{label}</span>;
}

function RiskPill({ score }: { score: number }) {
  return <span className={`risk-pill ${riskClass(score)}`}><i />{riskName(score)} <b>{score}</b></span>;
}

function ErrorState({ message }: { message: string }) {
  return <div className="error-state"><div><ShieldCheck size={21} /></div><h2>We couldn’t load this workspace</h2><p>{message}</p><button className="button button-secondary" onClick={() => window.location.reload()}>Try again</button></div>;
}

function LoadingState() {
  return <div className="loading-state"><div className="spinner" /><span>Loading your workspace…</span></div>;
}

function initials(name: string) { return name.split(/\s+/).slice(0, 2).map((part) => part[0]?.toUpperCase()).join(""); }
function formatDate(value: string) { return new Date(value).toLocaleDateString("en-IN", { day: "2-digit", month: "short", year: "numeric" }); }
function formatBytes(bytes: number) { return bytes < 1024 * 1024 ? `${Math.max(1, Math.round(bytes / 1024))} KB` : `${(bytes / (1024 * 1024)).toFixed(1)} MB`; }
function riskClass(score: number) { return score < 30 ? "low" : score < 60 ? "moderate" : "high"; }
function riskName(score: number) { return score < 30 ? "Low" : score < 60 ? "Moderate" : "High"; }
function consistencyStatusLabel(status: "match" | "mismatch" | "partial" | "insufficient_data") {
  return ({ match: "Consistent", mismatch: "Mismatch · review", partial: "Partial data", insufficient_data: "Not enough data" })[status];
}
function auditActionLabel(action: string) {
  return ({
    application_created: "Application created",
    fields_corrected: "Fields corrected",
    decision_recorded: "Review decision recorded",
  } as Record<string, string>)[action] || action.replace(/_/g, " ");
}
function auditDetailsText(event: AuditEvent) {
  if (event.action === "application_created") {
    return `${String(event.details.document_count ?? 0)} document(s) added.`;
  }
  if (event.action === "decision_recorded") {
    const decision = String(event.details.decision ?? "Decision updated").replace(/_/g, " ");
    const note = typeof event.details.note === "string" ? event.details.note : "";
    return note ? `${decision}: ${note}` : decision;
  }
  if (event.action === "fields_corrected") {
    const rawChanges = Array.isArray(event.details.changes) ? event.details.changes : [];
    const changes = rawChanges.filter((change): change is Record<string, unknown> =>
      typeof change === "object" && change !== null,
    );
    const summary = changes.map((change) =>
      `${String(change.field ?? "Field").replace(/_/g, " ")}: ${String(change.previous_value ?? "Not provided")} → ${String(change.corrected_value ?? "Not provided")}`,
    ).join("; ");
    const reason = typeof event.details.reason === "string" ? event.details.reason : "";
    return `${summary}${reason ? ` · Reason: ${reason}` : ""}`;
  }
  return "Reviewer activity recorded.";
}
function labelFor(key: string) { return ({ full_name: "Full name", date_of_birth: "Date of birth", id_number: "Government ID", address: "Address", email: "Email", issue_date: "Issue date", expiry_date: "Expiry date" } as Record<string, string>)[key] || key; }
function documentTypeLabel(type: string) { return ({ pan_card: "PAN card", aadhaar: "Aadhaar", driving_licence: "Driving licence", voter_id: "Voter ID", utility_bill: "Utility bill", bank_statement: "Bank statement", address_proof: "Address proof", identity_document: "Identity document", passport: "Passport", unknown: "Unclassified document" } as Record<string, string>)[type] || type; }

export default App;
