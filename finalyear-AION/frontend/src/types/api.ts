export type PlanTaskResponse = {
  id: string;
  action: string;
  agent: string;
  parameters: Record<string, unknown>;
  depends_on?: string[];
  requires_confirmation?: boolean;
  risk_level?: "LOW" | "MEDIUM" | "HIGH" | "BLOCKED" | null;
  security_status?: string | null;
  security_reason?: string | null;
};

export type PlanResponse = {
  workflow_id: string;
  workflow_db_id: number;
  goal: string;
  tasks: PlanTaskResponse[];
  required_capabilities: Record<string, string[]>;
  missing_permissions?: Array<{ capability: string; scope: string; granted: boolean; task_id?: string }>;
  risk_level?: "LOW" | "MEDIUM" | "HIGH" | "BLOCKED" | null;
  blocked?: boolean;
};

export type ResearchPlanResponse = {
  workflow_id: string;
  goal: string;
  topic: string;
  status: string;
  stage: string;
  stage_status: string;
  message: string;
  permission: {
    action: string;
    path: string;
    capability: string;
    message: string;
  } | null;
  downloads_path: string;
  output_dir?: string;
  output_name?: string;
  output_format?: "pdf" | "docx";
  title?: string;
  saved_path: string | null;
  error: string | null;
  sources?: ResearchSource[];
  collection?: { candidates?: number; retained?: number; rejected_irrelevant?: number; duplicates_removed?: number };
  tasks: Array<{ id: string; action: string; agent: string; parameters: Record<string, unknown> }>;
  required_capabilities: Record<string, string[]>;
};

export type ResearchSource = {
  title: string;
  url: string;
  kind?: string;
  year?: number | null;
  venue?: string | null;
  provider?: string;
};
