"""Filing selection: corporate, bank and NBFC taxonomies."""

from __future__ import annotations

import datetime as dt

from sm.connectors.nse_fundamentals import select_usable

RECENT = (dt.date.today() - dt.timedelta(days=200)).isoformat()


def _filing(ind_as: str, *, bank: str = "F", xbrl: bool = True, to_date: str = RECENT) -> dict:
    return {
        "indAs": ind_as,
        "bank": bank,
        "xbrl": "https://example/xbrl.xml" if xbrl else None,
        "toDate": to_date,
        "consolidated": "Consolidated",
    }


def test_corporate_ind_as_is_kept():
    assert len(select_usable([_filing("Ind-AS New")])) == 1


def test_nbfc_taxonomy_is_kept_and_flagged():
    rows = select_usable([_filing("NBFC-IND")])
    assert len(rows) == 1
    assert rows[0]["_nbfc"] is True


def test_bank_taxonomy_is_kept_and_not_nbfc():
    rows = select_usable([_filing("Ind-AS", bank="Y")])
    assert len(rows) == 1
    assert rows[0]["_nbfc"] is False


def test_old_ind_as_is_rejected():
    assert len(select_usable([_filing("Old-AS")])) == 0


def test_filing_without_xbrl_is_rejected():
    assert select_usable([_filing("Ind-AS New", xbrl=False)]) == []


def test_filing_outside_window_is_rejected():
    old = (dt.date.today() - dt.timedelta(days=365 * 8)).isoformat()
    assert select_usable([_filing("Ind-AS New", to_date=old)]) == []
