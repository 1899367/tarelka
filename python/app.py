"""Тарелка по граммам: сервер приложения для телефона. Запуск: python app.py"""
import socket

from flask import Flask, jsonify, request, send_from_directory

import plate

app = Flask(__name__, static_folder="static")
app.config["MAX_CONTENT_LENGTH"] = 64 * 1024
app.json.sort_keys = False  # продукты идут в том же порядке, что в рецепте


@app.get("/")
def index():
    return send_from_directory("static", "index.html")


@app.get("/data.json")
def data():
    return send_from_directory(".", "data.json")


def answers():
    s = plate.clean(request.get_json(force=True))
    if plate.is_gentle(s) or plate.is_stop(s):
        raise ValueError("Для этих ответов калории не считаются")
    return s


@app.post("/api/plan")
def api_plan():
    return jsonify(plate.plan(answers()))


@app.post("/api/target")
def api_target():
    s = answers()
    return jsonify([plate.target({**s, "pace": p}) for p in (0.12, 0.22, 0.3)])


@app.errorhandler(ValueError)
def bad(e):
    return jsonify(error=str(e)), 400


def address():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as x:
        try:
            x.connect(("10.255.255.255", 1))
            return x.getsockname()[0]
        except OSError:
            return "127.0.0.1"


if __name__ == "__main__":
    print(f"\nОткрой на телефоне (тот же Wi-Fi): http://{address()}:8000\nОстановить: Ctrl+C\n")
    app.run(host="0.0.0.0", port=8000)
