"""Read-only access to crawled real notices (private_data/notices.db)."""

from .repo import REAL_PREFIX, NoticeStore, RealNotice

__all__ = ["NoticeStore", "RealNotice", "REAL_PREFIX"]
