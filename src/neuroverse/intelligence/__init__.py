"""M4 & M14 dependency, call-chain, complexity, hotspot, boundary, and impact intelligence."""

from neuroverse.intelligence.boundaries import analyze_boundaries
from neuroverse.intelligence.call_chains import analyze_call_chain
from neuroverse.intelligence.complexity import analyze_complexity
from neuroverse.intelligence.dead_code import detect_dead_code
from neuroverse.intelligence.dependencies import (
    analyze_dependencies,
    detect_circular_dependencies,
    detect_strongly_connected_components,
)
from neuroverse.intelligence.features import discover_features
from neuroverse.intelligence.hotspots import compute_hotspots
from neuroverse.intelligence.impact import analyze_impact

__all__ = [
    "analyze_boundaries",
    "analyze_call_chain",
    "analyze_complexity",
    "analyze_dependencies",
    "analyze_impact",
    "compute_hotspots",
    "detect_circular_dependencies",
    "detect_dead_code",
    "detect_strongly_connected_components",
    "discover_features",
]
