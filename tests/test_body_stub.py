"""Term Sheet (Fortune) since 25 Nov 2026: the plain-text part is a ~1.4k stub while the HTML part holds the issue, so extraction
saw only the subject and preheader. body.py falls back to text taken from the HTML part when the text part is a stub."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from mondayview import body  # noqa: E402

STUB = "Subject Line: A raise\nPreheader: Every raises money\n\nIt looks like your email client might not support HTML formatted email.\n\nTry opening it in your browser."
PARA = "Acme raised 12 million euros in a seed round led by Example Capital. " * 4


def _html(n=40):
    items = "".join(f"<p>Deal {i}: {PARA}<a href='https://track.example.com/x?id={i}'>read more</a></p>" for i in range(n))
    return ("<html><head><style>.a{color:red}</style><script>var x=1;</script></head><body>"
            f"<h1>Term Sheet</h1>{items}<div>Fortune footer</div></body></html>")


def _msg(text, html_part):
    return {"messageId": "<m@x>", "timestamp": "2026-11-25T13:12:37.000Z", "from": "Term Sheet | Fortune <a@b.c>", "subject": "s",
            "text": text, "html": html_part, "extractedText": text, "extractedHtml": html_part}


def test_b1_a_stub_text_part_falls_back_to_text_from_the_html_part():
    out = body.to_text(_msg(STUB, _html()))
    assert "Deal 7:" in out and "Acme raised 12 million euros" in out
    assert "might not support HTML" not in out


def test_b2_scripts_styles_and_links_are_not_in_the_fallback_text():
    out = body.to_text(_msg(STUB, _html()))
    assert "var x=1" not in out and "color:red" not in out and "track.example.com" not in out and "http" not in out


def test_b3_a_normal_text_part_is_kept_even_when_the_html_part_is_larger():
    text = "Real newsletter line. " * 400                    # 8.8k chars: not a stub
    out = body.to_text(_msg(text, _html(100)))
    assert "Real newsletter line." in out and "Deal 7:" not in out


def test_b4_a_message_with_only_an_html_part_is_converted(tmp_path):
    msg = _msg("", _html())
    msg["extractedText"] = ""
    src = tmp_path / "res.json"
    src.write_text(json.dumps(msg), encoding="utf-8")
    dst = tmp_path / "scratch" / "out.txt"
    assert body.main(["body.py", str(src), str(dst)]) == 0
    assert "Deal 3:" in dst.read_text(encoding="utf-8")


def test_b5_a_short_text_with_no_larger_html_stays_as_it_is():
    out = body.to_text(_msg("A short real note.", "<p>A short real note.</p>"))
    assert "A short real note." in out
