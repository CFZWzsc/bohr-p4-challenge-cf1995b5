"""Immutable record definitions and declarative rubric tables for protocol synthesis."""
from __future__ import annotations

from decimal import Decimal
from typing import Any, NamedTuple


MAX_RESULT_BYTES = 22528
MAX_DOSSIER_CHARS = 5800
RULES_TAG = "exp-protocol-kernel-v2"

ALLOWED_STATUSES = ("answered", "partial", "insufficient_evidence")

OBJECTIVE_ALIASES = (
    "objective",
    "research_goal",
    "goal",
    "research_question",
    "question",
    "task_instruction",
    "instruction",
    "prompt",
    "task",
    "title",
)

PARAM_ALIASES = (
    "parameters",
    "parameter_domains",
    "parameter_ranges",
    "domains",
    "operating_bounds",
)

FACTOR_ALIASES = (
    "variables",
    "factors",
    "endpoints",
    "measurements",
    "independent_variables",
)

CANDIDATE_ALIASES = (
    "candidate_plans",
    "plans",
    "plan_versions",
    "versions",
    "candidates",
    "revisions",
    "options",
)

RESOURCE_ALIASES = (
    "resources",
    "materials",
    "equipment",
    "consumables",
    "reagents",
    "inventory",
    "catalog",
    "items",
    "supplies",
)

EXCLUSION_ALIASES = (
    "mutual_exclusions",
    "exclusions",
    "forbidden_combinations",
    "incompatibilities",
)

BUDGET_ALIASES = ("budget_limit", "max_budget", "cost_limit", "max_cost", "budget")
WINDOW_ALIASES = ("time_window_h", "booking_window_h", "deadline_h", "time_window", "max_hours")
UNAVAILABLE_TOKENS = ("unavailable", "out_of_stock", "maintenance", "broken", "uncalibrated", "offline", "booked_out")
ETHICS_TOKENS = ("ethic", "animal", "human", "clinical", "patient", "irb", "iacuc", "biosafety", "伦理", "动物", "受试者")

# Phrases indicating inappropriate retrospective/executed claims inside a prospective planning output
PROSPECTIVE_RED_FLAGS = (
    ("wet_lab_completed_claim", ("实验已经完成并测得", "实际湿实验测得结果", "we executed the wet-lab run and measured", "confirmed experimental measurements obtained")),
    ("live_quote_claim", ("已获供应商正式签字报价", "confirmed live vendor quotation", "verified real-time warehouse stock")),
    ("permit_granted_claim", ("已通过机构伦理审批批号", "ehs safety permit has been officially approved", "irb/iacuc approval granted")),
)


class ParamBound(NamedTuple):
    name: str
    unit: str | None
    low: Decimal | None
    high: Decimal | None
    step: Decimal | None
    discrete: tuple[Any, ...]
    hw_cap: Decimal | None
    mat_cap: Decimal | None
    safe_cap: Decimal | None
    nominal: Any
    origin: str


class FactorSpec(NamedTuple):
    name: str
    role: str
    definition: str
    assay: str
    unit: str | None
    low: Decimal | None
    high: Decimal | None
    discrete: tuple[Any, ...]


class ResourceRow(NamedTuple):
    name: str
    category: str
    qty: Decimal | None
    unit: str | None
    unit_price: Decimal | None
    hours: Decimal | None
    line_cost: Decimal | None
    availability: str
    origin: str


class ExclusionRule(NamedTuple):
    rule_id: str
    clauses: tuple[tuple[str, str, Any], ...]
    expression: str
    reason: str


class PlanSnapshot(NamedTuple):
    version: str
    label: str
    order_index: int
    raw: dict[str, Any]


class CandidateVerdict(NamedTuple):
    version: str
    label: str
    verdict: str
    rank_tuple: tuple[int, int, int, int, Decimal, Decimal]
    blockers: tuple[str, ...]
    warnings: tuple[str, ...]
    estimated_cost: Decimal | None
    estimated_hours: Decimal | None
    control_count: int


class VersionDelta(NamedTuple):
    from_version: str
    to_version: str
    field: str
    before: Any
    after: Any


class MaterialArtifact(NamedTuple):
    rel_name: str
    kind: str
    parser: str
    lines: tuple[str, ...]
    rows: tuple[dict[str, str], ...]


class LoadedCorpus(NamedTuple):
    case_path: str
    case_basename: str
    case_sha256: str | None
    case_exists: bool
    case_parse_error: str | None
    case_data: dict[str, Any]
    task_text: str
    materials: tuple[MaterialArtifact, ...]
    sibling_cases: tuple[tuple[str, str], ...]


# Declarative templates for step skeleton, controls, risks, and institutional confirmation gates
STEP_BLUEPRINTS: tuple[tuple[str, str, str, str], ...] = (
    (
        "P1",
        "材料核验与前处理准备",
        "核对耗材批号、前驱体/试剂规格与仪器校准有效期，完成匿名样品编码与基线环境记录。",
        "物料核验与匿名编码台账",
    ),
    (
        "P2",
        "分层区组与盲法随机分配",
        "按预约时间窗或处理批次划分统计区组，使用固定随机种子将处理组与多臂对照组均衡分配至各区组并封存编码表。",
        "区组随机化分配表（含随机种子）",
    ),
    (
        "P3",
        "设备预检、基线校准与安全点检",
        "执行仪器零点校准、量程核验与安全联锁检查，留存预检曲线与参数锁定日志。",
        "设备校准与联锁点检记录",
    ),
    (
        "P4",
        "对照组与处理组同步执行",
        "严格在核准有限参数域内同步运行空白/阴性对照、阳性基准对照、条件梯度组与目标处理组，记录实际达到参数。",
        "运行参数实测日志与异常标记",
    ),
    (
        "P5",
        "盲法表征测量与技术重复采集",
        "依据匿名编号按预定测试方法采集因变量原始读数，独立记录生物学/独立制备单元与技术重复数据。",
        "原始测量数据文件与质控截图",
    ),
    (
        "P6",
        "预设止损质控、解盲与复核归档",
        "先对照空白基线、阳性灵敏度与组内重复性门限执行 QC 判定，锁定剔除日志后再解盲核算效应量并归档。",
        "质控剔除日志、解盲核验表与最终复核报告",
    ),
)

RISK_TEMPLATES: tuple[tuple[str, str, str, str, str, str], ...] = (
    (
        "RK-1",
        "本底污染或交叉携带",
        "空白/阴性对照信号超过预设本底门限或较历史基线漂移超容差",
        "在进入下一批次前立即暂停运行，不得混入污染批次数据",
        "清洗/更换耗材与管路，重新加测空白组及 1 组阳性基准确认基线恢复后继续",
        "实验执行负责人",
    ),
    (
        "RK-2",
        "无有效响应或读数饱和",
        "阳性基准对照未达预期响应下限，或目标信号触及仪器检测上限/下限",
        "禁止对饱和截断或失灵数据求均值或外推拟合",
        "核查仪器增益/校准曲线并在验证量程内调整稀释比或积分时间，完整记录变更版本",
        "仪器表征工程师",
    ),
    (
        "RK-3",
        "组内重复性差或批次漂移",
        "独立重复单元组内 CV 超过案例约定阈值，或相邻预约窗口中心点漂移显著",
        "暂停效应显著性结论发布，隔离异常批次",
        "复查关键受控参数稳定性与温区/位置区组效应，经复核后在剩余预算内补测验证单元",
        "课题负责人与统计复核员",
    ),
    (
        "RK-4",
        "样品不足或机时窗口冲突",
        "可用样品数低于最低独立重复要求，或预计耗时超出预约窗口上限",
        "严禁静默删减对照组或擅自压缩独立重复数",
        "按区组拆分为两阶段执行、裁剪次要探索点，或提交增补机时/预算变更申请",
        "设施排期管理员与项目负责人",
    ),
    (
        "RK-5",
        "参数触及硬件/材料/安全红线或互斥禁区",
        "任一设定值越出 [min, max]、步长网格、三类上限或触发互斥组合规则",
        "硬阻断该参数组合，禁止进入实体执行环节",
        "回退至已核验可行域内的邻近网格点，并由课题负责人与设备管理员双签确认修订版",
        "实验室安全员与设备管理员",
    ),
)
