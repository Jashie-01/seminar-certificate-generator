"""Public project information pages."""

from routes.common import page


def init(app):
    @app.get("/architecture")
    def architecture():
        return page("architecture")

    @app.get("/compare")
    def compare():
        return page("compare")
