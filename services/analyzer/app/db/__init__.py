# Database package for LogPilot AI analyzer service.
# 
# Architecture overview for beginners:
# ─────────────────────────────────────
# SQLAlchemy is the ORM (Object-Relational Mapper). An ORM lets you work with
# database tables as if they were Python classes. Instead of writing SQL like:
#
#     SELECT * FROM scans WHERE project_id = 'abc123';
#
# You write Python like:
#
#     session.query(ScanRow).filter(ScanRow.project_id == 'abc123').all()
#
# Alembic is the migration manager — it tracks schema changes in versioned files
# so your database can evolve safely without losing data.
#
# aiosqlite is the async SQLite driver — it lets FastAPI read/write the database
# without blocking the web server. Perfect for local development with zero setup.
