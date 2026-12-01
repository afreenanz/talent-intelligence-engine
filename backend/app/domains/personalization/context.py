"""Build a candidate's PersonalizationContext. One builder shared by the search API and the
agent, so both apply the same preferences (the agent used to skip `skills_to_use`)."""

import uuid

from sqlalchemy.orm import Session

from app.domains.personalization.adjust import PersonalizationContext
from app.domains.preferences.service import effective_preferences
from app.domains.skills.repository import lookup_skills


def personalization_for(session: Session, candidate_id: uuid.UUID) -> PersonalizationContext:
    effective = effective_preferences(session, candidate_id)
    skills_pref = effective.get("skills_to_use")
    names = list(skills_pref.memory_value.get("skills", [])) if skills_pref else []
    resolved = lookup_skills(session, names) if names else {}
    # {lowercased skill name the user typed: skill_id}, for skills that exist in the vocabulary
    ids = {
        name.lower(): hit[0]
        for name in names
        if (hit := resolved.get(name.lower())) is not None and hit[0] is not None
    }
    return PersonalizationContext.from_preferences(effective, ids)
