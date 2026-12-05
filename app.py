"""Entry point: `flask run` (or `python app.py`) from the repository root."""

from pawconnect import create_app


app = create_app()


if __name__ == "__main__":
    app.run(debug=True)
