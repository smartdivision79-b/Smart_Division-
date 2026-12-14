"""Export all SQLModel table classes for Alembic metadata discovery."""

from app.models.ai import AiAction, AiConversation, AiMessage
from app.models.audit import AuditEvent
from app.models.collaboration import Approval, ChangeRequest, Comment, LayoutMetric, Revision, Vote
from app.models.document import Document
from app.models.expansion import BuildingConcept, CostEstimate, TerrainDataset
from app.models.layout import (
    Layout,
    LayoutValidation,
    Plot,
    PlotGeometryVersion,
    Road,
    SharedArea,
)
from app.models.owner import Owner, OwnerPreference
from app.models.parcel import (
    Parcel,
    ParcelAttachment,
    ParcelGeometryVersion,
    ParcelRegistration,
    SurveyDocument,
    SurveyVerificationRecord,
)
from app.models.project import LayoutConstraint, Project, ProjectMember
from app.models.rules import ExtractedRule, RuleSource
from app.models.user import Organization, OrganizationMember, User

__all__ = [
    "AiAction",
    "AiConversation",
    "AiMessage",
    "Approval",
    "AuditEvent",
    "BuildingConcept",
    "ChangeRequest",
    "Comment",
    "CostEstimate",
    "Document",
    "ExtractedRule",
    "Layout",
    "LayoutConstraint",
    "LayoutMetric",
    "LayoutValidation",
    "Organization",
    "OrganizationMember",
    "Owner",
    "OwnerPreference",
    "Parcel",
    "ParcelAttachment",
    "ParcelGeometryVersion",
    "ParcelRegistration",
    "Plot",
    "PlotGeometryVersion",
    "Project",
    "ProjectMember",
    "Revision",
    "Road",
    "RuleSource",
    "SharedArea",
    "SurveyDocument",
    "SurveyVerificationRecord",
    "TerrainDataset",
    "User",
    "Vote",
]
