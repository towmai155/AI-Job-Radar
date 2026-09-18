export type Job = {
  id: string
  company: string
  title: string
  city: string | null
  source_url: string | null
  requirements: string[]
  responsibilities: string[]
  raw_text?: string
}

export type JobCaptureStatus = "captured" | "recommended" | "contacted" | "ignored"

export type JobCapture = {
  id: string
  user_id: string
  job_id: string | null
  source_site: string
  company: string
  job_title: string
  salary: string | null
  location: string | null
  job_url: string | null
  captured_page_url: string | null
  job_description: string
  job_tags: string[]
  hr_name: string | null
  hr_status: string | null
  hr_active_score: number | null
  match_score: number
  score_breakdown: {
    skills?: { matched?: string[]; missing?: string[]; coverage?: number | null }
    target_role?: { best_match?: string | null; score?: number | null }
    experience?: { matched?: string[]; missing?: string[]; score?: number | null }
    city?: { matched?: string[]; job_location?: string | null; score?: number | null }
    hr_activity?: { score?: number | null; included_in_composite?: boolean }
  }
  score_level: "strong" | "recommended" | "possible" | "low"
  recommendation: string
  composite_score: number
  status: JobCaptureStatus
  created_at: string
  updated_at: string
}

export type KnowledgeDocument = {
  id: string
  user_id: string
  document_type: string
  title: string
  source: string | null
  chunk_count: number
  created_at: string | null
  has_original_file: boolean
  file_name: string | null
  media_type: string | null
  file_size: number | null
  stored_path: string | null
  tags: string[]
}

export type ResumeRewriteSuggestion = {
  section: string
  original: string
  issue: string
  suggested: string
  matched_requirement: string
  evidence: string[]
  needs_confirmation: boolean
}

export type ResumeOptimizationResult = {
  user_id: string
  resume_document_id: string
  job_id: string
  persisted: false
  content: {
    summary: string
    covered_requirements: string[]
    missing_evidence: string[]
    suggestions: ResumeRewriteSuggestion[]
    warnings: string[]
  }
}

export type Application = {
  id: string
  job_id: string
  status: "DRAFT" | "APPROVED" | "SUBMITTED" | "FAILED"
  draft: Record<string, unknown>
  version: number
}

export type AgentStep = {
  key: string
  objective: string
  executor_name: string
  side_effect_level: string
  status: string
  attempts: number
  output: Record<string, unknown> | null
  error_code: string | null
}

export type AgentTask = {
  id: string
  objective: string
  status: string
  consumed_steps: number
  consumed_replans: number
  termination_reason: string | null
  steps: AgentStep[]
  confirmation: { step_key: string; executor_name: string; arguments: Record<string, unknown> } | null
}

export type InterviewTurn = {
  id: string
  prompt: string
  answer: string | null
  total_score: number | null
  feedback: string | null
}

export type InterviewSession = {
  id: string
  job_id: string | null
  mode: "hybrid" | "curated"
  status: string
  target_role: string
  current_prompt: string | null
  turns: InterviewTurn[]
}

export type InterviewReport = {
  total_score: number
  dimension_scores: Record<string, number>
  strengths: string[]
  gaps: string[]
  weak_categories: string[]
  summary: string
}
