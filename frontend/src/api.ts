const BASE_URL: string = import.meta.env.VITE_API_URL ?? "http://localhost:8000";

export interface Health {
  status: string;
  app: string;
}

export interface DocumentInfo {
  id: number;
  filename: string;
  file_type: string;
  status: string; // pending | processing | ok | no_text_extracted | error
  status_message: string;
  doc_type: string | null;
  classification_confidence: number | null;
  part_number: string | null;
  revision: string | null;
  warnings: string[];
}

export interface NotChecked {
  characteristic_id: string | null;
  name: string | null;
  reason: string;
  document: string;
  page: number | null;
}

export interface Summary {
  documents_total?: number;
  by_type?: Record<string, number>;
  required_documents?: string[];
  missing_required?: string[];
  needs_manual_review?: string[];
  by_category?: Record<string, number>;
  by_priority?: Record<string, number>;
  total?: number;
  overall_status?: string;
  not_checked?: NotChecked[];
}

export interface Review {
  id: number;
  supplier_name: string;
  part_number: string;
  project_reference: string;
  status: string; // processing | done | error
  llm_used: boolean;
  synthetic: boolean;
  summary: Summary;
  documents: DocumentInfo[];
}

export interface Evidence {
  document: string;
  page: number | null;
  values: Record<string, string>;
  note: string;
}

export interface Finding {
  id: number;
  type: string;
  category: string;
  title: string;
  priority: "High" | "Medium" | "Low";
  explanation: string;
  action: string;
  explanation_source: string;
  evidence: Evidence[];
}

export interface Findings {
  review_id: number;
  status: string;
  synthetic: boolean;
  overall_status: string | null;
  findings: Finding[];
  not_checked: NotChecked[];
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE_URL}${path}`, init);
  if (!res.ok) {
    let detail = `${res.status} ${res.statusText}`;
    try {
      const body = await res.json();
      if (body.detail) detail = String(body.detail);
    } catch {
      /* keep the status text */
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

export const getHealth = () => request<Health>("/api/health");

export function createReview(form: {
  supplier: string;
  partNumber: string;
  project: string;
  synthetic: boolean;
  files: File[];
}): Promise<Review> {
  const body = new FormData();
  body.append("supplier_name", form.supplier);
  body.append("part_number", form.partNumber);
  body.append("project_reference", form.project);
  body.append("synthetic", String(form.synthetic));
  form.files.forEach((f) => body.append("files", f));
  return request<Review>("/api/reviews", { method: "POST", body });
}

export const getReview = (id: number) => request<Review>(`/api/reviews/${id}`);
export const getFindings = (id: number) => request<Findings>(`/api/reviews/${id}/findings`);
export const reportUrl = (id: number) => `${BASE_URL}/api/reviews/${id}/report.pdf`;
export const testDataUrl = `${BASE_URL}/api/test-data.zip`;

export const DOC_TYPE_LABELS: Record<string, string> = {
  engineering_drawing: "Engineering drawing",
  process_flow_diagram: "Process flow diagram",
  pfmea: "PFMEA",
  control_plan: "Control plan",
  dimensional_inspection_report: "Dimensional inspection report",
  material_test_report: "Material test report",
  other: "Other",
};
