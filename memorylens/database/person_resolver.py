"""
MemoryLens Person Identity Resolution.

Resolves speaker names to ``Person`` records in the database using
normalized name matching and fuzzy similarity, preventing duplicates
when the same person appears under slightly different names.

Resolution chain::

    "Rahul Sharma"
        ↓  normalize("rahul sharma")
        ↓  exact match? → return Person
        ↓  partial match ("rahul" ∈ "rahul sharma")? → return Person
        ↓  fuzzy match (similarity ≥ 0.80)? → return Person
        ↓  no match → create new Person

Usage::

    from memorylens.database.person_resolver import PersonResolver

    resolver = PersonResolver(db_manager)
    person = resolver.resolve_person("Rahul")
    person = resolver.resolve_person("Rahul Sharma")  # same Person record
"""

from __future__ import annotations

import re
import unicodedata
from typing import Optional

from memorylens.database.db_manager import DatabaseManager
from memorylens.shared.logging import get_logger

logger = get_logger("database.person_resolver")


# ─────────────────────────────────────────────────────────────────
# Name normalization
# ─────────────────────────────────────────────────────────────────

def normalize_name(name: str) -> str:
    """
    Normalize a name for comparison.

    - Strip whitespace
    - Lowercase
    - Remove accents (é → e)
    - Collapse multiple spaces
    - Remove titles (Mr., Dr., etc.)

    Args:
        name: Raw name string.

    Returns:
        Normalized name.
    """
    # Strip and lowercase
    n = name.strip().lower()

    # Remove Unicode accents
    n = unicodedata.normalize("NFKD", n)
    n = "".join(c for c in n if not unicodedata.combining(c))

    # Remove common titles
    n = re.sub(r"\b(mr|mrs|ms|dr|prof|sir|madam)\.?\s*", "", n)

    # Collapse whitespace
    n = re.sub(r"\s+", " ", n).strip()

    return n


def _name_parts(normalized: str) -> list[str]:
    """Split a normalized name into parts."""
    return [p for p in normalized.split() if p]


# ─────────────────────────────────────────────────────────────────
# Similarity scoring
# ─────────────────────────────────────────────────────────────────

def name_similarity(name_a: str, name_b: str) -> float:
    """
    Calculate similarity between two names using multiple signals.

    Scoring:
        - Exact match after normalization → 1.0
        - One name is a prefix/subset of the other → 0.90
        - First names match → 0.85
        - Token overlap ratio → 0.0–0.80

    Args:
        name_a: First name.
        name_b: Second name.

    Returns:
        Similarity score from 0.0 to 1.0.
    """
    a = normalize_name(name_a)
    b = normalize_name(name_b)

    if not a or not b:
        return 0.0

    # Exact match
    if a == b:
        return 1.0

    parts_a = _name_parts(a)
    parts_b = _name_parts(b)

    # One is a subset of the other (e.g., "Rahul" vs "Rahul Sharma")
    if a in b or b in a:
        return 0.90

    # First name match (most common case)
    if parts_a[0] == parts_b[0]:
        return 0.85

    # Token overlap (Jaccard-like)
    set_a = set(parts_a)
    set_b = set(parts_b)
    intersection = set_a & set_b
    union = set_a | set_b

    if not union:
        return 0.0

    jaccard = len(intersection) / len(union)

    # Also check bigram similarity for single-token names
    if len(parts_a) == 1 and len(parts_b) == 1:
        bigram_sim = _bigram_similarity(a, b)
        return max(jaccard * 0.8, bigram_sim * 0.8)

    return jaccard * 0.8


def _bigram_similarity(a: str, b: str) -> float:
    """Character bigram similarity (Dice coefficient)."""
    if len(a) < 2 or len(b) < 2:
        return 1.0 if a == b else 0.0

    bigrams_a = set(a[i:i+2] for i in range(len(a) - 1))
    bigrams_b = set(b[i:i+2] for i in range(len(b) - 1))

    intersection = bigrams_a & bigrams_b
    if not bigrams_a and not bigrams_b:
        return 0.0

    return (2.0 * len(intersection)) / (len(bigrams_a) + len(bigrams_b))


# ─────────────────────────────────────────────────────────────────
# PersonResolver
# ─────────────────────────────────────────────────────────────────

class PersonResolver:
    """
    Resolves speaker names to database Person records using normalized
    matching and fuzzy similarity.

    Maintains a session-local cache to avoid repeated DB queries for
    the same name within a single processing run.
    """

    # Minimum similarity to consider a match
    MATCH_THRESHOLD: float = 0.80

    def __init__(self, db_manager: DatabaseManager) -> None:
        self.db = db_manager
        self._cache: dict[str, int] = {}  # normalized name → person.id
        logger.info("PersonResolver initialized (threshold=%.2f).", self.MATCH_THRESHOLD)

    def resolve_person(self, name: str) -> dict:
        """
        Resolve a name to a Person record, creating one if needed.

        Resolution order:
            1. Cache lookup (instant)
            2. Exact case-insensitive DB match
            3. Partial match (name is substring of DB name or vice versa)
            4. Fuzzy match (similarity ≥ threshold)
            5. Create new Person

        Args:
            name: Raw speaker name.

        Returns:
            Dict with ``id``, ``name``, ``is_new``, ``match_type``, ``confidence``.
        """
        if not name or not name.strip():
            return {"id": None, "name": name, "is_new": False, "match_type": "empty", "confidence": 0.0}

        normalized = normalize_name(name)
        logger.info("Resolving: '%s' (normalized: '%s')", name, normalized)

        # ── 1. Cache lookup ───────────────────────────────────────
        if normalized in self._cache:
            person_id = self._cache[normalized]
            logger.info("  Cache hit → Person id=%d", person_id)
            return {
                "id": person_id,
                "name": name,
                "is_new": False,
                "match_type": "cache",
                "confidence": 1.0,
            }

        # ── 2. Load all people from DB ────────────────────────────
        all_people = self.db.list_people(limit=10000)

        # ── 3. Exact match ────────────────────────────────────────
        for person in all_people:
            if normalize_name(person.name) == normalized:
                self._cache[normalized] = person.id
                logger.info("  Exact match → Person id=%d ('%s')", person.id, person.name)
                return {
                    "id": person.id,
                    "name": person.name,
                    "is_new": False,
                    "match_type": "exact",
                    "confidence": 1.0,
                }

        # ── 4. Partial + fuzzy match ──────────────────────────────
        best_match = None
        best_score = 0.0

        for person in all_people:
            score = name_similarity(name, person.name)
            if score > best_score:
                best_score = score
                best_match = person

        if best_match and best_score >= self.MATCH_THRESHOLD:
            self._cache[normalized] = best_match.id
            # Also cache the input name variant
            self._cache[normalize_name(name)] = best_match.id
            match_type = "partial" if best_score >= 0.90 else "fuzzy"
            logger.info(
                "  %s match → Person id=%d ('%s') score=%.2f",
                match_type.title(), best_match.id, best_match.name, best_score,
            )
            return {
                "id": best_match.id,
                "name": best_match.name,
                "is_new": False,
                "match_type": match_type,
                "confidence": best_score,
            }

        # ── 5. Create new person ──────────────────────────────────
        with self.db.get_session() as session:
            from memorylens.database.models import Person

            new_person = Person(name=name.strip())
            session.add(new_person)
            session.commit()
            person_id = new_person.id

        self._cache[normalized] = person_id
        logger.info("  New person created → id=%d ('%s')", person_id, name)

        return {
            "id": person_id,
            "name": name.strip(),
            "is_new": True,
            "match_type": "created",
            "confidence": 1.0,
        }

    def resolve_many(self, names: list[str]) -> dict[str, dict]:
        """
        Resolve multiple names at once.

        Args:
            names: List of raw speaker names.

        Returns:
            Dict mapping input name → resolution result.
        """
        results: dict[str, dict] = {}
        for name in names:
            if name not in results:
                results[name] = self.resolve_person(name)
        return results

    def clear_cache(self) -> None:
        """Clear the resolution cache."""
        self._cache.clear()
        logger.info("PersonResolver cache cleared.")


# ─────────────────────────────────────────────────────────────────
# Standalone helper
# ─────────────────────────────────────────────────────────────────

def resolve_person(name: str) -> dict:
    """
    Resolve a name to a Person record — standalone entry point.

    Bootstraps a DB connection and resolves the name.

    Args:
        name: Raw speaker name.

    Returns:
        Dict with ``id``, ``name``, ``is_new``, ``match_type``, ``confidence``.

    Example::

        from memorylens.database.person_resolver import resolve_person

        result = resolve_person("Rahul Sharma")
        print(result)
        # {"id": 1, "name": "Rahul", "is_new": False, "match_type": "partial", "confidence": 0.90}
    """
    db = DatabaseManager()
    db.init_db()
    resolver = PersonResolver(db)
    return resolver.resolve_person(name)
