"""
Integration tests for the /favicon/<name>/<file> endpoints served by the
flask-favicon blueprint.
"""
import io
import json
import os
import xml.etree.ElementTree as ET

import pytest
from PIL import Image

from flask_favicon.groups.favicon_android import ANDROID_TARGET_SIZES
from flask_favicon.groups.favicon_apple import APPLE_TARGET_SIZES
from flask_favicon.groups.favicon_apple_startup import APPLE_STARTUP_SIZES
from flask_favicon.groups.favicon_ms import MSTILE_TARGET_SIZES
from flask_favicon.groups.favicon_standard import BROWSER_TARGET_SIZES
from flask_favicon.groups.favicon_yandex import YANDEX_TARGET_SIZES

from .conftest import ALT_BACKGROUND, ALT_THEME


def _sized(schema, sizes):
    return {schema.format(*size): size for size in sizes}


# Every image the generator is expected to produce, with its pixel size.
EXPECTED_IMAGES = {
    **_sized('favicon-{}x{}.png', BROWSER_TARGET_SIZES),
    **_sized('android-chrome-{}x{}.png', ANDROID_TARGET_SIZES),
    **_sized('mstile-{}x{}.png', MSTILE_TARGET_SIZES),
    **_sized('apple-touch-icon-{}x{}.png', APPLE_TARGET_SIZES),
    **_sized('apple-touch-startup-image-{}x{}.png', APPLE_STARTUP_SIZES),
    **_sized('yandex-browser-{}x{}.png', YANDEX_TARGET_SIZES),
    'apple-touch-icon.png': (180, 180),
    'apple-touch-icon-precomposed.png': (180, 180),
}

EXPECTED_DOCUMENTS = {
    'manifest.webmanifest': ('application/manifest+json',),
    # Depends on the platform's mime database.
    'browserconfig.xml': ('application/xml', 'text/xml'),
    'yandex-browser-manifest.json': ('application/json',),
}


@pytest.mark.parametrize('favicon_name', ['default', 'alt'])
@pytest.mark.parametrize('filename,size', sorted(EXPECTED_IMAGES.items()))
def test_serves_generated_png(client, favicon_name, filename, size):
    response = client.get('/favicon/{}/{}'.format(favicon_name, filename))

    assert response.status_code == 200
    assert response.mimetype == 'image/png'
    image = Image.open(io.BytesIO(response.data))
    assert image.format == 'PNG'
    assert image.size == size


@pytest.mark.parametrize('favicon_name', ['default', 'alt'])
def test_serves_favicon_ico(client, favicon_name):
    response = client.get('/favicon/{}/favicon.ico'.format(favicon_name))

    assert response.status_code == 200
    assert response.mimetype in ('image/vnd.microsoft.icon', 'image/x-icon')
    assert Image.open(io.BytesIO(response.data)).format == 'ICO'


@pytest.mark.parametrize('filename,mimetypes', sorted(EXPECTED_DOCUMENTS.items()))
def test_serves_documents(client, filename, mimetypes):
    response = client.get('/favicon/default/' + filename)

    assert response.status_code == 200
    assert response.mimetype in mimetypes


def test_served_bytes_match_build_dir(app, client, build_dir):
    for filename in os.listdir(os.path.join(build_dir, 'default')):
        response = client.get('/favicon/default/' + filename)
        assert response.status_code == 200, filename
        with open(os.path.join(build_dir, 'default', filename), 'rb') as f:
            assert response.data == f.read(), filename


def test_every_expected_file_is_generated(build_dir, app):
    generated = set(os.listdir(os.path.join(build_dir, 'default')))
    expected = (set(EXPECTED_IMAGES) | set(EXPECTED_DOCUMENTS)
                | {'favicon.ico', 'checksum.txt'})
    assert generated == expected


def test_head_request(client):
    response = client.head('/favicon/default/favicon-32x32.png')

    assert response.status_code == 200
    assert response.mimetype == 'image/png'
    assert int(response.headers['Content-Length']) > 0


@pytest.mark.parametrize('url', [
    '/favicon/default/does-not-exist.png',
    '/favicon/unregistered/favicon.ico',
    '/favicon/',
    '/favicon/default/',
])
def test_missing_files_return_404(client, url):
    assert client.get(url).status_code == 404


@pytest.mark.parametrize('url', [
    '/favicon/../secret.txt',
    '/favicon/default/../../secret.txt',
    '/favicon/default/%2e%2e/%2e%2e/secret.txt',
    '/favicon/default/..%2f..%2fsecret.txt',
])
def test_path_traversal_is_rejected(client, build_dir, url):
    # Plant a file just outside the build dir to make sure it can't leak.
    outside = os.path.join(os.path.dirname(build_dir), 'secret.txt')
    with open(outside, 'w') as f:
        f.write('secret')

    response = client.get(url)

    assert response.status_code == 404
    assert b'secret' not in response.data


def test_post_is_not_allowed(client):
    assert client.post('/favicon/default/favicon.ico').status_code == 405


def test_webmanifest_content(app, client):
    response = client.get('/favicon/default/manifest.webmanifest')
    manifest = json.loads(response.data)

    assert manifest['name'] == app.name
    assert manifest['short_name'] == app.name
    assert manifest['background_color'] == app.config['FAVICON_DEFAULT_BACKGROUND_COLOR']
    assert manifest['theme_color'] == app.config['FAVICON_DEFAULT_THEME_COLOR']
    assert len(manifest['icons']) == len(ANDROID_TARGET_SIZES)

    # Icon srcs are relative to the manifest's own URL.
    for icon in manifest['icons']:
        icon_response = client.get('/favicon/default/' + icon['src'])
        assert icon_response.status_code == 200, icon['src']
        width, height = Image.open(io.BytesIO(icon_response.data)).size
        assert icon['sizes'] == '{}x{}'.format(width, height)


def test_browserconfig_content(app, client):
    response = client.get('/favicon/default/browserconfig.xml')
    tile = ET.fromstring(response.data).find('msapplication/tile')

    assert tile.find('TileColor').text == app.config['FAVICON_DEFAULT_BACKGROUND_COLOR']
    logos = [el for el in tile if el.tag != 'TileColor']
    assert logos
    for logo in logos:
        assert client.get('/favicon/default/' + logo.get('src')).status_code == 200


def test_yandex_manifest_content(app, client):
    response = client.get('/favicon/default/yandex-browser-manifest.json')
    manifest = json.loads(response.data)

    assert manifest['layout']['color'] == app.config['FAVICON_DEFAULT_BACKGROUND_COLOR']
    logo = manifest['layout']['logo']
    assert client.get('/favicon/default/' + logo).status_code == 200


@pytest.mark.xfail(strict=True, reason=(
    'Generated documents use the app-wide colors instead of the per-favicon '
    'background_color/theme_color passed to register_favicon()'))
def test_documents_use_per_favicon_colors(client):
    manifest = json.loads(client.get('/favicon/alt/manifest.webmanifest').data)
    assert manifest['background_color'] == ALT_BACKGROUND
    assert manifest['theme_color'] == ALT_THEME
