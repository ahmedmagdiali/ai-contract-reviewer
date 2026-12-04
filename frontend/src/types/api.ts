// Mirrors the backend Pydantic schemas (backend/app/schemas). Keep in sync when they change.

export type Locale = "en" | "ar";

export interface User {
  id: string;
  email: string;
  full_name: string;
  preferred_locale: Locale;
  created_at: string;
}

export interface CodeSent {
  detail: string;
  expires_in_seconds: number;
  resend_after_seconds: number;
}

export type DocumentFormat = "pdf" | "docx";
export type ExtractionStatus = "pending" | "completed" | "no_text" | "failed";

export interface Contract {
  id: string;
  title: string;
  original_filename: string;
  document_format: DocumentFormat;
  file_size_bytes: number;
  extraction_status: ExtractionStatus;
  extraction_error: string | null;
  page_count: number | null;
  has_native_pages: boolean;
  character_count: number | null;
  extracted_at: string | null;
  created_at: string;
  updated_at: string;
  /** Pages without readable text (scanned/image-only), never analysed. Set on single-contract responses; null in lists. */
  pages_without_text?: number[] | null;
}

export interface ContractList {
  items: Contract[];
  total: number;
  limit: number;
  offset: number;
}

export interface ContractPage {
  page_number: number;
  text: string;
  character_count: number;
}

export interface ContractStats {
  total: number;
  completed: number;
  pending: number;
  no_text: number;
  failed: number;
}

export interface ApiErrorBody {
  error: { code: string; message: string; details: unknown };
}

export interface PublicConfig {
  max_upload_size_mb: number;
  supported_formats: string[];
}

// AI analysis ---------------------------------------------------------------------------------

export type RiskLevel = "low" | "medium" | "high" | "critical";
export type AiProviderMode = "system" | "openai" | "custom";
export type AnalysisStatus = "queued" | "running" | "completed" | "partial" | "failed";
export type AnalysisModuleName =
  | "summary"
  | "clauses"
  | "risks"
  | "obligations"
  | "payments"
  | "dates"
  | "missing_clauses";

export interface AiProviderInfo {
  available: boolean;
  mode: AiProviderMode;
  label: string | null;
  model: string | null;
  /** Model a new chat would use (may differ from the analysis model). */
  chat_model: string | null;
  reason: string | null;
}

export interface AnalysisRunSummary {
  id: string;
  contract_id: string;
  status: AnalysisStatus;
  provider_mode: AiProviderMode;
  provider_label: string;
  model: string;
  output_language: Locale;
  modules: AnalysisModuleName[];
  error: string | null;
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
  /** The contract was extracted again after this analysis read it: quotes and pages belong to the earlier text. */
  stale: boolean;
}

export interface AnalysisResult {
  module: AnalysisModuleName;
  module_version: number;
  status: "completed" | "failed";
  output: Record<string, unknown> | null;
  error: string | null;
}

export interface AnalysisRun extends AnalysisRunSummary {
  results: AnalysisResult[];
  /** Pages of the analysed text without readable text; null when unknown (stale or not started). */
  pages_without_text: number[] | null;
}

/**
 * Added by the server to every item that cites the contract (see grounding.py). `source_verified`
 * means the quote exists in the document, not that the item's interpretation is correct.
 */
export interface SourceRef {
  source_text: string | null;
  page_number: number | null;
  source_verified: boolean;
  /** Fields with numbers (amounts, dates, deadlines, descriptions) not found anywhere in the contract. */
  unverified_fields?: string[];
  /** Fields with numbers found in the contract but not in this item's own quote. */
  not_in_quote_fields?: string[];
  /** Deterministic claim/quote contradictions to review (consistency.py). */
  review_flags?: string[];
}

export interface Finding extends SourceRef {
  title: string;
  description: string;
  risk_level: RiskLevel;
  explanation: string;
  suggested_action: string;
}

export interface SummaryOutput {
  contract_type: string | null;
  parties: (SourceRef & { name: string; role: string | null })[];
  summary: string;
  key_points: string[];
  governing_law: string | null;
  overall_risk: RiskLevel;
  overall_risk_reason: string;
}

export interface ClausesOutput {
  clauses: (SourceRef & { category: string; title: string; summary: string })[];
}

export interface RisksOutput {
  findings: Finding[];
}

export interface ObligationsOutput {
  obligations: (SourceRef & {
    party: string;
    obligation: string;
    deadline: string | null;
    risk_level: RiskLevel;
    explanation: string;
    suggested_action: string;
  })[];
}

export interface PaymentsOutput {
  currency: string | null;
  total_contract_value: string | null;
  unverified_fields?: string[];
  terms: (SourceRef & {
    kind: string;
    description: string;
    amount: string | null;
    payer: string | null;
    due: string | null;
    risk_level: RiskLevel;
    explanation: string;
    suggested_action: string;
  })[];
}

export interface DatesOutput {
  term_length: string | null;
  auto_renewal: boolean | null;
  renewal_terms: string | null;
  notice_period: string | null;
  /** Root facts (term, notice period, renewal terms) with numbers not found in the contract. */
  unverified_fields?: string[];
  dates: (SourceRef & { kind: string; description: string; date: string | null; date_text: string | null })[];
}

export interface MissingClausesOutput {
  missing: {
    clause: string;
    why_it_matters: string;
    risk_level: RiskLevel;
    suggested_action: string;
    /** Server check: "missing_clause_found" when the clauses module found a clause of this type. */
    review_flags?: string[];
    /** Pages of the clauses of this type that were found (with "missing_clause_found"). */
    found_pages?: number[];
  }[];
}

export interface AiSettings {
  mode: AiProviderMode;
  model: string | null;
  base_url: string | null;
  has_api_key: boolean;
  api_key_hint: string | null;
  system_available: boolean;
  system_model: string | null;
  private_endpoints_allowed: boolean;
}

export interface AiSettingsUpdate {
  mode: AiProviderMode;
  api_key?: string | null;
  base_url?: string | null;
  model?: string | null;
}

export interface AiTestResult {
  ok: boolean;
  label: string | null;
  model: string | null;
  message: string | null;
}

// Contract chat ---------------------------------------------------------------------------------

export type ChatEvidence = "supported" | "unsupported" | "not_stated" | "uncertain" | "conversational" | "general";
export type ChatAnswerKind = "conversational" | "general" | "contract" | "mixed";

export interface ChatAnswerData {
  /** Absent on replies stored before answer kinds existed (treated as contract answers). */
  kind?: ChatAnswerKind;
  answer_status: "answered" | "partially_answered" | "not_stated" | "uncertain" | null;
  evidence: ChatEvidence;
  citations: SourceRef[];
  unverified_numbers: string[];
}

export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  status: "pending" | "completed" | "failed";
  content: string;
  answer: ChatAnswerData | null;
  error: string | null;
  created_at: string;
}

export interface ChatConversation {
  id: string;
  contract_id: string;
  title: string;
  provider_label: string;
  model: string;
  created_at: string;
  updated_at: string;
}

export interface ChatConversationDetail extends ChatConversation {
  messages: ChatMessage[];
}

export interface SendMessageResponse {
  user_message: ChatMessage;
  assistant_message: ChatMessage;
}
