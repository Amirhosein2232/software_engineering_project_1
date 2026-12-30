"""Import all ORM model modules so relationship strings resolve.

Import this ONCE at app startup, before any DB usage.
"""
from src.modules.auth import models as _auth_models          # noqa: F401
from src.modules.catalog import models as _catalog_models    # noqa: F401
from src.modules.tickets import models as _tickets_models    # noqa: F401