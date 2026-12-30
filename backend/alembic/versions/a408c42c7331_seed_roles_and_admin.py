"""seed roles and admin

Revision ID: a408c42c7331
Revises: 705294421b35
Create Date: 2026-12-29 18:53:36.799382

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a408c42c7331'
down_revision: Union[str, None] = '705294421b35'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


from src.shared.config import settings
from src.shared.security import hash_password

def upgrade() -> None:
    op.execute("""
        INSERT INTO roles (name, description) VALUES
            ('student','Student user'),
            ('operator','Department operator'),
            ('admin','System administrator')
        ON CONFLICT (name) DO NOTHING
    """)
    op.execute(sa.text("""
        INSERT INTO users (username, email, password_hash, full_name, role_id, is_active)
        SELECT 'admin', 'admin@university.local', :pw, 'System Administrator', r.id, true
        FROM roles r WHERE r.name = 'admin'
        ON CONFLICT (username) DO NOTHING
    """).bindparams(pw=hash_password(settings.seed_admin_password)))

def downgrade() -> None:
    op.execute("DELETE FROM users WHERE username = 'admin'")
    op.execute("DELETE FROM roles WHERE name IN ('student','operator','admin')")