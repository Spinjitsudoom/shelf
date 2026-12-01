"""A plugin theme's CSS can't load anything from outside the plugin's own theme/ folder."""

from test_plugins_check import plugin as make_plugin
from test_plugins_seams import install, login
from test_plugins_stage2 import THEME

from shelf.plugins import check, theme as themes


def clean(css):
    return themes.clean_css(css, themes.own_path)


def test_import_dropped():
    out = clean('@import url(https://x/a.css);\n@import "b.css";\n@\\69mport "c.css";\n.a { color: red }')
    assert "import" not in out.lower() and "x/a.css" not in out and "c.css" not in out
    assert ".a { color: red }" in out


def test_outside_url_blanked():
    for bad in ("url(https://x/a.png)", 'url("//x/a")', "url(/api/me)", "url('theme/../../x')", "url(../x.png)"):
        assert clean(f".a {{ background: {bad} }}") == '.a { background: url("") }', bad


def test_own_and_data_kept():
    for ok in ("url(theme/bg.png)", "url(data:image/png;base64,AA)", 'url("theme/f/a.woff2")'):
        css = f".a {{ background: {ok} }}"
        assert clean(css) == css


def test_escapes_dont_sneak():
    for bad in (r"url(ht\74ps://x)", r"u\72l(https://x)", r'url("ht\74 tps://x")', r"\75rl(https://x)"):
        assert clean(f".a {{ background: {bad} }}") == '.a { background: url("") }', bad


def test_images_in_functions_and_scripty_things():
    out = clean('.a { background: image-set("https://x/a.png" 1x); width: expression(alert(1)); -moz-binding: url(x); color: red }')
    assert "https" not in out and "expression" not in out and "binding" not in out and "color: red" in out


def test_plain_css_unchanged():
    css = '/* hi */ .a::before { content: "\\201C url(https://x)"; color: #fff }\n@media (x) { .b { margin: 0 } }'
    assert clean(css) == css


def test_check_flags_theme(tmp_path):
    folder = make_plugin(tmp_path, "from shelf.plugins import Plugin\nplugin = Plugin()\n")
    (folder / "theme.toml").write_text(THEME)
    (folder / "theme.css").write_text(".a { background: url(theme/ok.png) }")
    assert check.check(folder, run_tests=False).ok
    (folder / "theme.css").write_text(".a { background: url(https://x/a.png) }")
    r = check.check(folder, run_tests=False)
    assert any("theme.css loads things from outside its folder" in f for f in r.failures)


def test_routes_serve_cleaned_css_and_theme_files(client):
    login(client)
    host = install(client, "sunset", "from shelf.plugins import Plugin\nplugin = Plugin()\n", people=())
    folder = host.get("sunset").folder
    (folder / "theme.toml").write_text(THEME)
    (folder / "theme.css").write_text('@import "x.css"; .a { background: url(https://x/a.png), url(theme/bg.png) }')
    (folder / "theme").mkdir()
    (folder / "theme" / "bg.png").write_bytes(b"PNG")
    (folder / "plugin.toml.bak").write_text("secret")
    host.reload("sunset")
    css = client.get("/plugins/sunset/theme.css")
    assert css.status_code == 200 and "https" not in css.text and "import" not in css.text and "theme/bg.png" in css.text
    got = client.get("/plugins/sunset/theme/bg.png")
    assert got.status_code == 200 and got.content == b"PNG"
    for path in ("../plugin.py", "%2e%2e/plugin.toml", "nope.png", ""):
        assert client.get(f"/plugins/sunset/theme/{path}").status_code == 404, path
    client.cookies.clear()
    assert client.get("/plugins/sunset/theme/bg.png").status_code == 401


def test_unquoted_url_is_not_scanned_like_css():
    for css in ('.a{background:url(theme/x/*)} .b{background:url(https://evil/*/)}',
                ".a{background:url(theme/a')}.b{background:url(https://evil/x)}/*'*/"):
        assert "evil" not in clean(css), css


def test_var_in_image_functions_blanked():
    for fn in ("image-set(var(--u) 1x)", "src(var(--u))", "cross-fade(env(x), url(theme/a.png))", "image-set(v\\61r(--u) 1x)"):
        out = clean(f':root{{--u:"https://evil/x.png"}} .a{{background-image:{fn}}}')
        assert "var(" not in out.split("}")[1] and "env(" not in out and "v\\61r" not in out, out
    assert "theme/a.png" in clean('.a{background:image-set(url(theme/a.png) 1x)}')


def test_own_path_is_an_allowlist():
    for bad in ("url(theme/%2e%2e/%2e%2e/%2e%2e/api/me)", 'url("theme/.\\9 ./x")', 'url("theme/a\tb")', "url(theme/./x.png)",
                "url(theme/a.png?x)", "url(theme/a.png#x)", "url(theme/a b.png)", "url(theme/../x)"):
        assert clean(f".a{{background:{bad}}}") == '.a{background:url("")}', bad
    ok = ".a{background:url(theme/fonts/a-1_b.woff2)}"
    assert clean(ok) == ok


def test_input_is_normalised_like_a_browser():
    for css in ('.a{content:"x\r} .b{background:url(https://evil/cr)} .c{content:"}',
                '.a{content:"x\f} .b{background:url(https://evil/cr)} .c{content:"}',
                '.a{background:u\\72\r\nl(https://evil/crlf)}',
                "@imp\\6f\r\nrt 'https://evil/imp';"):
        assert "evil" not in clean(css), repr(css)


def test_escaped_quotes_dont_hide_var():
    out = clean(':root{--u:"https://evil/var.png"} .a{background-image:image-set("data:\\22" 2x, var(--u) 1x, "data:\\22" 3x)}')
    assert "var(--u)" not in out.split("}")[1]


def test_image_function_bodies_are_blunt():
    root = ':root{--u:"https://evil/var.png"} .a{background-image:%s}'
    for fn in ('image-set(url(theme/a\\"data:) 2x, var(--u) 1x, "data:x" 3x)', 'image-set("data:x" 1x, \\76 ar(--u) 2x)'):
        assert "var(--u)" not in clean(root % fn).split("}")[1] and "\\76" not in clean(root % fn), fn
    kept = ".a{background:image-set(url(theme/a.png) 1x)}"
    assert clean(kept) == kept


def test_nbsp_is_not_whitespace_in_urls():
    assert clean(".a{background:url(\xa0theme/a.png)}") == '.a{background:url("")}'


def test_crlf_theme_passes_check(tmp_path):
    folder = make_plugin(tmp_path, "from shelf.plugins import Plugin\nplugin = Plugin()\n")
    (folder / "theme.toml").write_text(THEME)
    (folder / "theme.css").write_bytes(b".a { color: red }\r\n.b { background: url(theme/ok.png) }\r\n")
    assert check.check(folder, run_tests=False).ok
