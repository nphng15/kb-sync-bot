from bot.cleaner import html_to_markdown, render_article, slug_for
from bot.scraper import Article

PAGE = "https://support.optisigns.com/hc/en-us/articles/123-Some-Title"


def md(html: str) -> str:
    return html_to_markdown(html, PAGE)


def test_headings_are_atx_and_body_h1_is_demoted():
    out = md('<h1>Top</h1><h2 id="h_X"><span style="color:red"><strong>Steps</strong></span></h2>')
    assert "## Top" in out
    assert "## Steps" in out
    assert "**" not in out


def test_anchor_links_point_to_live_article():
    out = md('<ul><li><a href="#Setup">Setup</a></li></ul><p><a name="Setup"></a></p><h2>Setup</h2>')
    assert f"[Setup]({PAGE}#Setup)" in out
    assert "name=" not in out


def test_relative_and_protocol_relative_urls_become_absolute():
    out = md('<p><a href="/hc/en-us/articles/9">Other</a> <img src="//cdn.example.com/a.png" alt="A"></p>')
    assert "(https://support.optisigns.com/hc/en-us/articles/9)" in out
    assert "![A](https://cdn.example.com/a.png)" in out


def test_code_block_is_fenced_and_preserved_verbatim():
    out = md('<pre class="wysiwyg-code-block"><code class="language-auto">a_b  --flag\n*x*</code></pre>')
    assert "```\na_b  --flag\n*x*\n```" in out


def test_code_block_keeps_real_language_hint():
    out = md('<pre><code class="language-json">{"a": 1}</code></pre>')
    assert "```json" in out


def test_single_column_table_becomes_blockquote():
    out = md("<table><tr><td><p><strong>NOTE</strong></p></td></tr>"
             "<tr><td>Trash counts toward storage.</td></tr></table>")
    assert "> **NOTE**" in out
    assert "> Trash counts toward storage." in out
    assert "|" not in out


def test_multi_column_table_promotes_first_row_to_header():
    out = md("<table><tr><td>Plan</td><td>Email</td></tr>"
             "<tr><td><p>Pro</p><p>yearly</p></td><td>Yes</td></tr></table>")
    lines = [line for line in out.splitlines() if line.startswith("|")]
    assert lines[0] == "| Plan | Email |"
    assert lines[1].startswith("| ---")
    assert "Pro yearly" in lines[2]


def test_embeds_become_links_and_noise_is_removed():
    out = md('<script>x()</script><style>p{}</style><hr>'
             '<iframe src="//www.youtube-nocookie.com/embed/abc"></iframe>'
             '<div data-x="1"><p class="c" style="s">Hello</p></div>')
    assert "[Video: YouTube video](https://www.youtube-nocookie.com/embed/abc)" in out
    assert "x()" not in out and "p{}" not in out and "---" not in out
    assert out.strip().endswith("Hello")


def test_render_article_puts_citation_url_at_top():
    art = Article(id=123, title="Some Title", html_url=PAGE, body="<p>Body</p>",
                  updated_at="2026-01-01T00:00:00Z")
    doc = render_article(art)
    assert doc.splitlines()[:3] == ["# Some Title", "", f"Article URL: {PAGE}"]
    assert slug_for(art) == "123-some-title"


def test_images_survive_in_headings_and_table_cells():
    out = md('<h2><strong><img src="/a.png" alt="A"></strong></h2><h3>Text <img src="/b.png" alt="B"></h3>'
             '<table><tr><td>x</td><td>y</td></tr><tr><td><strong><img src="/c.png" alt="C"></strong></td><td>z</td></tr></table>')
    base = "https://support.optisigns.com"
    assert f"\n![A]({base}/a.png)\n" in "\n" + out  # image-only heading is not a heading
    assert f"### Text ![B]({base}/b.png)" in out
    assert f"![C]({base}/c.png)" in out


def test_empty_headings_and_tables_are_dropped():
    out = md("<h2> </h2><h2>Real</h2><table><tr><td> </td><td></td></tr></table><p>Body</p>")
    assert out == "## Real\n\nBody\n"


def test_neighbouring_bold_text_keeps_its_spacing():
    assert md("<p><strong>like below</strong></p><p><strong>https://x.y</strong></p>") \
        == "**like below**\n\n**https://x.y**\n"
    assert md("<p><strong>one</strong> <strong>two</strong><strong>three</strong></p>") == "**one twothree**\n"
    assert md("<p>a<strong> </strong>b</p>") == "a b\n"


def test_callout_cells_without_paragraphs_stay_separate():
    out = md("<table><tr><td>Use Case</td></tr><tr><td>In an office</td></tr></table>")
    assert out == "> Use Case\n>\n> In an office\n"
