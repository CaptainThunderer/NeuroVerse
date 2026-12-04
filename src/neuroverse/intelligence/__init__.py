"""M4 dependency, feature, and change-impact intelligence."""

from neuroverse.intelligence.dependencies import analyze_dependencies
from neuroverse.intelligence.features import discover_features
from neuroverse.intelligence.impact import analyze_impact

__all__ = ["analyze_dependencies", "analyze_impact", "discover_features"]
