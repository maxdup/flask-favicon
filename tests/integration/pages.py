"""
Integration tests for pages that include the flask-favicon.html template,
the use_favicon decorator, and asset (re)generation on a real app.
"""
import io
import os
import re

import pytest
from flask import Flask, render_template_string
from PIL import Image

from flask_favicon import FlaskFavicon, use_favicon

from .conftest import ALT_THEME, make_app

LINK_URL = re.compile(r'(?:href|content)="(/favicon/[^"]*)"')

# URLs the template links to that the generator never produces.
KNOWN_MISSING = {
    'apple-touch-startup-image-320x460.png',
    'apple-touch-startup-image-640x920.png',
    'apple-touch-startup-image-640x1096.png',
    'apple-touch-startup-image-750x1294.png',
    'apple-touch-startup-image-1182x2208.png',
    'apple-touch-startup-image-1242x2148.png',
    'apple-touch-startup-image-748x1024.png',
    'apple-touch-startup-image-1496x2048.png',
    'apple-touch-startup-image-768x1004.png',
    'apple-touch-startup-image-1536x2008.png',
    'coast-228x228.png',
}


def _links(html):
    return LINK_URL.findall(html)


def test_index_renders_default_favicon(client):
    response = client.get('/')
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    links = _links(html)
    assert links
    assert all(url.startswith('/favicon/default/') for url in links)
    assert '<link rel="shortcut icon" href="/favicon/default/favicon.ico">' in html
    assert '<meta name="theme-color" content="#000000">' in html


def test_use_favicon_route_renders_alt_favicon(client):
    html = client.get('/alt').get_data(as_text=True)

    links = _links(html)
    assert links
    assert all(url.startswith('/favicon/alt/') for url in links)
    assert '<meta name="theme-color" content="{}">'.format(ALT_THEME) in html
    assert '<meta name="msapplication-TileColor" content="{}">'.format(ALT_THEME) in html


def test_alt_favicon_does_not_leak_into_next_request(client):
    client.get('/alt')
    html = client.get('/').get_data(as_text=True)
    assert all(url.startswith('/favicon/default/') for url in _links(html))


@pytest.mark.parametrize('page', ['/', '/alt'])
def test_template_links_resolve(client, page):
    html = client.get(page).get_data(as_text=True)

    broken = [url for url in _links(html)
              if os.path.basename(url) not in KNOWN_MISSING
              and client.get(url).status_code != 200]
    assert broken == []


@pytest.mark.xfail(strict=True, reason=(
    'flask-favicon.html links startup images and a coast icon whose sizes '
    'are not in the generated set, so these return 404'))
def test_template_known_missing_links_resolve(client):
    html = client.get('/').get_data(as_text=True)
    missing = [url for url in _links(html)
               if os.path.basename(url) in KNOWN_MISSING]
    assert missing  # guard: the list above still matches the template
    assert all(client.get(url).status_code == 200 for url in missing)


def test_each_favicon_is_served_from_its_own_dir(client, build_dir):
    with open(os.path.join(build_dir, 'default', 'favicon-32x32.png'), 'rb') as f:
        default_bytes = f.read()

    default = client.get('/favicon/default/favicon-32x32.png').data
    alt = client.get('/favicon/alt/favicon-32x32.png').data

    assert default == default_bytes
    assert default != alt


def test_unregistered_default_warns_but_serves_plain_routes(build_dir):
    app = make_app(build_dir, register=False)

    with pytest.warns(UserWarning, match='"default" favicon was not registered'):
        response = app.test_client().get('/plain')

    assert response.status_code == 200


def test_use_favicon_with_unregistered_name_falls_back_to_default(build_dir):
    app = make_app(build_dir)

    # Explicit endpoint works around the use_favicon name collision
    # (see test_multiple_use_favicon_routes).
    @app.route('/ghost', endpoint='ghost')
    @use_favicon('ghost')
    def ghost():
        return render_template_string('{% include "flask-favicon.html" %}')

    with pytest.warns(UserWarning, match='"ghost" favicon was not registered'):
        html = app.test_client().get('/ghost').get_data(as_text=True)

    assert all(url.startswith('/favicon/default/') for url in _links(html))


@pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
    'use_favicon does not apply functools.wraps, so every decorated view is '
    'named "wrapper" and a second decorated route collides on its endpoint'))
def test_multiple_use_favicon_routes(build_dir):
    # Mirrors the README example, which decorates two routes.
    app = make_app(build_dir)

    @app.route('/promo')
    @use_favicon('alt')
    def promo():
        return 'promo'

    assert app.test_client().get('/promo').status_code == 200


def test_custom_build_dir_and_colors(tmp_path, isolated_source):
    build = tmp_path / 'custom-build'
    app = Flask('custom-app')
    app.config.update(FAVICON_BUILD_DIR=str(build),
                      FAVICON_DEFAULT_BACKGROUND_COLOR='#123456',
                      FAVICON_DEFAULT_THEME_COLOR='#abcdef')
    FlaskFavicon(app).register_favicon(isolated_source, 'default')

    assert (build / 'default' / 'favicon.ico').is_file()
    client = app.test_client()
    manifest = client.get('/favicon/default/manifest.webmanifest').get_json(force=True)
    assert manifest['name'] == 'custom-app'
    assert manifest['background_color'] == '#123456'
    assert manifest['theme_color'] == '#abcdef'


def test_assets_regenerate_only_when_source_changes(tmp_path, isolated_source):
    build = str(tmp_path / 'build')
    ico = os.path.join(build, 'default', 'favicon.ico')

    def register():
        app = Flask('regen-app')
        app.config['FAVICON_BUILD_DIR'] = build
        FlaskFavicon(app).register_favicon(isolated_source, 'default')
        return app

    register()
    first_mtime = os.stat(ico).st_mtime_ns

    # Same source: assets are reused, not rewritten.
    register()
    assert os.stat(ico).st_mtime_ns == first_mtime

    # Changed source: assets are rebuilt and the new image is served.
    Image.new('RGBA', (64, 64), (255, 0, 0, 255)).save(isolated_source)
    app = register()
    assert os.stat(ico).st_mtime_ns != first_mtime

    png = app.test_client().get('/favicon/default/favicon-16x16.png').data
    pixel = Image.open(io.BytesIO(png)).convert('RGBA').getpixel((8, 8))
    assert pixel == (255, 0, 0, 255)
