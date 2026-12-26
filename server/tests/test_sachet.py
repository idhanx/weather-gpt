import pytest
from shapely.geometry import Point

from app.sources import sachet
from app.sources.http import SourceError
from tests.conftest import FIX


def cap(i: str):
    return sachet.parse_cap((FIX / "cap" / f"{i}.xml").read_text())


def test_index_is_html_with_dates():
    items = sachet.parse_index((FIX / "index.html").read_text())
    assert items[0].feed_id == "1798117991216036"
    assert items[0].title.startswith("Very Dense Fog")
    assert items[0].published == "Thu, 24 Dec 2026 13:19:06 GMT"
    assert len(items) >= 3


def test_index_layout_change_is_an_error_not_an_empty_feed():
    with pytest.raises(SourceError):
        sachet.parse_index("<html>maintenance</html>")
    with pytest.raises(SourceError):
        sachet.parse_index('CAP <a href="x/FetchXMLFile?identifier=1">no date</a>')


def test_real_update():
    a = cap("1798117991216036")
    assert (a.msg_type, a.severity, a.sender) == ("Update", "Severe", "Punjab-SDMA")
    assert len(a.lgd_codes) == 16
    assert a.expires_at.utcoffset().total_seconds() == 5.5 * 3600


def test_official_punjabi_text_is_kept():
    a = cap("1797824383804036")
    assert set(a.texts) == {"en", "pa"}
    assert "ਪਟਿਆਲਾ" in a.texts["pa"]["headline"]


def test_cancel():
    assert cap("1797932435938013").msg_type == "Cancel"


def test_malformed_and_hostile_xml():
    for bad in ("", "<a/>", "not xml", '<!DOCTYPE a [<!ENTITY x "y">]><a>&x;</a>'):
        with pytest.raises(Exception) as e:
            sachet.parse_cap(bad)
        assert e.type.__name__ in ("SourceError", "EntitiesForbidden")


def test_polygon_swaps_lat_lon():
    g = sachet.parse_polygon("<alert><polygon>13,80 13,81 14,81 14,80 13,80</polygon></alert>")
    assert g.contains(Point(80.5, 13.5))
    assert sachet.parse_polygon("<alert/>") is None
