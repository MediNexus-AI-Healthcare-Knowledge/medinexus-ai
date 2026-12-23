from pydantic import BaseModel, Field

from .roles import Role


class Principal(BaseModel):
    id: str
    name: str
    email: str | None = None
    roles: list[Role]
    token: str = Field(exclude=True, repr=False)

    def has_any(self, *roles: Role) -> bool:
        return any(role in self.roles for role in roles)
