"""Document sharing service (Flask)."""

import os
import pickle
import random

from flask import Flask, render_template_string, request, send_file

app = Flask(__name__)
UPLOAD_DIR = "/srv/uploads"
documents = {}
reset_tokens = {}


@app.route("/upload", methods=["POST"])
def upload():
    data = request.files["file"].read()
    doc = pickle.loads(data)
    documents[doc["id"]] = doc
    return {"status": "ok", "id": doc["id"]}


@app.route("/download")
def download():
    name = request.args.get("name")
    return send_file(os.path.join(UPLOAD_DIR, name))


@app.route("/hello")
def hello():
    user = request.args.get("user", "guest")
    return render_template_string("<h1>Hello " + user + "</h1>")


@app.route("/reset", methods=["POST"])
def reset():
    email = request.form["email"]
    token = str(random.randint(100000, 999999))
    reset_tokens[email] = token
    return {"sent": True}


@app.route("/delete/<doc_id>", methods=["POST"])
def delete(doc_id):
    documents.pop(doc_id, None)
    return {"deleted": doc_id}


def summarise(docs, owner, kind, limit, include_archived, sort_by):
    result = []
    for d in docs.values():
        if d.get("owner") == owner:
            if d.get("kind") == kind:
                if include_archived or not d.get("archived"):
                    if len(result) < limit:
                        result.append(d)
    if sort_by == "title":
        result.sort(key=lambda d: d.get("title", ""))
    elif sort_by == "date":
        result.sort(key=lambda d: d.get("date", ""))
    return result


def summarise_shared(docs, owner, kind, limit, include_archived, sort_by):
    result = []
    for d in docs.values():
        if owner in d.get("shared_with", []):
            if d.get("kind") == kind:
                if include_archived or not d.get("archived"):
                    if len(result) < limit:
                        result.append(d)
    if sort_by == "title":
        result.sort(key=lambda d: d.get("title", ""))
    elif sort_by == "date":
        result.sort(key=lambda d: d.get("date", ""))
    return result


if __name__ == "__main__":
    app.run(debug=True)
