import type { Locale } from "./locale";

export type AccountUser = {
  id: string;
  login: string;
  display_name: string;
  role: "admin" | "user";
};
export type Session = {
  maintenance?: boolean;
  account_mode?: boolean;
  locale?: Locale | null;
  user?: AccountUser | null;
  authenticated: boolean;
  setup_required: boolean;
  csrf_token?: string;
};
export type Fact = {
  id: string;
  text: string;
  source: string;
  kind?: "body" | "bullet" | "entry" | "role" | "contact" | "heading" | "title";
};
export type Template = {
  id: string;
  filename: string;
  status: string;
  version?: string;
  facts: Fact[];
  instructions: string;
  created_at: string;
  extracted_text: string;
  ocr?: boolean;
  conversation_id?: string;
  reference?: { sha256: string; page_count: number } | null;
};
export type Profile = { active: Template | null; drafts: Template[] };
export type Artifact = { id: string; format: string; filename: string };
type SearchOutcome = "success" | "empty" | "partial" | "failed";
export type Task = {
  id: string;
  kind: string;
  status: string;
  error?: string | null;
  result?: { outcome?: SearchOutcome; published?: boolean; posting_confirmation?: boolean };
  job_id?: string;
  artifacts: Artifact[];
  created_at: string;
  conversation_id?: string;
  preview_available?: boolean;
  input_summary?: {
    template_id?: string;
    template_version?: string;
    template_filename?: string;
    confirmed_at?: string | null;
    job_title?: string;
    document_source?: { kind: "original" | "saved"; checked_at?: string; url?: string };
    job_version?: {
      snapshot_id?: string | null;
      run_id?: string | null;
      content_hash: string;
    } | null;
  };
};
export type DocumentPreview = {
  draft: {
    title: string;
    language: string;
    sections: {
      heading: string;
      paragraphs: { text: string; fact_ids: string[]; kind: string }[];
    }[];
  };
  facts: { id: string; text: string; source: string }[];
};
export type PostingStatus = {
  status: "open" | "closed" | "unconfirmed";
  evidence: string;
  checked_at: string;
  url: string;
};
export type JobSkillRequirement = {
  requirement: string;
  status: "met" | "partial" | "unconfirmed";
  cv: string[];
  optional?: boolean;
  explanation?: string;
};
export type JobMatchBlock = {
  key: "role" | "experience" | "skills" | "languages";
  score: number | null;
  required_status?: "met" | "below" | "unconfirmed" | null;
  cv: string[];
  vacancy: string[];
  explanation: string;
  skill_requirements?: JobSkillRequirement[];
};
export type JobMatchAssessment = {
  score: number | null;
  blocks: JobMatchBlock[];
  target_role?: string | null;
  unchecked_requirements?: string[];
};
export type Job = {
  id: string;
  needs_refresh?: boolean;
  manual_version?: number | null;
  description_quality?: string;
  posting?: PostingStatus | null;
  summary_version?: string;
  summary?: { field: string; value: string; evidence: string; url: string }[];
  language_evidence?: { kind: string; languages: string[]; evidence: string; alternatives?: string[][]; level?: string }[];
  work_time?: {
    evidence: string;
    zone: string | null;
    start: string | null;
    end: string | null;
    mandatory: boolean;
    minimum_overlap?: number | null;
    needs_review: boolean;
    local_start?: string;
    local_end?: string;
  } | null;
  title: string;
  company: string;
  source?: string;
  russian_company?: boolean;
  location: string;
  location_restrictions?: string[];
  url: string;
  description: string;
  salary: string | null;
  match_reasons: string[];
  match_assessment?: JobMatchAssessment;
  cv_match_below_threshold?: boolean;
  published_at: string | null;
  updated_at?: string | null;
  last_seen_at?: string | null;
  fetched_at?: string | null;
  freshness?: string;
  location_status?: string;
  details: {
    languages: string[];
    programming_languages: string[];
    qa_types: string[];
    responsibilities: string[];
    requirements: string[];
    preferred_requirements?: string[];
  };
  applied_at: string | null;
  archived_at: string | null;
  documents: Task[];
};
export type JobPage = {
  criteria_changed?: boolean;
  items: Job[];
  total: number;
  page: number;
  pages: number;
  snapshot_id: string;
  snapshot_at?: string | null;
  last_search_at?: string | null;
  search_run?: SearchRun | null;
  latest_run_id?: string | null;
  schedule?: { enabled: boolean; next_run_at: number } | null;
};
export type Message = {
  id: string;
  role: string;
  text: string;
  status?: string;
  created_at: string;
};
export type View = "manual" | "active" | "applied" | "archive" | "profile";

export type SearchRun = {
  id: string;
  created_at: string;
  completed_at: string | null;
  profile_version?: string | null;
  inputs?: { profile_name?: string | null };
  state?: string;
  outcome?: SearchOutcome;
  published?: boolean;
  task_status: string;
  task_error?: string | null;
  count?: number;
  errors?: string[];
  diagnostics?: {
    fetched: number;
    duplicates: number;
    rejected: Record<string, number>;
    retained: number;
    archived: number;
    applied: number;
  };
  sources?: {
    id: string;
    name: string;
    fetched_at: string;
    count?: number;
    snapshot_date?: string;
    error: string | null;
    limited: boolean;
    cached: boolean;
  }[];
};
