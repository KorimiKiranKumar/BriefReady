from typing import Dict, List, Literal, Optional
from pydantic import BaseModel, Field

ComplexityLevel = Literal["Low", "Medium", "High"]
BudgetVarianceStatus = Literal["UNDER-SCOPED", "ALIGNED", "COMFORTABLE"]
TimelineFeasibilityStatus = Literal["UNREALISTIC", "TIGHT", "FEASIBLE", "COMFORTABLE"]
MissingSeverity = Literal["Critical", "Important", "Optional"]


class HourlyRatesConfig(BaseModel):
    frontend_rate: float = Field(default=600.0, gt=0, le=100000)
    backend_rate: float = Field(default=700.0, gt=0, le=100000)
    database_rate: float = Field(default=650.0, gt=0, le=100000)
    integration_rate: float = Field(default=800.0, gt=0, le=100000)
    ui_ux_rate: float = Field(default=550.0, gt=0, le=100000)
    qa_devops_rate: float = Field(default=500.0, gt=0, le=100000)


class EstimationConfigInput(BaseModel):
    project_id: Optional[str] = None
    currency: str = Field(default="₹", max_length=8)
    hourly_rates: HourlyRatesConfig = Field(default_factory=HourlyRatesConfig)
    hours_per_working_day: float = Field(default=6.0, ge=2.0, le=12.0)
    parallel_team_factor: float = Field(default=1.25, ge=1.0, le=4.0)
    contingency_percent: float = Field(default=10.0, ge=0.0, le=35.0)


class EstimationConfigOut(EstimationConfigInput):
    id: str
    scope_key: str
    is_custom: bool = False
    updated_by: Optional[str] = None
    updated_at: str


class EstimateGenerateRequest(BaseModel):
    custom_requirements_text: Optional[str] = Field(default=None, max_length=15000)
    confirmed_optional_modules: List[str] = Field(default_factory=list)
    include_contingency: bool = True
    override_config: Optional[EstimationConfigInput] = None


class ModuleEstimateItem(BaseModel):
    module_key: str
    module_name: str
    category: str
    complexity: ComplexityLevel
    base_hours: float
    complexity_multiplier: float
    estimated_hours: float
    rate_role: str
    hourly_rate: float
    estimated_cost: float
    required_skills: List[str] = Field(default_factory=list)
    reason: str
    is_optional_confirmed: bool = False


class AdditionalCostItem(BaseModel):
    label: str
    amount: float
    reason: str


class CostIncreasingFactor(BaseModel):
    factor_name: str
    source_type: Literal["calculated", "ai_insight"]
    reason: str
    affected_module: str
    additional_hours: float = 0.0
    additional_cost: float = 0.0


class MissingRequirementFinding(BaseModel):
    title: str
    severity: MissingSeverity
    impact_explanation: str
    potential_additional_hours: float
    potential_additional_cost: float
    suggested_module_key: Optional[str] = None


class ComplexityBreakdown(BaseModel):
    frontend_complexity: ComplexityLevel
    backend_complexity: ComplexityLevel
    database_complexity: ComplexityLevel
    integration_complexity: ComplexityLevel
    low_modules_count: int = 0
    medium_modules_count: int = 0
    high_modules_count: int = 0


class ClientBudgetVariance(BaseModel):
    client_budget: float
    estimated_min_cost: float
    estimated_max_cost: float
    estimated_midpoint_cost: float
    budget_difference: float
    budget_difference_vs_min: float
    variance_percent: float
    status: BudgetVarianceStatus
    explanation: str


class TimelineFeasibility(BaseModel):
    requested_deadline: str
    requested_duration_days: int
    estimated_working_days: int
    estimated_calendar_days: int
    estimated_completion_date: str
    hours_per_day: float
    parallel_team_factor: float
    status: TimelineFeasibilityStatus
    scheduling_risks: List[str] = Field(default_factory=list)
    recommendations: List[str] = Field(default_factory=list)


class ProjectEstimateOut(BaseModel):
    id: str
    project_id: str
    project_name: str
    currency: str
    ai_mode: Literal["live_llm", "rule_based"]
    ai_model: str
    ai_notice: str
    is_estimate: bool = True
    disclaimer: str
    project_type: str
    overall_complexity: ComplexityLevel
    complexity_analysis: ComplexityBreakdown
    total_engineering_hours: float
    base_hours_subtotal: float
    module_cost_subtotal: float
    additional_costs: List[AdditionalCostItem] = Field(default_factory=list)
    contingency_percent: float
    contingency_amount: float
    contingency_reason: str
    estimated_cost_min: float
    estimated_cost_max: float
    estimated_cost_midpoint: float
    modules: List[ModuleEstimateItem] = Field(default_factory=list)
    why_this_budget: List[CostIncreasingFactor] = Field(default_factory=list)
    missing_requirements: List[MissingRequirementFinding] = Field(default_factory=list)
    confirmed_optional_modules: List[str] = Field(default_factory=list)
    budget_variance: ClientBudgetVariance
    timeline_feasibility: TimelineFeasibility
    ai_recommendations: List[str] = Field(default_factory=list)
    config_used: EstimationConfigOut
    created_by_id: str
    created_by_name: str
    created_at: str
