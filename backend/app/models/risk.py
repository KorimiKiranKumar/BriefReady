from typing import Dict, List, Literal, Optional
from pydantic import BaseModel, Field

RiskCategoryLabel = Literal["Low Risk", "Medium Risk", "High Risk", "Critical Risk"]
RiskSeverity = Literal["Low", "Medium", "High", "Critical"]
RiskActionStatus = Literal["open", "in_progress", "resolved"]
RiskTrend = Literal["initial", "improving", "worsening", "stable"]


class RiskWeightsConfig(BaseModel):
    budget_weight: float = Field(default=20.0, ge=0.0, le=100.0)
    deadline_weight: float = Field(default=18.0, ge=0.0, le=100.0)
    requirement_weight: float = Field(default=16.0, ge=0.0, le=100.0)
    technical_weight: float = Field(default=12.0, ge=0.0, le=100.0)
    scope_creep_weight: float = Field(default=14.0, ge=0.0, le=100.0)
    communication_weight: float = Field(default=10.0, ge=0.0, le=100.0)
    delivery_weight: float = Field(default=10.0, ge=0.0, le=100.0)


class RiskConfigInput(BaseModel):
    project_id: Optional[str] = None
    weights: RiskWeightsConfig = Field(default_factory=RiskWeightsConfig)


class RiskConfigOut(RiskConfigInput):
    id: str
    scope_key: str
    is_custom: bool = False
    updated_by: Optional[str] = None
    updated_at: str


class RiskAnalyzeRequest(BaseModel):
    use_ai_explanation: bool = True


class RiskActionUpdateRequest(BaseModel):
    status: RiskActionStatus
    resolution_note: str = Field(default="", max_length=1000)


class CategoryScoreItem(BaseModel):
    key: str
    label: str
    score: float
    weight: float
    weighted_contribution: float
    severity: RiskSeverity
    data_status: Literal["observed", "partial", "Unknown"]
    summary: str


class RiskFactorItem(BaseModel):
    risk_key: str
    title: str
    category: str
    severity: RiskSeverity
    score_impact: float
    actual_data: str
    reason: str
    consequence: str
    prevention: str
    action_status: RiskActionStatus = "open"
    resolution_note: str = ""
    updated_at: Optional[str] = None


class RiskRecommendationItem(BaseModel):
    risk_key: str
    title: str
    severity: RiskSeverity
    category: str
    action_text: str
    action_status: RiskActionStatus = "open"


class SeverityChangeItem(BaseModel):
    risk_key: str
    title: str
    previous_severity: RiskSeverity
    current_severity: RiskSeverity


class ProjectRiskAssessmentOut(BaseModel):
    id: str
    project_id: str
    project_name: str
    overall_score: float
    previous_score: Optional[float] = None
    score_delta: Optional[float] = None
    trend: RiskTrend = "initial"
    risk_category: RiskCategoryLabel
    ai_mode: Literal["live_llm", "rule_based"]
    ai_model: str
    ai_notice: str
    disclaimer: str
    category_scores: List[CategoryScoreItem] = Field(default_factory=list)
    risk_factors: List[RiskFactorItem] = Field(default_factory=list)
    recommendations: List[RiskRecommendationItem] = Field(default_factory=list)
    ai_summary: str
    newly_identified_risks: List[str] = Field(default_factory=list)
    resolved_risks: List[str] = Field(default_factory=list)
    severity_changes: List[SeverityChangeItem] = Field(default_factory=list)
    data_completeness: Dict[str, str] = Field(default_factory=dict)
    weights_used: RiskWeightsConfig
    created_by_id: str
    created_by_name: str
    created_at: str
