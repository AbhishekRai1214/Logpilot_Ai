# Repository package for LogPilot AI database access layer.
#
# Beginner note — What is a "repository"?
# ─────────────────────────────────────────
# A repository is a design pattern that puts all database queries in
# one place, separate from your business logic and API routes.
#
# Instead of writing raw SQL or SQLAlchemy queries scattered throughout
# your route handlers, you call functions like:
#
#     project = await projects.get_by_id(db, project_id)
#     scan = await scans.create(db, scan_data)
#
# This makes it easy to:
# - Test business logic without a real database
# - Change the database query in one place if the schema changes
# - Read and understand what database operations the app performs
