from enum import StrEnum


class Role(StrEnum):
    """Values match the app roles to define on the Entra ID app registration."""

    CLINICIAN = "clinician"
    RESEARCHER = "researcher"
    CLAIMS_STAFF = "claims_staff"
    AUTH_COORDINATOR = "auth_coordinator"
    KNOWLEDGE_MANAGER = "knowledge_manager"
    REVIEWER_ADMIN = "reviewer_admin"
    SERVICE = "service"


ALL_USER_ROLES = [role for role in Role if role is not Role.SERVICE]
