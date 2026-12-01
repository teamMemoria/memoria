"""PostgreSQL advisory lock keys, kept out of the business rules.

Knowledge imports, reviews and conflict checks for one organization take
IMPORT_LOCK in turn, so none of them sees the others half done.
"""

IMPORT_LOCK = 7901
