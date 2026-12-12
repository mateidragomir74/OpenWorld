"""Cover lookup for the stats card: iTunes Search, cached, never raises."""
import httpx
from PIL import Image

from app.media import cover


def _client(calls, results, img_ok=True):
    def handler(req):
        calls.append(str(req.url))
        if req.url.host == "itunes.apple.com":
            return httpx.Response(200, json={"resultCount": len(results), "results": results})
        if not img_ok:
            return httpx.Response(404)
        import io
        b = io.BytesIO(); Image.new("RGB", (600, 600), (200, 0, 0)).save(b, "JPEG")
        return httpx.Response(200, content=b.getvalue())
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_finds_the_artist_match_and_caches(tmp_path):
    calls = []
    res = [{"trackName": "E85", "artistName": "Someone Else", "artworkUrl100": "https://img.example/a/100x100bb.jpg"},
           {"trackName": "E85", "artistName": "Don Toliver", "artworkUrl100": "https://img.example/b/100x100bb.jpg"}]
    c = _client(calls, res)
    got = cover.find_cover("E85", "Don Toliver", tmp_path, client=c)
    assert got is not None and got.is_file() and Image.open(got).size == (600, 600)
    assert any("/b/600x600bb.jpg" in u for u in calls)
    n = len(calls)
    assert cover.find_cover("E85", "Don Toliver", tmp_path, client=c) == got and len(calls) == n    # cached


def test_no_match_or_errors_give_none(tmp_path):
    assert cover.find_cover("E85", "Don Toliver", tmp_path, client=_client([], [])) is None
    res = [{"trackName": "E85", "artistName": "Don Toliver", "artworkUrl100": "https://img.example/b/100x100bb.jpg"}]
    assert cover.find_cover("E85", "Don Toliver", tmp_path / "x", client=_client([], res, img_ok=False)) is None
    def boom(req): raise httpx.ConnectError("offline")
    assert cover.find_cover("E85", "Don Toliver", tmp_path / "y", client=httpx.Client(transport=httpx.MockTransport(boom))) is None
    assert cover.find_cover("", "", tmp_path) is None


def _routes(itunes, deezer):
    import io
    def handler(req):
        if req.url.host == "itunes.apple.com":
            return httpx.Response(200, json={"results": itunes})
        if req.url.host == "api.deezer.com":
            return httpx.Response(200, json={"data": deezer})
        b = io.BytesIO(); Image.new("RGB", (1000, 1000), (0, 0, 200)).save(b, "JPEG")
        return httpx.Response(200, content=b.getvalue())
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_other_song_by_the_artist_is_not_a_match_and_deezer_fills_in(tmp_path):
    itunes = [{"trackName": "ALL RED", "artistName": "Playboi Carti", "artworkUrl100": "https://img.example/100x100bb.jpg", "trackTimeMillis": 148000}]
    deezer = [{"title": "Stop Breathing", "duration": 218, "artist": {"name": "Playboi Carti"}, "album": {"cover_xl": "https://dz.example/c.jpg"}}]
    m = cover.lookup("Stop Breathing", "Playboi Carti", tmp_path, client=_routes(itunes, deezer))
    assert m["title"] == "Stop Breathing" and m["duration_s"] == 218.0 and m["source"] == "deezer"
    assert Image.open(m["cover"]).size == (600, 600)
    assert cover.lookup("Stop Breathing", "Playboi Carti", tmp_path / "n", client=_routes(itunes, [])) is None
