"""Supabase: bật RLS cho mọi bảng và thu quyền của role anon/authenticated

Backend là bên duy nhất được đọc ghi DB (kết nối bằng chủ sở hữu bảng, nên RLS không chặn
nó). Trên Supabase, role `anon`/`authenticated` dùng cho REST API công khai; khoá `anon` không
phải bí mật. Kiểm tra DB production ngày 2026-11-28 thấy:

- Các bảng cũ đã bật RLS và không cho anon/authenticated đọc ghi, nhưng vẫn còn quyền
  TRUNCATE, REFERENCES, TRIGGER.
- Quyền mặc định của schema public vẫn cấp các quyền đó cho bảng tạo sau, nên bảng mới
  (memberships ở 0009) không có RLS.

Migration này bật RLS cho mọi bảng ở schema public và thu hồi mọi quyền của anon/authenticated
trên bảng, sequence, hàm hiện có và tạo sau (do role đang chạy migration tạo). Không tạo
policy: không ai ngoài backend được truy cập. Trên Postgres không có các role này (máy dev,
DB test) thì bỏ qua phần thu quyền; bật RLS không ảnh hưởng vì backend là chủ sở hữu bảng.

Downgrade không làm gì: cấp lại quyền hay tắt RLS chỉ mở lại lỗ hổng, và schema của các
bản trước không phụ thuộc vào hai điều này.

Revision ID: 0010_lock_public_roles
Revises: 0009_workspace_memberships
Create Date: 2026-11-28
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0010_lock_public_roles"
down_revision: str | None = "0009_workspace_memberships"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("""
        DO $$
        DECLARE
            t record;
            r text;
        BEGIN
            FOR t IN SELECT c.relname FROM pg_class c
                     JOIN pg_namespace n ON n.oid = c.relnamespace
                     WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p')
            LOOP
                EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY', t.relname);
            END LOOP;

            FOREACH r IN ARRAY ARRAY['anon', 'authenticated'] LOOP
                IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
                    EXECUTE format('REVOKE ALL ON ALL TABLES IN SCHEMA public FROM %I', r);
                    EXECUTE format('REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM %I', r);
                    EXECUTE format('REVOKE ALL ON ALL FUNCTIONS IN SCHEMA public FROM %I', r);
                    EXECUTE format('ALTER DEFAULT PRIVILEGES IN SCHEMA public '
                                   'REVOKE ALL ON TABLES FROM %I', r);
                    EXECUTE format('ALTER DEFAULT PRIVILEGES IN SCHEMA public '
                                   'REVOKE ALL ON SEQUENCES FROM %I', r);
                    EXECUTE format('ALTER DEFAULT PRIVILEGES IN SCHEMA public '
                                   'REVOKE ALL ON FUNCTIONS FROM %I', r);
                END IF;
            END LOOP;
        END
        $$;
    """)


def downgrade() -> None:
    # Cố ý không cấp lại quyền cho anon/authenticated và không tắt RLS: xem docstring.
    pass
