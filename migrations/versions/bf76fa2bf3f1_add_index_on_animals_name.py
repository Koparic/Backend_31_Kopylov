"""add index on animals.name

Revision ID: bf76fa2bf3f1
Revises: a194ae290650
Create Date: 2026-12-04 18:27:40.372798

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'bf76fa2bf3f1'
down_revision: Union[str, Sequence[str], None] = 'a194ae290650'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_index("ix_animals_name", "animals", ["name"])


def downgrade() -> None:
    op.drop_index("ix_animals_name", table_name="animals")

