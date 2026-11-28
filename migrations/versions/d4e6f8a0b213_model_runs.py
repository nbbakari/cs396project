"""Trained prediction models (Phase 2, week 4)

``model_runs`` records each trained model: target, features, the
chronological train/validation/test years, every candidate model's metrics,
the chosen model's parameters, the training ranges behind out-of-range
warnings, and the scikit-learn version. The fitted pipeline itself is a
joblib file at ``file_path``.

Revision ID: d4e6f8a0b213
Revises: c5f1a9d3e270
Create Date: 2026-11-22

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'd4e6f8a0b213'
down_revision = 'c5f1a9d3e270'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'model_runs',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('target', sa.String(length=40), nullable=False),
        sa.Column('best_model', sa.String(length=40), nullable=False),
        sa.Column('file_path', sa.String(length=500), nullable=False),
        sa.Column('train_years', sa.String(length=200), nullable=False),
        sa.Column('validation_year', sa.Integer(), nullable=False),
        sa.Column('test_year', sa.Integer(), nullable=False),
        sa.Column('rows_json', sa.Text(), nullable=False),
        sa.Column('features_json', sa.Text(), nullable=False),
        sa.Column('metrics_json', sa.Text(), nullable=False),
        sa.Column('params_json', sa.Text(), nullable=False),
        sa.Column('ranges_json', sa.Text(), nullable=False),
        sa.Column('filters_json', sa.Text(), nullable=False),
        sa.Column('library_version', sa.String(length=40), nullable=False),
    )


def downgrade():
    op.drop_table('model_runs')
