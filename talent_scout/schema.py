import operator
from typing import Annotated, Literal, TypedDict
from pydantic import BaseModel, Field, field_validator

class Clarity(BaseModel):
    clear: bool
    role: str
    location: str
    country: str = Field(description="ISO-2 code, lowercase")
    questions: list[str] = Field(default_factory=list, max_length=3)

    @field_validator("country")
    @classmethod
    def iso2(cls, v):
        v = v.strip().lower()
        return {"uk": "gb", "usa": "us", "ind": "in"}.get(v, v)

class Plan(BaseModel):
    titles: list[str] = Field(min_length=1, max_length=5)
    where: str = Field(description="city or state; empty for whole country")
    days: int = 30
    target: int = 100

class Posting(BaseModel):
    id: str
    relevant: bool
    skills: list[str]

class Batch(BaseModel):
    items: list[Posting]

class Prose(BaseModel):
    summary: str = Field(description="2-3 sentences")
    title: str = Field(description="job title to advertise, such as Data Analyst")
    outlook: Literal["Favourable", "Competitive", "Hard to fill"]
    reason: str

class Insight(BaseModel):
    finding: str
    confidence: Literal["High", "Medium", "Low"]
    postings: int
    evidence_ids: list[str]

class SalaryBand(BaseModel):
    currency: str
    period: str
    p25: int
    median: int
    p75: int

class Recommendations(BaseModel):
    job_title: str
    salary_band: SalaryBand | None
    lead_skills: list[str]

class Outlook(BaseModel):
    rating: Literal["Favourable", "Competitive", "Hard to fill"]
    reason: str

class RunNotes(BaseModel):
    questions_and_answers: list[dict]
    postings_analysed: int
    search_plan: dict = Field(default_factory=dict, description="final titles, place, country and days searched")
    assumptions: list[str]

class Source(BaseModel):
    id: str
    title: str
    company: str
    created: str
    url: str

class Brief(BaseModel):
    summary: str
    insights: list[Insight]
    recommendations: Recommendations
    hiring_outlook: Outlook
    run_notes: RunNotes
    sources: list[Source] = Field(default_factory=list, description="every posting used, so each evidence id resolves")

class State(TypedDict, total=False):
    request: dict        # role, location, seniority, mode, currency
    user_id: str         # key for long-term memory
    clarity: dict        # latest clarity check
    qa: list             # questions asked and answers
    plan: dict           # approved search plan
    postings: list       # cleaned, unique postings
    open_count: int      # largest match count Adzuna reported for one search
    open_query: dict     # the search that produced open_count
    attempts: int        # broadenings used (max 2)
    results: Annotated[list, operator.add]  # parallel batch outputs
    stats: dict          # numbers computed in Python
    notes: Annotated[list, operator.add]    # assumptions and failures
    brief: dict
    markdown: str
