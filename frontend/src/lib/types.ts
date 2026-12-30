export type UserRole = "INSTRUCTOR" | "STUDENT";
export type CourseStatus = "active" | "archived";
export type DocumentVisibility = "instructor_only" | "course_members";

export const DOCUMENT_TYPE_OPTIONS = [
  { value: "course_outline", label: "Course Outline" },
  { value: "lecture_notes", label: "Lecture Notes" },
  { value: "reference_material", label: "Reference Material" },
  { value: "assignment_instructions", label: "Assignment Instructions" },
  { value: "exam_guidelines", label: "Examination Guidelines" },
  { value: "marking_scheme", label: "Marking Document" },
  { value: "assignment_rubric", label: "Assignment Rubric" },
  { value: "exam_paper", label: "Exam Paper" },
] as const;

export const BLOOM_LEVEL_OPTIONS = [
  "Remember",
  "Understand",
  "Apply",
  "Analyze",
  "Evaluate",
  "Create",
] as const;

export interface HealthResponse {
  status: string;
  service: string;
  environment: string;
  database: string;
  phase: number;
  gemini_configured: boolean;
}

export interface UserSummary {
  id: number;
  full_name: string;
  email: string;
  role: UserRole;
  is_active: boolean;
  created_at: string;
}

export interface LoginResponse {
  message: string;
  access_token: string;
  token_type: string;
  user: UserSummary;
}

export interface CourseSummary {
  id: number;
  code: string;
  title: string;
  description: string | null;
  department: string | null;
  semester: string | null;
  academic_year: string | null;
  status: CourseStatus;
  instructor_id: number;
  instructor_name: string;
  clo_count: number;
  document_count: number;
  student_count: number;
  created_at: string;
  updated_at: string | null;
}

export interface CoursePayload {
  code: string;
  title: string;
  description?: string | null;
  department?: string | null;
  semester?: string | null;
  academic_year?: string | null;
  status?: CourseStatus;
}

export interface CLOResponse {
  id: number;
  course_id: number;
  code: string;
  description: string;
  topic_references: string | null;
  bloom_level: string | null;
  source_document_id: number | null;
  order_index: number;
  created_at: string;
  updated_at: string | null;
}

export interface CLOPayload {
  code: string;
  description: string;
  topic_references?: string | null;
  bloom_level?: string | null;
  order_index?: number;
  source_document_id?: number | null;
}

export interface EnrollmentSummary {
  id: number;
  course_id: number;
  student_id: number;
  student_name: string;
  student_email: string;
  status: string;
  enrolled_at: string;
}

export interface DocumentSummary {
  id: number;
  course_id: number;
  course_code: string | null;
  title: string;
  document_type: string;
  file_name: string;
  mime_type: string | null;
  file_size_bytes: number | null;
  page_count: number | null;
  clo_reference: string | null;
  visibility: DocumentVisibility;
  extraction_status: string;
  extraction_error: string | null;
  is_indexed: boolean;
  chunk_count: number;
  store_chunk_count?: number | null;
  index_in_sync?: boolean;
  indexed_at: string | null;
  has_extracted_text: boolean;
  created_at: string;
  updated_at: string | null;
}

export interface DocumentDetail extends DocumentSummary {
  uploaded_by_name: string | null;
  extracted_text: string | null;
  extracted_content: {
    format?: "pdf" | "docx";
    page_count?: number | null;
    pages?: Array<{ page_number: number; text: string }>;
    blocks?: Array<{ order: number; type: "paragraph" | "table"; text: string }>;
  } | null;
}

export interface DocumentUploadResponse {
  message: string;
  extraction_message: string;
  indexing_message?: string | null;
  document: DocumentSummary;
}

export interface ModulePlaceholder {
  id: string;
  title: string;
  description: string;
  status: string;
  target_phase: string;
}

export interface InstructorDashboardResponse {
  user_name: string;
  role: UserRole;
  courses_count: number;
  students_count: number;
  documents_count: number;
  clos_count: number;
  courses: CourseSummary[];
  modules: ModulePlaceholder[];
}

export interface StudentDashboardResponse {
  user_name: string;
  role: UserRole;
  enrolled_courses_count: number;
  clos_count: number;
  materials_count: number;
  courses: CourseSummary[];
  modules: ModulePlaceholder[];
}

export interface RagDiagnostic {
  code: string;
  message: string;
  accessible_documents: number;
  extracted_documents: number;
  indexed_documents: number;
  permitted_chunks_in_store: number;
  unextracted_documents: number;
  unindexed_extracted_documents: number;
  out_of_sync_documents: number;
  restricted_documents_in_course: number;
}

export interface RagStatusResponse {
  embedding_model: string;
  collection_name: string;
  total_accessible_documents: number;
  extracted_documents: number;
  indexed_documents: number;
  total_chunks_in_store: number;
  storage_available?: boolean;
  storage_error?: string | null;
  collection_total_chunks?: number;
  unextracted_documents?: number;
  unindexed_extracted_documents?: number;
  out_of_sync_documents?: number;
  diagnostic_code?: string;
  diagnostic_message?: string;
}

export interface DocumentIndexResult {
  document_id: number;
  title: string;
  chunk_count: number;
  is_indexed: boolean;
  indexed_at: string | null;
  message: string;
}

export interface CourseIndexResponse {
  course_id: number;
  indexed_count: intOrNum;
  skipped_count: intOrNum;
  failed_count: intOrNum;
  total_chunks_added: intOrNum;
  results: DocumentIndexResult[];
}

type intOrNum = number;

export interface RagSourceReference {
  chunk_id: string;
  course_id: number;
  course_code: string;
  document_id: number;
  document_title: string;
  file_name: string;
  document_type: string;
  visibility: string;
  clo_reference: string | null;
  source_format: string;
  chunk_index: number;
  page_number: number | null;
  block_order_start: number | null;
  block_order_end: number | null;
  block_types: string | null;
  citation: string;
  similarity_score: number;
  text: string;
}

export interface RagSearchResponse {
  query: string;
  course_id: number | null;
  embedding_model: string;
  result_count: number;
  results: RagSourceReference[];
  diagnostic?: RagDiagnostic | null;
}

export interface AgentStatusResponse {
  agent_name: string;
  orchestrator: string;
  phase: number;
  gemini_enabled?: boolean;
  gemini_configured: boolean;
  model_id: string;
  fallback_models?: string[];
  supported_workflows: string[];
  available_tools: string[];
}

export interface ToolExecutionSummary {
  tool_name: string;
  arguments: Record<string, unknown>;
  summary: string;
}

export interface AgentRunResponse {
  agent_name: string;
  orchestrator: string;
  model_id: string;
  fallback_used?: boolean;
  attempted_models?: string[];
  workflow: string;
  course_id: number | null;
  answer: string;
  sources: RagSourceReference[];
  tool_executions: ToolExecutionSummary[];
  validation_warnings: string[];
}

// ---------------------------------------------------------------------------
// Phase 5 — Instructor Specialized Modules
// ---------------------------------------------------------------------------

export type ExamDifficulty = "Medium" | "Hard" | "Mixed";

export interface ExtractedUnitItem {
  unit_number: string | null;
  title: string;
  topics: string[];
  mapped_clo_codes: string[];
}

export interface ExtractedCLOItem {
  code: string;
  description: string;
  bloom_level: string | null;
  topic_references: string | null;
}

export interface CLOAnalyzeResponse {
  course_id: number;
  course_code: string;
  document_id: number;
  document_title: string;
  summary: string;
  units: ExtractedUnitItem[];
  clos: ExtractedCLOItem[];
  recommendations: string[];
  model_id: string;
}

export interface CLOApplyResponse {
  created_count: number;
  updated_count: number;
  total_clos: number;
}

export interface MarksValidationData {
  expected_total_marks?: number;
  actual_total_marks?: number;
  is_total_valid?: boolean;
  difference?: number;
  by_clo?: Record<string, { marks: number; percentage: number }>;
  by_question_type?: Record<string, { marks: number; percentage: number }>;
  by_difficulty?: Record<string, { marks: number; percentage: number }>;
  clo_coverage?: {
    required_clos: string[];
    covered_clos: string[];
    missing_clos: string[];
    extra_clos: string[];
    coverage_percentage: number;
    is_fully_covered: boolean;
  } | null;
  total_questions?: number;
  duplicate_warnings?: Array<{
    question_a: string;
    question_b: string;
    similarity: number;
    reason: string;
  }>;
}

export interface ExamBlueprintResponse {
  id: number;
  course_id: number;
  course_code: string | null;
  title: string;
  total_marks: number;
  duration_minutes: number;
  difficulty: string;
  status: "draft" | "approved";
  selected_clos: string[];
  topics_text: string | null;
  question_config: Record<string, number>;
  blueprint: {
    summary?: string;
    sections?: Array<{
      section_name: string;
      question_type: string;
      question_count: number;
      marks_per_question: number;
      total_marks: number;
      items?: Array<{
        label: string;
        clo_code: string;
        topic?: string;
        difficulty?: string;
        marks: number;
      }>;
    }>;
    difficulty_notes?: string;
    recommendations?: string[];
  };
  validation: MarksValidationData;
  created_at: string;
  updated_at: string;
}

export interface ExamPaperMCQ {
  question: string;
  options: string[];
  correct_answer: string;
  explanation?: string;
  marks: number;
  clo_code?: string;
  difficulty?: string;
}

export interface ExamPaperTextQuestion {
  question: string;
  answer_key?: string;
  marking_scheme?: string;
  marks: number;
  clo_code?: string;
  difficulty?: string;
}

export interface ExamPaperResponse {
  id: number;
  course_id: number;
  course_code: string | null;
  blueprint_id: number | null;
  title: string;
  total_marks: number;
  duration_minutes: number;
  difficulty: string;
  instructions: string | null;
  sections: {
    instructions?: string;
    mcqs?: ExamPaperMCQ[];
    short_questions?: ExamPaperTextQuestion[];
    long_questions?: ExamPaperTextQuestion[];
  };
  validation: MarksValidationData;
  sources: RagSourceReference[];
  status: "draft" | "finalized";
  created_at: string;
  updated_at: string;
}

export interface PaperCheckReportResponse {
  id: number;
  course_id: number;
  course_code: string | null;
  exam_paper_id: number | null;
  source_label: string;
  source_file_name: string | null;
  report: {
    summary?: string;
    questions?: Array<{
      label: string;
      question: string;
      marks: number;
      clo_code?: string;
      difficulty?: string;
      in_syllabus?: boolean;
      ambiguity_note?: string | null;
    }>;
    marks_distribution?: MarksValidationData | null;
    duplicate_questions?: Array<{
      question_a: string;
      question_b: string;
      similarity: number;
      reason: string;
    }>;
    ambiguous_questions?: Array<{ label: string; issue: string; suggestion?: string }>;
    out_of_syllabus_questions?: Array<{ label: string; reason: string }>;
    difficulty_assessment?: string;
    recommendations?: string[];
  };
  created_at: string;
}

export interface RubricLevels {
  excellent: string;
  good: string;
  satisfactory: string;
  needs_improvement: string;
}

export interface RubricCriterion {
  id: string;
  criterion: string;
  description: string;
  clo_code: string | null;
  max_marks: number;
  levels: RubricLevels;
}

export interface AssignmentQuestion {
  id: string;
  label?: string | null;
  title?: string | null;
  section?: string | null;
  prompt: string;
  marks: number;
  clo_code?: string | null;
}

export interface AssignmentAnswerKeyItem {
  question_id: string;
  model_answer: string;
  solution_steps: string;
  expected_outcomes: string;
  marking_scheme: string;
  max_marks?: number | null;
}

export interface AssignmentResponse {
  id: number;
  course_id: number;
  course_code: string | null;
  course_title?: string | null;
  title: string;
  objective?: string | null;
  instructions: string;
  total_marks: number;
  rubric_marks_sum: number;
  questions_marks_sum?: number;
  is_marks_balanced: boolean;
  is_questions_balanced?: boolean;
  due_date: string | null;
  status: "draft" | "published";
  source_type?: "structured" | "uploaded";
  original_file_name?: string | null;
  mime_type?: string | null;
  file_size_bytes?: number | null;
  has_uploaded_file?: boolean;
  selected_clos?: string[];
  questions?: AssignmentQuestion[];
  rubric_criteria: RubricCriterion[];
  allow_late_submissions?: boolean;
  allow_resubmission_before_due?: boolean;
  answer_key?: AssignmentAnswerKeyItem[];
  answers_approved?: boolean;
  has_answer_key_file?: boolean;
  answer_key_file_name?: string | null;
  instructor_notes?: string | null;
  published_at?: string | null;
  created_at: string;
  updated_at: string;
}

export interface GradedQuestionItem {
  question_id: string;
  label?: string | null;
  question: string;
  clo_code?: string | null;
  max_marks: number;
  awarded_marks: number;
  assessment: string;
  student_answer_excerpt?: string | null;
  strengths: string[];
  weaknesses: string[];
  feedback: string;
  mistake_category?: string | null;
}

export interface EvaluationReportPayload {
  summary: string;
  questions: GradedQuestionItem[];
  total_score: number;
  max_score: number;
  percentage: number;
  overall_assessment: string;
  clo_performance: Record<string, { score: number; max_score: number; percentage: number; attempts: number }>;
  weak_clos: string[];
  recommended_improvements: string[];
  validation_warnings: string[];
  model_id?: string | null;
}

export interface StudentSubmissionResponse {
  id: number;
  assignment_id: number;
  course_id: number;
  original_file_name: string;
  mime_type: string;
  file_size_bytes: number;
  student_comments: string | null;
  submitted_at: string;
  updated_at: string;
  revision_count: number;
  is_late: boolean;
  evaluation_status: "submitted" | "ai_evaluated_pending_review" | "released";
  final_total_score: number | null;
  final_max_score: number | null;
  final_percentage: number | null;
  instructor_comments: string | null;
  released_at: string | null;
  released_report: EvaluationReportPayload | null;
}

export interface InstructorSubmissionSummary {
  id: number;
  assignment_id: number;
  course_id: number;
  student_id: number;
  student_name: string;
  student_email: string;
  original_file_name: string;
  mime_type: string;
  file_size_bytes: number;
  student_comments: string | null;
  submitted_at: string;
  updated_at: string;
  revision_count: number;
  is_late: boolean;
  evaluation_status: "submitted" | "ai_evaluated_pending_review" | "released";
  ai_total_score: number | null;
  ai_max_score: number | null;
  ai_percentage: number | null;
  ai_evaluated_at: string | null;
  ai_model_id: string | null;
  final_total_score: number | null;
  final_max_score: number | null;
  final_percentage: number | null;
  instructor_comments: string | null;
  reviewed_at: string | null;
  released_at: string | null;
  mistake_tracker_synced: boolean;
}

export interface InstructorSubmissionDetail extends InstructorSubmissionSummary {
  ai_evaluation: EvaluationReportPayload | null;
  final_evaluation: EvaluationReportPayload | null;
  extracted_text_preview: string | null;
}

export interface PendingStudentItem {
  student_id: number;
  student_name: string;
  student_email: string;
}

export interface AssignmentSubmissionsRosterResponse {
  assignment_id: number;
  assignment_title: string;
  due_date: string | null;
  total_marks: number;
  total_enrolled: number;
  submitted_count: number;
  pending_count: number;
  late_count: number;
  evaluated_count: number;
  released_count: number;
  submissions: InstructorSubmissionSummary[];
  pending_students: PendingStudentItem[];
}

export interface NotificationItem {
  id: number;
  course_id: number;
  course_code: string | null;
  course_title: string | null;
  assignment_id: number;
  assignment_title: string | null;
  assignment_source_type: string | null;
  type: string;
  title: string;
  message: string;
  due_date: string | null;
  is_read: boolean;
  created_at: string;
  read_at: string | null;
}

export interface NotificationListResponse {
  unread_count: number;
  total_count: number;
  notifications: NotificationItem[];
}

// ---------------------------------------------------------------------------
// Phase 6 — Student Specialized Modules
// ---------------------------------------------------------------------------

export interface PracticeQuestion {
  id: string;
  type: "mcq" | "short";
  clo_code: string;
  difficulty: string;
  marks: number;
  question: string;
  options?: string[];
  correct_answer?: string;
  expected_answer?: string;
  key_concepts?: string[];
  explanation?: string;
}

export interface PracticeQuestionResult {
  question_id: string;
  type: "mcq" | "short";
  clo_code: string;
  question: string;
  student_answer: string;
  expected_answer: string;
  score: number;
  max_score: number;
  percentage: number;
  is_correct: boolean;
  feedback: string;
  mistake_category?: string | null;
  mistake_summary?: string | null;
}

export interface PracticeSessionResponse {
  id: number;
  course_id: number;
  course_code: string | null;
  title: string;
  selected_clos: string[];
  difficulty: string;
  question_count: number;
  questions: PracticeQuestion[];
  attempt_answers: Record<string, string>;
  feedback: {
    question_results?: PracticeQuestionResult[];
    clo_performance?: Record<string, { score: number; max_score: number; percentage: number; attempts: number }>;
    weak_clos?: string[];
    overall_percentage?: number;
  };
  score: number | null;
  max_score: number | null;
  percentage: number | null;
  status: "generated" | "submitted";
  sources: RagSourceReference[];
  created_at: string;
  submitted_at: string | null;
}

export interface RubricTraceReportResponse {
  id: number;
  course_id: number;
  course_code: string | null;
  assignment_id: number;
  assignment_title: string | null;
  submission_title: string;
  source_file_name: string | null;
  report: {
    summary?: string;
    overall_readiness_percent?: number;
    met_count?: number;
    partial_count?: number;
    missing_count?: number;
    criteria_checks?: Array<{
      criterion_id?: string;
      criterion: string;
      clo_code?: string;
      max_marks?: number;
      status: "met" | "partial" | "missing";
      evidence?: string;
      missing_details?: string;
    }>;
    correction_checklist?: Array<{
      priority: string;
      criterion: string;
      item: string;
      completed: boolean;
    }>;
    recommendations?: string[];
  };
  created_at: string;
}

export interface AnswerEvaluationResponse {
  id: number;
  course_id: number;
  course_code: string | null;
  assignment_id: number | null;
  clo_code: string | null;
  question_text: string;
  student_answer: string;
  marking_scheme_source: string;
  score: number;
  max_score: number;
  percentage: number;
  evaluation: {
    summary?: string;
    inferred_clo_code?: string;
    strengths?: string[];
    weaknesses?: string[];
    missing_concepts?: string[];
    improvement_suggestions?: string[];
    criteria_breakdown?: Array<{
      criterion: string;
      awarded: number;
      max_marks: number;
      note?: string;
    }>;
  };
  sources: RagSourceReference[];
  created_at: string;
}

export interface StudyPlanResponse {
  id: number;
  course_id: number;
  course_code: string | null;
  title: string;
  exam_date: string;
  hours_per_week: number;
  days_remaining: number;
  weak_clos: string[];
  performance_snapshot: Record<string, unknown>;
  plan: {
    summary?: string;
    priority_clos?: Array<{
      clo_code: string;
      priority: string;
      recommended_hours: number;
      reason: string;
    }>;
    schedule?: Array<{
      period: string;
      focus_clos: string[];
      hours: number;
      tasks: string[];
      milestone?: string;
    }>;
    revision_tips?: string[];
  };
  created_at: string;
}

export interface MistakeSummaryResponse {
  course_id: number;
  course_code: string;
  total_attempts: number;
  overall_percentage: number;
  weak_threshold_percent: number;
  clo_performance: Record<string, { score: number; max_score: number; percentage: number; attempts: number }>;
  weak_clos: string[];
  recurring_mistakes: Array<{
    clo_code: string;
    category: string;
    count: number;
    example_summary: string;
  }>;
  recent_attempts: Array<{
    id: number;
    clo_code: string;
    source_type: string;
    question_excerpt: string;
    score: number;
    max_score: number;
    percentage: number;
    is_correct: boolean;
    mistake_category: string | null;
    mistake_summary: string | null;
    created_at: string;
  }>;
}

export interface MistakeRevisionSessionResponse {
  id: number;
  course_id: number;
  course_code: string | null;
  target_clos: string[];
  questions: Array<{
    id?: string;
    clo_code?: string;
    targets_mistake?: string;
    difficulty?: string;
    question: string;
    model_answer?: string;
    explanation?: string;
    revision_tip?: string;
  }>;
  created_at: string;
}
