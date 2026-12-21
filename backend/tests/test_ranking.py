from types import SimpleNamespace

from app.services.knowledge_service import rank_articles


def test_rare_terms_links_and_concept_retrieval():
    def article(title, linked=False):
        return SimpleNamespace(title=title, symptoms="", causes=""), linked
    rows = [article("memory"), article("memory pressure"), article("heap"),
            article("deadlock"), article("network", True), article("disk")]
    matches = {a.title:(score,why) for a,score,why in rank_articles({"deadlock","memory"},rows)}
    assert matches["network"] == (1,"linked")
    assert matches["heap"][1] == "concept"
    assert matches["deadlock"][0] > matches["memory"][0]
    assert "disk" not in matches
