import datetime as dt
import unittest
from unittest.mock import patch

import briefs
import digest
import models


DAY = dt.date(2026, 12, 14)


def paper(index, accepted=False, topic="Agent evaluation"):
    item = dict(id=f"id-{index:02}", title=f"{topic} study {index}", authors=["A Researcher"],
                abstract=f"We propose a benchmark for {topic.lower()} with comparisons across tasks.",
                published=DAY.isoformat())
    if accepted:
        item.update(venue="ICLR 2026", record=f"https://openreview.net/forum?id=example{index}")
    return item


class RankingTests(unittest.TestCase):
    def test_publication_weight_and_target(self):
        preprint = digest.Candidate(paper(0), "recent", 1.0)
        accepted = digest.Candidate(paper(1, True), "accepted", 1.0)
        self.assertEqual((preprint.score, accepted.score), (70, 100))
        pool = [paper(i, i < 5) for i in range(8)]
        for count in (1, 3, 5):
            with self.subTest(accepted=count):
                picks = digest.select(pool[:count] + pool[5:], [], DAY)
                self.assertEqual(sum("venue" in p for p in picks), min(3, count))
                self.assertEqual(len({p["id"] for p in picks}), 4)

    def test_semantic_recall_and_unique_reranking(self):
        pool = [paper(i, i < 3) for i in range(35)]
        pool[1].update(title="Learning from corrections", abstract="People refine suggestions over time.")
        # Give the reranker an opportunity to move a lower-ranked preprint into the edition.
        def semantic(eligible, tracks):
            self.assertEqual(len(eligible), 35)
            return {p["id"]: {t["id"]: 0.8 if i == 1 and t["id"] == "human" else 0.3
                              for t in tracks} for i, p in enumerate(eligible)}

        promoted = []
        def rerank(shortlist, profile):
            ids = [p["id"] for p in shortlist]
            self.assertEqual(len(set(ids)), 24)
            self.assertEqual(len(ids), 24)
            promoted.append(ids[-1])
            return {key: float(key == promoted[0]) for key in ids}

        with patch.object(models, "similarities", side_effect=semantic), \
             patch.object(models, "rerank", side_effect=rerank):
            picks = digest.select(pool, [], DAY, use_model=True, strict=True)
        self.assertIn(promoted[0], [p["id"] for p in picks])
        self.assertIn(("id-01", "human"), [(p["id"], p["track"]) for p in picks])

    def test_model_failures_and_exclusions(self):
        seen = paper(9)
        pool = [paper(i, i < 3) for i in range(4)] + [seen, dict(paper(10), published="2026-12-15")]
        past = [dict(date=DAY.isoformat(), papers=[dict(seen, track="agents")])]
        with patch.object(models, "similarities", side_effect=OSError("offline")), \
             patch.object(models, "rerank", side_effect=ValueError("bad score")) as rerank:
            expected = digest.select(pool, past, DAY)
            self.assertEqual(digest.select(pool, past, DAY, use_model=True), expected)
            self.assertEqual(len(rerank.call_args.args[0]), 4)
            with self.assertRaises(OSError):
                digest.select(pool, past, DAY, use_model=True, strict=True)
        with self.assertRaisesRegex(ValueError, "Fewer than four"):
            digest.select(pool[1:], past, DAY)

    def test_embeddings_use_query_and_document_prefixes(self):
        with patch.object(models, "request", side_effect=[{"embeddings": [[2, 0]]},
                                                          {"embeddings": [[3, 4]]}]) as request:
            scores = models.similarities([paper(0)], digest.TRACKS[:1])
        self.assertAlmostEqual(scores["id-00"]["vision"], 0.6)
        for call, prefix in zip(request.call_args_list, ("search_query:", "search_document:")):
            endpoint, body = call.args
            self.assertEqual((endpoint, body["model"]), ("embed", models.EMBED_MODEL))
            self.assertTrue(body["input"][0].startswith(prefix))
        with patch.object(models, "request", return_value={"embeddings": []}):
            with self.assertRaises(ValueError):
                models.embed(["example"])

    def test_reranker_maps_scores_across_batches_and_rejects_invalid_scores(self):
        pool = [paper(i) for i in range(24)]
        output = {f"p{i}": 10 * i for i in range(1, 7)}
        with patch.object(models, "chat", return_value=output) as chat:
            scores = models.rerank(pool, digest.PROFILE)
        self.assertEqual(chat.call_count, 4)
        self.assertEqual(len(scores), 24)
        self.assertEqual(scores[pool[-1]["id"]], 0.6)
        for bad in ({}, {"p1": True}, {"p1": 110}, {"p1": "50"}, {"p1": 50, "extra": 0}):
            with self.subTest(output=bad), patch.object(models, "chat", return_value=bad):
                with self.assertRaises(ValueError):
                    models.rerank(pool[:1], digest.PROFILE)

    def test_attach_open_copy_after_ranking_and_validate_archived_edition(self):
        pool = [paper(i, i < 3) for i in range(4)]
        copy = dict(pool[1], id="2612.12345", version="2612.12345v1")
        del copy["venue"], copy["record"]
        with patch.object(digest, "open_copies", return_value=[copy]), \
             patch.object(digest, "select", wraps=digest.select) as select:
            issue = digest.generate(DAY, pool, [], False, enrich=True)
        self.assertEqual(select.call_count, 1)
        pick = next(p for p in issue["papers"] if p.get("version"))
        self.assertEqual((pick["id"], pick["record"]), (copy["id"], pool[1]["record"]))
        self.assertEqual(sum(p["top"] for p in issue["papers"]), 1)
        for archived in digest.history():
            briefs.validate_edition(archived)
