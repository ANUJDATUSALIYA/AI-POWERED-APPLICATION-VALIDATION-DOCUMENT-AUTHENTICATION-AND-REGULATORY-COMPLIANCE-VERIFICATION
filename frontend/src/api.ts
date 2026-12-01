import axios from "axios";

const api = axios.create({ baseURL: import.meta.env.VITE_API_URL || "http://127.0.0.1:8000/api" });

api.interceptors.request.use((config) => {
  const token = localStorage.getItem("verity_token");
  if (token) config.headers.Authorization = `Bearer ${token}`;
  return config;
});

api.interceptors.response.use(
  (response) => response,
  (error) => {
    if (axios.isAxiosError(error) && error.response?.status === 401) {
      localStorage.removeItem("verity_token");
      window.dispatchEvent(new Event("verity-auth-expired"));
    }
    return Promise.reject(error);
  },
);

export type Evidence = { document: string; page?: number | null; excerpt: string };
export type ExtractedField = { value: string | null; confidence: number; evidence: Evidence[] };
export type AuditEvent = {
  id: number;
  reviewer: string;
  action: string;
  details: Record<string, unknown>;
  created_at: string | null;
};
export type Application = {
  id: string;
  applicant_name: string;
  email: string;
  status: string;
  risk_score: number;
  created_at: string;
  updated_at?: string;
  documents: { filename: string; type: string; size_bytes: number; page_count?: number; status?: string; warnings?: string[] }[];
  result: {
    extracted?: Record<string, ExtractedField>;
    reviewer_corrections?: Record<string, string>;
    duplicate_documents?: { filename: string; duplicate_of: string }[];
    documents?: {
      filename: string;
      document_type: string;
      content_type: string;
      page_count: number;
      size_bytes: number;
      warnings: string[];
      extracted: Record<string, ExtractedField>;
    }[];
    validation?: {
      passed: boolean;
      errors: { field: string; severity: string; message: string }[];
      cross_document_checks?: {
        field: string;
        status: "match" | "mismatch" | "partial" | "insufficient_data";
        observations: { document: string; value: string | null }[];
      }[];
      document_checks?: {
        filename: string;
        document_type: string;
        status: string;
        fields_detected: string[];
        findings: { field: string; severity: string; message: string }[];
      }[];
    };
    authenticity?: { tamper_risk_score: number; indicators: { document: string; indicator: string; detail: string; severity: string }[]; disclaimer: string };
    compliance?: { status: string; summary: string; commentary?: { status: string; text: string }; citations: { title: string; reference: string; excerpt: string; source: string; url: string }[] };
    risk?: { score: number; tier: string; factors: string[] };
    agents?: { name: string; status: string; detail: string }[];
    limitations?: string[];
  };
  reviewer_note: string;
};

export const errorMessage = (error: unknown) =>
  axios.isAxiosError(error) ? error.response?.data?.detail || error.message : "Something went wrong. Please try again.";

export default api;
