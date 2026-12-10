"""Add accounts and projects; rename video tables; support imports by link.

Earlier videos had no owner and were visible to everyone. They cannot be assigned
to a user, so the migration queues their files for deletion and removes them.

Revision ID: a7c3e91d4b20
Revises: 325c110ed20f
"""

import sqlalchemy as sa
from alembic import op

revision = "a7c3e91d4b20"
down_revision = "325c110ed20f"
branch_labels = None
depends_on = None

RENAMED_CONSTRAINTS = {
    "videos": [
        ("pk_video_projects", "pk_videos"),
        ("uq_video_projects_storage_key", "uq_videos_storage_key"),
        ("ck_video_projects_duration", "ck_videos_duration"),
        ("ck_video_projects_file_size", "ck_videos_file_size"),
        ("ck_video_projects_media_metadata", "ck_videos_media_metadata"),
        ("ck_video_projects_title", "ck_videos_title"),
    ],
    "highlights": [
        ("fk_highlights_project_id_video_projects", "fk_highlights_video_id_videos"),
        ("uq_highlights_id_project_id", "uq_highlights_id_video_id"),
    ],
    "transcript_segments": [
        (
            "fk_transcript_segments_project_id_video_projects",
            "fk_transcript_segments_video_id_videos",
        ),
    ],
    "generated_clips": [
        ("fk_generated_clips_project_id_video_projects", "fk_generated_clips_video_id_videos"),
    ],
}
RENAMED_INDEXES = [
    ("ix_video_projects_status", "ix_videos_status"),
    ("ix_video_projects_processing_queue", "ix_videos_processing_queue"),
    ("ix_highlights_project_score", "ix_highlights_video_score"),
    ("ix_transcript_segments_project_start", "ix_transcript_segments_video_start"),
    ("ix_generated_clips_project_id", "ix_generated_clips_video_id"),
]
STATUSES = (
    "status IN ('created','importing','import_failed','uploaded','processing',"
    "'completed','no_highlights','failed')"
)


def upgrade() -> None:
    # Anonymous public uploads: keep their objects on the durable deletion queue.
    op.execute(
        """
        INSERT INTO storage_deletions (storage_key)
        SELECT storage_key FROM video_projects WHERE storage_key IS NOT NULL
        UNION
        SELECT 'projects/' || project_id || '/clips/clip-' || id || '.mp4' FROM generated_clips
        UNION
        SELECT storage_key FROM generated_clips WHERE storage_key IS NOT NULL
        ON CONFLICT (storage_key) DO NOTHING
        """
    )
    op.execute("DELETE FROM video_projects")

    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("username", sa.String(32), nullable=False),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("username ~ '^[A-Za-z0-9_.-]{3,32}$'", name=op.f("ck_users_username")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_users")),
    )
    op.create_index("uq_users_username_lower", "users", [sa.text("lower(username)")], unique=True)
    op.create_table(
        "user_sessions",
        sa.Column("token_hash", sa.String(64), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_user_sessions_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("token_hash", name=op.f("pk_user_sessions")),
    )
    op.create_index("ix_user_sessions_user_id", "user_sessions", ["user_id"])
    op.create_index("ix_user_sessions_expires_at", "user_sessions", ["expires_at"])
    op.create_table(
        "projects",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("length(trim(title)) BETWEEN 1 AND 200", name=op.f("ck_projects_title")),
        sa.ForeignKeyConstraint(
            ["owner_id"], ["users.id"], name=op.f("fk_projects_owner_id_users"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_projects")),
    )
    op.create_index("ix_projects_owner_created", "projects", ["owner_id", "created_at", "id"])

    op.rename_table("video_projects", "videos")
    for table in ("highlights", "transcript_segments", "generated_clips"):
        op.alter_column(table, "project_id", new_column_name=op.f("video_id"))
    for table, names in RENAMED_CONSTRAINTS.items():
        for old, new in names:
            op.execute(f"ALTER TABLE {table} RENAME CONSTRAINT {old} TO {new}")
    for old, new in RENAMED_INDEXES:
        op.execute(f"ALTER INDEX {old} RENAME TO {new}")
    op.drop_index("ix_video_projects_created_at_id", table_name=op.f("videos"))

    op.add_column("videos", sa.Column("project_id", sa.Uuid(), nullable=False))
    op.add_column("videos", sa.Column("source_url", sa.String(2048)))
    op.create_foreign_key(
        op.f("fk_videos_project_id_projects"),
        "videos",
        "projects",
        ["project_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_index("ix_videos_project_created", "videos", ["project_id", "created_at", "id"])
    op.create_index(
        "ix_videos_import_queue",
        "videos",
        ["updated_at", "id"],
        postgresql_where=sa.text("status = 'importing'"),
    )
    op.drop_constraint(op.f("ck_video_projects_status"), "videos", type_="check")
    op.create_check_constraint(op.f("ck_videos_status"), "videos", STATUSES)
    op.drop_constraint(op.f("ck_video_projects_status_media"), "videos", type_="check")
    op.create_check_constraint(
        op.f("ck_videos_status_media"),
        "videos",
        "status IN ('created','importing','import_failed') OR storage_key IS NOT NULL",
    )
    op.create_check_constraint(
        op.f("ck_videos_import_source"),
        "videos",
        "status NOT IN ('importing','import_failed') OR source_url IS NOT NULL",
    )
    op.drop_constraint(op.f("ck_video_projects_processing_stage"), "videos", type_="check")
    op.create_check_constraint(
        op.f("ck_videos_processing_stage"),
        "videos",
        "stage IS NULL OR stage IN ('downloading','extracting_audio','transcribing','analyzing')",
    )


def downgrade() -> None:
    # Owned videos cannot become anonymous again; downgrade removes them like upgrade did.
    op.execute(
        """
        INSERT INTO storage_deletions (storage_key)
        SELECT storage_key FROM videos WHERE storage_key IS NOT NULL
        UNION
        SELECT 'videos/' || video_id || '/clips/clip-' || id || '.mp4' FROM generated_clips
        UNION
        SELECT storage_key FROM generated_clips WHERE storage_key IS NOT NULL
        ON CONFLICT (storage_key) DO NOTHING
        """
    )
    op.execute("DELETE FROM videos")
    op.drop_constraint(op.f("ck_videos_processing_stage"), "videos", type_="check")
    op.create_check_constraint(
        op.f("ck_video_projects_processing_stage"),
        "videos",
        "stage IS NULL OR stage IN ('extracting_audio','transcribing','analyzing')",
    )
    op.drop_constraint(op.f("ck_videos_import_source"), "videos", type_="check")
    op.drop_constraint(op.f("ck_videos_status_media"), "videos", type_="check")
    op.create_check_constraint(
        op.f("ck_video_projects_status_media"),
        "videos",
        "status = 'created' OR storage_key IS NOT NULL",
    )
    op.drop_constraint(op.f("ck_videos_status"), "videos", type_="check")
    op.create_check_constraint(
        op.f("ck_video_projects_status"),
        "videos",
        "status IN ('created','uploaded','processing','completed','no_highlights','failed')",
    )
    op.drop_index("ix_videos_import_queue", table_name=op.f("videos"))
    op.drop_index("ix_videos_project_created", table_name=op.f("videos"))
    op.drop_constraint(op.f("fk_videos_project_id_projects"), "videos", type_="foreignkey")
    op.drop_column("videos", "source_url")
    op.drop_column("videos", "project_id")
    op.create_index("ix_video_projects_created_at_id", "videos", ["created_at", "id"])
    for old, new in RENAMED_INDEXES:
        op.execute(f"ALTER INDEX {new} RENAME TO {old}")
    for table, names in RENAMED_CONSTRAINTS.items():
        for old, new in names:
            op.execute(f"ALTER TABLE {table} RENAME CONSTRAINT {new} TO {old}")
    for table in ("highlights", "transcript_segments", "generated_clips"):
        op.alter_column(table, "video_id", new_column_name=op.f("project_id"))
    op.rename_table("videos", "video_projects")
    op.drop_table("projects")
    op.drop_table("user_sessions")
    op.drop_table("users")
