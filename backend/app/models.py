"""Database models. Tables are created from these on startup (no migrations in a POC).

Add models here; main.py imports this module before create_all so they are always picked up.
"""

# from sqlalchemy import String
# from sqlalchemy.orm import Mapped, mapped_column
#
# from app.db import Base
#
#
# class Example(Base):
#     __tablename__ = "examples"
#
#     id: Mapped[int] = mapped_column(primary_key=True)
#     name: Mapped[str] = mapped_column(String(200))
