// Mirrors the backend Pydantic schemas (backend/app/schemas). Keep in sync when they change.

export type Locale = "en" | "ar";

export interface User {
  id: string;
  email: string;
  full_name: string;
  preferred_locale: Locale;
  created_at: string;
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
