"""Fixed demo thresholds. No request, environment or CLI overrides."""
from dataclasses import asdict, dataclass

POLICY_VERSION = "dgnl-fixed-bloom-v1"
FRAMEWORK = "bloom-cognitive-subset-1-5-project-v1"
LABELS = ("Nhớ", "Hiểu", "Vận dụng", "Phân tích", "Đánh giá")


@dataclass(frozen=True)
class BloomPolicy:
    minIndependentTasks: int = 5
    minMeasurementRuns: int = 2
    minCorrectRate: float = 0.8


@dataclass(frozen=True)
class Policy:
    maxIndependentUnits: int = 40
    minIndependentUnitsForDisplay: int = 5
    minMeasurementRunsForDisplay: int = 2
    bloomSummary: BloomPolicy = BloomPolicy()
    mixTolerance: float = 0.2
    adviceGapThreshold: float = 0.15
    maxRecentExamReports: int = 10


POLICY = Policy()
MAX_RESPONSES = 5000
MAX_QUESTIONS = 2500
MAX_ACTIVITIES = 1000
MAX_INPUT_BYTES = 2 * 1024 * 1024


def policy_dict() -> dict:
    return asdict(POLICY)
