"""Optional: let Claude answer the fields the rule-based filler couldn't.

Off unless profile.yaml has llm.enabled: true. Needs Anthropic credentials
(`ant auth login`, or ANTHROPIC_API_KEY). Costs a few cents per application.
Claude only proposes values; the form engine types them in, and nothing is submitted.
"""
from __future__ import annotations

import json
import logging

from pydantic import BaseModel

log = logging.getLogger(__name__)

SYSTEM = """You fill in internship application forms for the applicant described in PROFILE.
For each field in FIELDS, give the value to enter. Rules:
- Use only facts from PROFILE. Never invent employers, dates, numbers or credentials.
- For fields with options, the value must be one of the options, copied exactly.
- For short free-text questions (e.g. "Why are you interested?"), write 2-4 sincere, specific sentences
  using PROFILE and the JOB details. Plain text, no greetings or sign-offs.
- If PROFILE doesn't tell you the answer and it isn't a free-text question, leave the value empty."""


class FieldAnswer(BaseModel):
    id: str
    value: str


class FormAnswers(BaseModel):
    answers: list[FieldAnswer]


def answer_fields(fields: list[dict], profile: dict, job: dict) -> dict[str, str]:
    """Return {field id: value} for the given unfilled fields."""
    import anthropic

    llm_cfg = profile.get("llm") or {}
    slim_profile = {k: v for k, v in profile.items() if k != "llm"}
    payload = [
        {"id": f.get("id") or ",".join(f.get("ids", [])), "kind": f["kind"], "label": f.get("label", ""),
         **({"options": f["options"]} if f.get("options") else {})}
        for f in fields
    ]
    prompt = (
        f"PROFILE:\n{json.dumps(slim_profile, indent=1)}\n\n"
        f"JOB:\n{json.dumps({k: job.get(k) for k in ('title', 'company', 'location')})}\n"
        f"{(job.get('description') or '')[:6000]}\n\n"
        f"FIELDS:\n{json.dumps(payload, indent=1)}"
    )
    client = anthropic.Anthropic()
    try:
        resp = client.beta.messages.parse(
            model=llm_cfg.get("model", "claude-opus-5-5"),
            max_tokens=16000,
            output_config={"effort": "low"},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            system=SYSTEM,
            messages=[{"role": "user", "content": prompt}],
            output_format=FormAnswers,
        )
    except anthropic.AuthenticationError:
        log.warning("LLM filler: no Anthropic credentials (run `ant auth login` or set ANTHROPIC_API_KEY)")
        return {}
    except anthropic.APIStatusError as e:
        log.warning("LLM filler: API error %s: %s", e.status_code, e.message)
        return {}
    except anthropic.APIConnectionError:
        log.warning("LLM filler: network error")
        return {}
    if resp.stop_reason == "refusal" or resp.parsed_output is None:
        return {}
    return {a.id: a.value for a in resp.parsed_output.answers if a.value.strip()}
