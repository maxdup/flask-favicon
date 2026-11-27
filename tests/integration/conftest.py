"""
Fixtures for integration tests.

Unlike the unit tests, nothing here is mocked: favicons are really generated
with Pillow into a temporary build directory, and requests go through Flask's
test client, so routing, the blueprint's static endpoint and the Jinja
template are all exercised together.
"""
import os
import shutil

import pytest
from flask import Flask, render_template_string

from flask_favicon import FlaskFavicon, use_favicon

DATA_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'data'))
FAVICON_1 = os.path.join(DATA_DIR, 'favicon1.png')
FAVICON_2 = os.path.join(DATA_DIR, 'favicon2.png')

ALT_BACKGROUND = '#ff00ff'
ALT_THEME = '#00ff00'

PAGE = '<html><head>{% include "flask-favicon.html" %}</head><body></body></html>'


@pytest.fixture(scope='session')
def build_dir(tmp_path_factory):
    """
    A build directory shared by the whole session. Generating every asset
    takes a couple of seconds per favicon; since flask-favicon skips
    generation when the source checksum matches, only the first app built
    on this directory pays that cost.
    """
    return str(tmp_path_factory.mktemp('favicon-build'))


def make_app(build_dir, register=True, **config):
    app = Flask('integration-app')
    app.config['FAVICON_BUILD_DIR'] = build_dir
    app.config.update(config)

    favicon = FlaskFavicon(app)
    if register:
        favicon.register_favicon(FAVICON_1, 'default')
        favicon.register_favicon(FAVICON_2, 'alt', background_color=ALT_BACKGROUND,
                                 theme_color=ALT_THEME)

    @app.route('/')
    def index():
        return render_template_string(PAGE)

    @app.route('/alt')
    @use_favicon('alt')
    def alt():
        return render_template_string(PAGE)

    @app.route('/plain')
    def plain():
        return 'ok'

    return app


@pytest.fixture
def app(build_dir):
    return make_app(build_dir)


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def isolated_source(tmp_path):
    """A private copy of a source image, safe to modify in a test."""
    path = tmp_path / 'source.png'
    shutil.copy(FAVICON_1, path)
    return str(path)
