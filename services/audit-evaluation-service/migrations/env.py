from app.config import Settings
from app.models import SCHEMA, Base
from medinexus_shared.utilities.migrations import run

run(Base.metadata, SCHEMA, Settings().database_url.get_secret_value())
