from policylens.citations import verify_claims


RETRIEVED = [
    {
        "chunk_id": "CRD-EXP::3.0::4.1",
        "text": "### Clause 4.1 Single-borrower exposure limit\n\nThe single-borrower exposure limit is 7.5 percent of Common Equity Tier 1 capital.",
    }
]


def test_valid_citation_passes():
    result = verify_claims(
        [
            {
                "text": "The single-borrower exposure limit is 7.5 percent of CET1.",
                "chunk_id": "CRD-EXP::3.0::4.1",
                "quote": "The single-borrower exposure limit is 7.5 percent of Common Equity Tier 1 capital.",
            }
        ],
        RETRIEVED,
    )
    assert result["ok"] is True


def test_citation_must_have_been_retrieved():
    result = verify_claims(
        [{"text": "The limit is 7.5 percent.", "chunk_id": "CRD-EXP::2.0::4.1", "quote": ""}],
        RETRIEVED,
    )
    assert result["ok"] is False
    assert "citation_not_retrieved" in result["problems"]


def test_version_number_may_come_from_chunk_metadata():
    retrieved = [
        {
            **RETRIEVED[0],
            "version": "3.0",
            "title": "Credit Exposure Limits Policy",
            "heading": "Clause 4.1 Single-borrower exposure limit",
            "effective_date": "2026-04-01",
        }
    ]
    result = verify_claims(
        [
            {
                "text": "Under version 3.0 the single-borrower exposure limit is 7.5 percent of CET1.",
                "chunk_id": "CRD-EXP::3.0::4.1",
                "quote": "The single-borrower exposure limit is 7.5 percent of Common Equity Tier 1 capital.",
            }
        ],
        retrieved,
    )
    assert result["ok"] is True


def test_question_dates_need_not_appear_in_the_cited_clause():
    result = verify_claims(
        [
            {
                "text": "On 15 August 2025 the single-borrower exposure limit was 7.5 percent of CET1.",
                "chunk_id": "CRD-EXP::3.0::4.1",
                "quote": "The single-borrower exposure limit is 7.5 percent of Common Equity Tier 1 capital.",
            }
        ],
        RETRIEVED,
        question="What was the single-borrower exposure limit on 15 August 2025?",
    )
    assert result["ok"] is True


def test_number_must_appear_in_cited_passage():
    result = verify_claims(
        [
            {
                "text": "The single-borrower exposure limit is 10.0 percent of CET1.",
                "chunk_id": "CRD-EXP::3.0::4.1",
                "quote": "The single-borrower exposure limit is 7.5 percent of Common Equity Tier 1 capital.",
            }
        ],
        RETRIEVED,
    )
    assert result["ok"] is False
    assert "number_not_in_passage" in result["problems"]
