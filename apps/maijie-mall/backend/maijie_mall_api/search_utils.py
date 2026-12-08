"""Small dependency-free fuzzy search helpers with Chinese initials support."""

import re
import unicodedata


_PINYIN_RANGES = (
    (0xB0A1, 0xB0C4, "a"), (0xB0C5, 0xB2C2, "b"), (0xB2C3, 0xB4ED, "c"),
    (0xB4EE, 0xB6E9, "d"), (0xB6EA, 0xB7A1, "e"), (0xB7A2, 0xB8C0, "f"),
    (0xB8C1, 0xB9FD, "g"), (0xB9FE, 0xBBF6, "h"), (0xBBF7, 0xBFA5, "j"),
    (0xBFA6, 0xC0AB, "k"), (0xC0AC, 0xC2E7, "l"), (0xC2E8, 0xC4C2, "m"),
    (0xC4C3, 0xC5B5, "n"), (0xC5B6, 0xC5BD, "o"), (0xC5BE, 0xC6D9, "p"),
    (0xC6DA, 0xC8BA, "q"), (0xC8BB, 0xC8F5, "r"), (0xC8F6, 0xCBF9, "s"),
    (0xCBFA, 0xCDD9, "t"), (0xCDDA, 0xCEF3, "w"), (0xCEF4, 0xD1B8, "x"),
    (0xD1B9, 0xD4D0, "y"), (0xD4D1, 0xD7F9, "z"),
)

# Product names often omit the colloquial noun suffix "子" (for example,
# "固定排桌" is searched as "桌子"). Keep this deliberately small so words
# such as "电子" do not turn into a broad one-character search for "电".
_COMMON_SINGLE_CHARACTER_NOUNS = frozenset(
    "桌椅凳柜床架台屏箱灯门窗板桶盆壶杯盘碗锅车"
)


def normalize_search_text(value):
    return unicodedata.normalize("NFKC", str(value or "")).casefold().strip()


def pinyin_initials(value):
    result = []
    for char in str(value or ""):
        try:
            encoded = char.encode("gb2312")
        except UnicodeEncodeError:
            result.append(char)
            continue
        if len(encoded) < 2:
            result.append(char)
            continue
        code = (encoded[0] << 8) | encoded[1]
        result.append(next((initial for low, high, initial in _PINYIN_RANGES if low <= code <= high), char))
    return "".join(result)


def searchable_text(*values):
    source = [value for value in values if value is not None and value != ""]
    original = " ".join(normalize_search_text(value) for value in source)
    initials = "".join(normalize_search_text(pinyin_initials(value)) for value in source)
    return f"{original} {initials}"


def _within_one_edit(left, right):
    """Return whether two compact strings differ by at most one edit."""
    if abs(len(left) - len(right)) > 1:
        return False
    if len(left) == len(right):
        return sum(a != b for a, b in zip(left, right)) <= 1

    shorter, longer = (left, right) if len(left) < len(right) else (right, left)
    short_index = long_index = differences = 0
    while short_index < len(shorter) and long_index < len(longer):
        if shorter[short_index] == longer[long_index]:
            short_index += 1
            long_index += 1
            continue
        differences += 1
        if differences > 1:
            return False
        long_index += 1
    return True


def _matches_one_edit_substring(query, query_deletions, candidate):
    """Allow one typo/extra character for meaningful, non-short queries."""
    if len(query) < 4 or not candidate:
        return False
    # The common case is an accidental extra character in the query. These
    # substring checks run in C and keep instant search responsive even when
    # the endpoint scans thousands of local catalogue rows.
    if any(value in candidate for value in query_deletions):
        return True
    # Preserve one-character typo/missing-character tolerance when the user is
    # searching for the complete field value, without broad approximate scans.
    return abs(len(query) - len(candidate)) <= 1 and _within_one_edit(query, candidate)


def search_query_variants(query):
    """Return normalized query forms, including safe colloquial noun forms."""
    normalized = re.sub(r"\s+", "", normalize_search_text(query))
    if not normalized:
        return ()

    variants = [normalized]
    if normalized.endswith("子"):
        stem = normalized[:-1]
        if (
            stem
            and re.fullmatch(r"[\u3400-\u4dbf\u4e00-\u9fff]+", stem)
            and (len(stem) > 1 or stem in _COMMON_SINGLE_CHARACTER_NOUNS)
        ):
            variants.append(stem)
    return tuple(variants)


def matches_search(query, *values, allow_typos=True):
    """Match search text; strict callers require a whole query within one field."""
    query_variants = search_query_variants(query)
    if not query_variants:
        return True
    normalized_values = [
        normalize_search_text(value)
        for value in values
        if value is not None and value != ""
    ]
    initial_values = [normalize_search_text(pinyin_initials(value)) for value in normalized_values]
    compact_candidates = [
        re.sub(r"\s+", "", candidate)
        for candidate in (*normalized_values, *initial_values)
    ]
    if not allow_typos:
        # Product names/model numbers are identities: never drop a character
        # or join separate fields to manufacture a match. Keep normalization,
        # initials and the explicitly supported colloquial noun forms.
        return any(
            variant in candidate
            for variant in query_variants
            for candidate in compact_candidates
        )
    haystack = "".join(compact_candidates)
    if any(variant in haystack for variant in query_variants):
        return True
    fuzzy_queries = [
        (variant, tuple(variant[:index] + variant[index + 1:] for index in range(len(variant))))
        for variant in query_variants
        if len(variant) >= 4
    ]
    return any(
        _matches_one_edit_substring(variant, deletions, candidate)
        for variant, deletions in fuzzy_queries
        for candidate in compact_candidates
    )


def _path_value(item, path):
    value = item
    for part in path.split("__"):
        if value is None:
            return ""
        value = getattr(value, part, "")
    return value


def filter_queryset_search(queryset, keyword, fields, *, allow_typos=True):
    """Filter a queryset with raw substring or pinyin-initial matching.

    The final pinyin check runs on lightweight model instances and the returned
    queryset is re-used by callers for their existing ordering and pagination.
    """
    if not normalize_search_text(keyword):
        return queryset
    matched_ids = []
    # Keep select_related joins already requested by the caller (category and
    # owner paths are searched too), while avoiding unrelated prefetch loads.
    lightweight = queryset.prefetch_related(None)
    for item in lightweight.iterator(chunk_size=500):
        if matches_search(keyword, *(_path_value(item, field) for field in fields), allow_typos=allow_typos):
            matched_ids.append(item.pk)
    return queryset.filter(pk__in=matched_ids)
