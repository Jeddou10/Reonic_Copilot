"""Optional local NLI adapter. No model is downloaded or loaded unless requested.

The classifier only recommends support/contradiction/review; the graph and
deterministic Fact Store retain the authority to decide whether to fill a field.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass

from .graph_verifier import Verdict

# Use unambiguous statements about the current property or the customer's wish.
# Unsupported topics deliberately abstain rather than invent a hypothesis.
BOOL_HYPOTHESES = {
    "solar_thermal.present": ("There is a solar thermal system at the visited property.",
                              "There is no solar thermal system at the visited property."),
    "pv_existing.present": ("The visited property already has a photovoltaic system.",
                            "The visited property does not have a photovoltaic system."),
    "customer.wants_heat_pump": ("The homeowner wants a heat pump for this project.",
                                 "The homeowner does not want a heat pump for this project."),
    "customer.wants_pv": ("The homeowner wants photovoltaics for this project.",
                          "The homeowner does not want photovoltaics for this project."),
    "property.listed_building": ("The visited building is heritage protected.",
                                 "The visited building is not heritage protected."),
    "scb.cover_closed": ("The service connection box cover is closed.",
                         "The service connection box cover is open."),
    "wallbox_existing.present": ("A wallbox is installed at the visited property.",
                                  "No wallbox is installed at the visited property."),
}
ENUM_HYPOTHESES = {
    "heating.type": "The existing heating system at the visited property is {value}.",
    "roof.tile_type": "The main roof has {value} roofing.",
    "hot_water.system": "The current domestic hot water system is {value}.",
}


def hypothesis(fact: dict) -> str | None:
    # Main-entity templates cannot safely identify a second meter, roof or boiler.
    if not fact.get("entity", "").endswith(":main"):
        return None
    topic, value = fact["topic"], fact.get("value")
    if topic in BOOL_HYPOTHESES and isinstance(value, bool):
        return BOOL_HYPOTHESES[topic][0 if value else 1]
    if topic in ENUM_HYPOTHESES and isinstance(value, str) and value != "other":
        return ENUM_HYPOTHESES[topic].format(value=value.replace("_", " "))
    return None


@dataclass
class NLIJudge:
    predict: Callable[[str, str], Mapping[str, float]]
    threshold: float = 0.90
    margin: float = 0.20

    def __post_init__(self):
        if not 0.5 <= self.threshold <= 1 or not 0 <= self.margin <= 1:
            raise ValueError("Invalid NLI routing thresholds.")

    def __call__(self, premise: str, fact: dict) -> Verdict:
        h = hypothesis(fact)
        if not h:
            return "unknown"
        scores = {str(k).lower(): float(v) for k, v in self.predict(premise, h).items()}
        required = {"entailment", "contradiction", "neutral"}
        if not required <= scores.keys() or any(not 0 <= scores[k] <= 1 for k in required):
            return "unknown"
        first, second, _ = sorted(required, key=lambda k: (-scores[k], k))
        if scores[first] < self.threshold or scores[first] - scores[second] < self.margin:
            return "unknown"
        return {"entailment": "supported", "contradiction": "contradicted", "neutral": "unknown"}[first]

    @classmethod
    def from_local_model(cls, model_path: str, **kwargs) -> NLIJudge:
        """Load a user-provided 3-label NLI checkpoint; optional torch/transformers.

        No download, no remote code, CPU inference. Do not silently truncate
        evidence: a missing negation could reverse the classification.
        """
        import torch
        from transformers import AutoModelForSequenceClassification, AutoTokenizer

        tokenizer = AutoTokenizer.from_pretrained(model_path, local_files_only=True, trust_remote_code=False)
        model = AutoModelForSequenceClassification.from_pretrained(
            model_path, local_files_only=True, trust_remote_code=False
        ).eval()
        labels = {int(i): str(label).lower() for i, label in model.config.id2label.items()}
        if set(labels.values()) != {"entailment", "contradiction", "neutral"} or len(labels) != 3:
            raise ValueError("Checkpoint must expose explicit entailment/contradiction/neutral labels.")
        max_tokens = min(512, int(getattr(model.config, "max_position_embeddings", 512)))

        def predict(premise: str, h: str) -> Mapping[str, float]:
            inputs = tokenizer(premise, h, return_tensors="pt", truncation=False)
            if inputs["input_ids"].shape[-1] > max_tokens:
                return {"entailment": 0.0, "contradiction": 0.0, "neutral": 1.0}
            with torch.inference_mode():
                probs = model(**inputs).logits.softmax(dim=-1)[0].tolist()
            return {labels[i]: p for i, p in enumerate(probs)}

        return cls(predict, **kwargs)
