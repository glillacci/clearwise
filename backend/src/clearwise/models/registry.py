"""Model registry: resolves a model name and version to a ``DemandModel``.

TODO(model): ADR-0008 replaces precomputed models with per-product Gamma-Poisson posteriors
(state versioned in Postgres, cached in Redis; ADR-0011). No model registry is planned; MLflow
may return only if offline-trained priors are added for large retailers. Keep this function as
the single entry point so the rest of the code doesn't care where models come from.
"""

from clearwise.domain.demand import DemandModel
from clearwise.models.reference import ReferenceDemandModel


def load_model(name: str, version: str) -> DemandModel:
    if name == "reference":
        return ReferenceDemandModel(version=version)
    raise LookupError(f"Unknown demand model {name!r}")
