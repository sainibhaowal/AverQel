"""Dependency-light IR metrics used by the repeatable Query benchmark."""

from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Mapping, Sequence

TOKEN_RE = re.compile(r"[^\W_]+", flags=re.UNICODE)


def tokenize(text: str) -> list[str]:
    return [token.casefold() for token in TOKEN_RE.findall(text)]


def bm25_scores(
    query: str,
    documents: Sequence[str],
    *,
    k1: float = 1.2,
    b: float = 0.75,
) -> list[float]:
    """Return BM25 scores for a bounded in-memory candidate corpus."""
    if k1 <= 0 or not 0 <= b <= 1:
        raise ValueError("BM25 requires k1 > 0 and b between 0 and 1")
    tokenized = [tokenize(document) for document in documents]
    count = len(tokenized)
    if count == 0:
        return []
    lengths = [len(tokens) for tokens in tokenized]
    average_length = sum(lengths) / count
    frequencies = [Counter(tokens) for tokens in tokenized]
    document_frequency: Counter[str] = Counter()
    for terms in frequencies:
        document_frequency.update(terms.keys())
    query_terms = Counter(tokenize(query))
    scores = [0.0] * count
    for term, query_frequency in query_terms.items():
        df = document_frequency.get(term, 0)
        if not df:
            continue
        inverse_frequency = math.log1p((count - df + 0.5) / (df + 0.5))
        for index, terms in enumerate(frequencies):
            term_frequency = terms.get(term, 0)
            if not term_frequency:
                continue
            normalization = term_frequency + k1 * (
                1 - b + b * lengths[index] / max(average_length, 1.0)
            )
            scores[index] += (
                inverse_frequency
                * term_frequency
                * (k1 + 1)
                / normalization
                * query_frequency
            )
    return scores


class BM25Index:
    """Small-corpus BM25 reference with tokenization paid once at index time."""

    def __init__(
        self, documents: Sequence[str], *, k1: float = 1.2, b: float = 0.75
    ) -> None:
        if k1 <= 0 or not 0 <= b <= 1:
            raise ValueError("BM25 requires k1 > 0 and b between 0 and 1")
        self.k1 = k1
        self.b = b
        self.frequencies = [Counter(tokenize(document)) for document in documents]
        self.lengths = [sum(terms.values()) for terms in self.frequencies]
        self.average_length = sum(self.lengths) / max(1, len(self.lengths))
        self.document_frequency: Counter[str] = Counter()
        for terms in self.frequencies:
            self.document_frequency.update(terms.keys())

    def score(self, query: str) -> list[float]:
        count = len(self.frequencies)
        scores = [0.0] * count
        for term, query_frequency in Counter(tokenize(query)).items():
            df = self.document_frequency.get(term, 0)
            if not df:
                continue
            inverse_frequency = math.log1p((count - df + 0.5) / (df + 0.5))
            for index, terms in enumerate(self.frequencies):
                term_frequency = terms.get(term, 0)
                if not term_frequency:
                    continue
                normalization = term_frequency + self.k1 * (
                    1
                    - self.b
                    + self.b * self.lengths[index] / max(self.average_length, 1.0)
                )
                scores[index] += (
                    inverse_frequency
                    * term_frequency
                    * (self.k1 + 1)
                    / normalization
                    * query_frequency
                )
        return scores


def reciprocal_rank_fusion(
    *rankings: Sequence[str], k: int = 60
) -> list[tuple[str, float]]:
    if k <= 0:
        raise ValueError("RRF k must be positive")
    scores: dict[str, float] = {}
    for ranking in rankings:
        for rank, item_id in enumerate(ranking, start=1):
            scores[item_id] = scores.get(item_id, 0.0) + 1.0 / (k + rank)
    return sorted(scores.items(), key=lambda item: (-item[1], item[0]))


def score_ranking(
    ranking: Sequence[str],
    relevance: Mapping[str, int],
    *,
    cutoffs: Sequence[int] = (1, 5, 10),
) -> dict[str, float | None]:
    """Compute standard graded-relevance ranking measures for one query."""
    relevant = {
        str(key): max(0, int(value))
        for key, value in relevance.items()
        if int(value) > 0
    }
    ordered = [str(value) for value in ranking]
    relevant_count = len(relevant)
    first_relevant_rank = next(
        (rank for rank, item_id in enumerate(ordered, start=1) if item_id in relevant),
        None,
    )
    output: dict[str, float | None] = {
        "reciprocal_rank": 1.0 / first_relevant_rank if first_relevant_rank else 0.0,
        "average_precision": None,
        "ndcg": None,
    }
    if relevant_count:
        hits = 0
        precision_sum = 0.0
        dcg = 0.0
        for rank, item_id in enumerate(ordered, start=1):
            gain = relevant.get(item_id, 0)
            if gain:
                hits += 1
                precision_sum += hits / rank
                dcg += (2**gain - 1) / math.log2(rank + 1)
        output["average_precision"] = precision_sum / relevant_count
        for cutoff in cutoffs:
            if cutoff <= 0:
                raise ValueError("metric cutoffs must be positive")
            retrieved_relevant = sum(
                item_id in relevant for item_id in ordered[:cutoff]
            )
            output[f"recall@{cutoff}"] = retrieved_relevant / relevant_count
            output[f"precision@{cutoff}"] = retrieved_relevant / cutoff
            ideal = sorted(relevant.values(), reverse=True)[:cutoff]
            idcg = sum(
                (2**gain - 1) / math.log2(rank + 1)
                for rank, gain in enumerate(ideal, 1)
            )
            cutoff_dcg = sum(
                (2 ** relevant.get(item_id, 0) - 1) / math.log2(rank + 1)
                for rank, item_id in enumerate(ordered[:cutoff], 1)
            )
            output[f"ndcg@{cutoff}"] = cutoff_dcg / idcg if idcg else 0.0
        output["ndcg"] = output.get("ndcg@10", output.get(f"ndcg@{cutoffs[-1]}"))
    else:
        for cutoff in cutoffs:
            output[f"recall@{cutoff}"] = None
            output[f"precision@{cutoff}"] = None
            output[f"ndcg@{cutoff}"] = None
    return output


def percentile(values: Sequence[float], percentile_value: float) -> float | None:
    if not values:
        return None
    if not 0 <= percentile_value <= 100:
        raise ValueError("percentile must be between 0 and 100")
    ordered = sorted(float(value) for value in values)
    position = (len(ordered) - 1) * percentile_value / 100
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return ordered[lower]
    return ordered[lower] + (ordered[upper] - ordered[lower]) * (position - lower)
