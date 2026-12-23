"""Optional skeletal authoring helpers. Requires the SDK's motion dependencies."""
from .pose import Mount, Pose, Rig, View, frame, sweep_residual
from .author import Clip
from .review import capture, movies, intersections

__all__ = ["Clip", "Mount", "Rig", "Pose", "View", "frame", "capture", "movies", "intersections", "sweep_residual"]
