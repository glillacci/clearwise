"""Model registry: resolves a model name and version to a ``DemandModel``.

TODO(model): load versioned models from an MLflow model registry. Keep this function as the
single entry point so the rest of the code doesn't care where models come from.
"""

from clearwise.domain.demand import DemandModel
from clearwise.models.reference import ReferenceDemandModel


def load_model(name: str, version: str) -> DemandModel:
    if name == "reference":
        return ReferenceDemandModel(version=version)
    raise LookupError(f"Unknown demand model {name!r}")
