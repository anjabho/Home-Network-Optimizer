"""The Claude-powered 'agents': call analysis and Ask Meeting CRM."""

import json
import os
from datetime import date

import anthropic

from .schemas import CallAnalysis

MODEL = os.environ.get("MEETING_CRM_MODEL", "claude-opus-5-5")
# Server-side fallback: if a request is declined by a safety classifier, the API
# re-runs it on a suitable model inside the same call.
BETAS = ["server-side-fallback-2026-07-01"]

ANALYST_SYSTEM = """You are the analyst inside Meeting CRM, a personal CRM for a \
salesperson / consultant / founder ("the user"). You receive the transcript or rough \
notes of one call and turn it into structured CRM data.

Rules:
- The user is the seller. Everyone else belongs to a client, prospect or partner company.
- Track promises in both directions: what the user committed to ("me") and what the \
other side committed to ("them"). Only include real commitments, not vague ideas.
- Resolve relative dates ("Friday", "next week") against the call date you are given.
- Score honestly; a mediocre call should score in the 50s-60s. Coaching must be specific \
to this call, not generic sales advice.
- The follow-up email is written by the user, in their voice, ready to send. Match the \
language and formality of the call (e.g. Hinglish stays casual).
- Pick the deal stage from the evidence. Use the previous stage you're given as context; \
move to Won only if the client clearly said yes to buying.
- Never invent names, numbers or prices that aren't supported by the transcript."""


class AIError(Exception):
    pass


def _client() -> anthropic.Anthropic:
    # Picks up ANTHROPIC_API_KEY, or the profile saved by `ant auth login`.
    return anthropic.Anthropic()


def _check(response) -> None:
    if response.stop_reason == "refusal":
        raise AIError("Claude declined to process this content.")
    if response.stop_reason == "max_tokens":
        raise AIError("The response was cut off (max_tokens). Try a shorter transcript.")


def _wrap_api_errors(fn):
    def inner(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except AIError:
            raise
        except TypeError as e:  # the SDK raises this when no credential is configured at all
            if "authentication" not in str(e).lower():
                raise
            raise AIError(
                "No Claude credentials found. Run `ant auth login` or set ANTHROPIC_API_KEY, "
                "then restart the server."
            ) from e
        except anthropic.AuthenticationError as e:
            raise AIError("Claude rejected the credentials. Check ANTHROPIC_API_KEY / `ant auth login`.") from e
        except anthropic.RateLimitError as e:
            raise AIError("Rate limited by the Claude API. Wait a moment and try again.") from e
        except anthropic.APIStatusError as e:
            raise AIError(f"Claude API error {e.status_code}: {e.message}") from e
        except anthropic.APIConnectionError as e:
            raise AIError("Could not reach the Claude API. Check your internet connection.") from e

    return inner


@_wrap_api_errors
def analyze_call(transcript: str, title: str, call_date: str, company_hint: str,
                 previous_stage: str | None, known_people: list[str]) -> CallAnalysis:
    context = {
        "call_title": title,
        "call_date": call_date or date.today().isoformat(),
        "company_hint": company_hint or "(not given)",
        "previous_deal_stage": previous_stage or "(no deal yet)",
        "people_already_in_crm": known_people[:200],
    }
    response = _client().beta.messages.parse(
        model=MODEL,
        max_tokens=16000,
        betas=BETAS,
        fallbacks="default",
        output_config={"effort": "medium"},
        system=ANALYST_SYSTEM,
        messages=[{
            "role": "user",
            "content": (
                f"<context>\n{json.dumps(context, ensure_ascii=False, indent=1)}\n</context>\n\n"
                f"<transcript>\n{transcript}\n</transcript>"
            ),
        }],
        output_format=CallAnalysis,
    )
    _check(response)
    if response.parsed_output is None:
        raise AIError("Claude returned no structured analysis.")
    return response.parsed_output


ASK_SYSTEM = """You are "Ask Meeting CRM", the assistant inside the user's personal \
meeting CRM. Answer using only the CRM data provided. Be brief and concrete: name people, \
companies, dates and amounts. When listing items use short bullets. If the data doesn't \
contain the answer, say so plainly. Today's date is {today}."""


@_wrap_api_errors
def ask(question: str, crm_snapshot: dict) -> str:
    response = _client().beta.messages.create(
        model=MODEL,
        max_tokens=8000,
        betas=BETAS,
        fallbacks="default",
        output_config={"effort": "low"},
        system=ASK_SYSTEM.format(today=date.today().isoformat()),
        messages=[{
            "role": "user",
            "content": (
                f"<crm_data>\n{json.dumps(crm_snapshot, ensure_ascii=False)}\n</crm_data>\n\n"
                f"Question: {question}"
            ),
        }],
    )
    _check(response)
    return "".join(b.text for b in response.content if b.type == "text").strip()
