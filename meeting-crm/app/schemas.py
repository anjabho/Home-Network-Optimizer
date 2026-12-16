"""Shapes Claude must return when it analyses a call (validated with Pydantic)."""

from typing import List, Literal

from pydantic import BaseModel, Field

Stage = Literal["New", "Scoping", "Proposal", "Negotiation", "Won", "Lost"]


class Person(BaseModel):
    name: str
    company: str = Field(description="Company the person belongs to; use 'Me' for the user's own side")
    role: str = Field(description="Job title or role in the deal, or '' if unknown")


class Score(BaseModel):
    overall: int = Field(description="0-100 overall quality of the call from the seller's side")
    discovery: int = Field(description="0-100: did the user uncover needs, pains, budget, timeline?")
    next_steps: int = Field(description="0-100: did the call end with a clear, dated next step?")
    pricing: int = Field(description="0-100: was pricing/value handled with confidence?")
    rapport: int = Field(description="0-100: listening, tone, relationship")
    went_well: List[str] = Field(description="1-3 short bullets")
    improve: List[str] = Field(description="1-3 short, specific coaching bullets")


class Promise(BaseModel):
    owner: Literal["me", "them"] = Field(
        description="'me' if the user (seller) committed to it, 'them' if the client/partner did"
    )
    person: str = Field(description="Name of who made the promise")
    text: str = Field(description="The commitment, phrased as an action")
    due: str = Field(description="Due date as YYYY-MM-DD if stated or clearly implied, else ''")


class Email(BaseModel):
    to: str = Field(description="Recipient name(s)")
    subject: str
    body: str = Field(description="Plain-text email, warm and concise, recapping decisions and promises")


class DealUpdate(BaseModel):
    title: str = Field(description="Short deal name, e.g. 'Khan Furniture - website revamp'")
    stage: Stage = Field(description="Pipeline stage after this call")
    value: str = Field(description="Deal value if mentioned, e.g. '₹4.5L' or '$12k', else ''")
    next_step: str
    client_said_yes: bool = Field(description="True if the client explicitly agreed to move forward")


class CallAnalysis(BaseModel):
    summary: str = Field(description="3-5 sentence summary of the call")
    company: str = Field(description="The main external company on the call")
    company_type: Literal["client", "partner", "prospect"]
    people: List[Person]
    score: Score
    promises: List[Promise]
    follow_up: Email
    deal: DealUpdate
    prep_next_call: List[str] = Field(
        description="3-6 bullets to prepare for the next call: open questions, risks, things to bring"
    )
