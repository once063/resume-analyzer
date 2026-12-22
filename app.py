"""AI 简历分析系统 —— Flask 应用入口。"""
import os
import uuid
from functools import wraps

from flask import (
    Flask, abort, flash, has_request_context, jsonify, redirect,
    render_template, request, send_file, session,
)
from flask import url_for as flask_url_for
from werkzeug.security import check_password_hash, generate_password_hash

import config
import db
import extractor
import llm
from llm import AnalysisError

app = Flask(__name__)
app.config.from_object(config)
app.config["DATABASE"] = config.DATABASE
app.config["UPLOAD_FOLDER"] = config.UPLOAD_FOLDER
app.config["MAX_CONTENT_LENGTH"] = config.MAX_CONTENT_LENGTH
os.makedirs(config.UPLOAD_FOLDER, exist_ok=True)
db.init_db()
app.teardown_appcontext(db.close_db)


# ---------- 访问凭证透传 ----------
# 平台用网址里的 sharecode 做访问控制。Flask 内部跳转生成的网址默认不带它，
# 会被平台拦回登录页。这里统一处理：记住凭证，并让所有站内链接都带上它。

def sharecode():
    """当前请求的访问凭证，优先取 URL 参数，其次取会话里记住的。"""
    if not has_request_context():
        return ""
    code = request.args.get("sharecode", "")
    if code:
        session["sharecode"] = code
    return code or session.get("sharecode", "")


def attach_sharecode(url):
    """给任意站内地址附上 sharecode。"""
    code = sharecode()
    if code and url.startswith("/") and "sharecode=" not in url:
        url += ("&" if "?" in url else "?") + "sharecode=" + code
    return url


def url_for(endpoint, **values):
    """包装 Flask 的 url_for，自动给站内链接附上 sharecode。"""
    return attach_sharecode(flask_url_for(endpoint, **values))


@app.context_processor
def inject_url_for():
    """让模板里的 url_for 也用包装版本。"""
    return {"url_for": url_for}


@app.before_request
def remember_sharecode():
    sharecode()  # 首次带凭证访问时写入 session


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            flash("请先登录后再使用。", "warning")
            return redirect(url_for("login", next=request.path))
        return view(*args, **kwargs)
    return wrapped


def api_login_guard():
    """接口未登录时返回 JSON 错误，而不是跳转登录页。"""
    if "user_id" not in session:
        return jsonify(ok=False, error="登录已失效，请重新登录。"), 401
    return None


# -------------------- 账号 --------------------

@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = (request.form.get("username") or "").strip()
        password = request.form.get("password") or ""
        confirm = request.form.get("confirm") or ""

        if len(username) < 3 or len(username) > 30 or any(c.isspace() for c in username):
            flash("用户名需为 3-30 个字符，且不能包含空格。", "error")
        elif len(password) < 6:
            flash("密码至少需要 6 位。", "error")
        elif password != confirm:
            flash("两次输入的密码不一致。", "error")
        elif db.create_user(username, generate_password_hash(password)) is None:
            flash("这个用户名已被注册，请换一个。", "error")
        else:
            flash("注册成功，请登录。", "success")
            return redirect(url_for("login"))
    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = (request.form.get("username") or "").strip()
        password = request.form.get("password") or ""
        user = db.get_user_by_username(username)
        if user is None or not check_password_hash(user["password_hash"], password):
            flash("用户名或密码错误。", "error")
        else:
            code = sharecode()
            session.clear()
            session["user_id"] = user["id"]
            session["username"] = user["username"]
            if code:
                session["sharecode"] = code
            next_url = request.form.get("next") or request.args.get("next") or ""
            target = next_url if next_url.startswith("/") and not next_url.startswith("//") else url_for("index")
            return redirect(attach_sharecode(target))
    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    flash("已退出登录。", "info")
    return redirect(url_for("login"))


# -------------------- 工作台 --------------------

@app.route("/")
@login_required
def index():
    return render_template("index.html", username=session.get("username"))


@app.post("/api/extract")
def api_extract():
    guard = api_login_guard()
    if guard:
        return guard

    upload = request.files.get("resume")
    if upload is None or not upload.filename:
        return jsonify(ok=False, error="请先选择简历文件。"), 400
    if not extractor.allowed_file(upload.filename):
        return jsonify(ok=False, error="只支持 .txt、.pdf 或 .docx 文件。"), 400

    upload.seek(0, os.SEEK_END)
    size = upload.tell()
    upload.seek(0)
    if size == 0:
        return jsonify(ok=False, error="文件是空的。"), 400
    if size > config.MAX_CONTENT_LENGTH:
        return jsonify(ok=False, error="文件不能超过 5MB。"), 400

    # 扩展名必须从原始文件名取：secure_filename 会删掉中文字符，
    # 例如「简历.pdf」会变成「pdf」，导致扩展名丢失。
    ext = os.path.splitext(upload.filename)[1].lower()
    saved_name = f"{uuid.uuid4().hex}{ext}"
    path = os.path.join(config.UPLOAD_FOLDER, saved_name)
    upload.save(path)

    try:
        # 提取时用保存后的英文名 + 原始扩展名，避免中文名被 secure_filename 破坏
        text = extractor.extract_text(path, saved_name)
    except Exception as exc:  # 提取失败时清掉临时文件
        if os.path.exists(path):
            os.remove(path)
        return jsonify(ok=False, error=str(exc)), 400

    if not text.strip():
        if os.path.exists(path):
            os.remove(path)
        return jsonify(ok=False, error="没有从文件中提取到文字，请检查简历内容。"), 400

    return jsonify(
        ok=True, text=text, filename=upload.filename, saved_name=saved_name
    )


@app.post("/api/analyze")
def api_analyze():
    guard = api_login_guard()
    if guard:
        return guard

    data = request.get_json(silent=True) or {}
    resume_text = (data.get("resume_text") or "").strip()
    job_description = (data.get("job_description") or "").strip()
    filename = (data.get("filename") or "resume.txt").strip()
    saved_name = (data.get("saved_name") or "").strip()

    if not resume_text:
        return jsonify(ok=False, error="请先上传简历并核对正文。"), 400
    if not saved_name or "/" in saved_name or "\\" in saved_name:
        return jsonify(ok=False, error="文件信息无效，请重新上传。"), 400

    path = os.path.join(config.UPLOAD_FOLDER, saved_name)
    if not os.path.isfile(path):
        return jsonify(ok=False, error="上传的文件已失效，请重新上传。"), 400

    try:
        result = llm.analyze(resume_text, job_description)
    except AnalysisError as exc:
        return jsonify(ok=False, error=str(exc)), 502
    except Exception as exc:
        app.logger.exception("分析失败")
        return jsonify(ok=False, error=f"分析失败：{exc}"), 500

    analysis_id = db.save_analysis(
        session["user_id"], filename, path, resume_text, job_description, result
    )
    return jsonify(ok=True, analysis_id=analysis_id, result=result)


# -------------------- 历史记录 --------------------

@app.route("/history")
@login_required
def history():
    return render_template("history.html", records=db.list_analyses(session["user_id"]))


@app.route("/history/<int:analysis_id>")
@login_required
def detail(analysis_id):
    record = db.get_analysis(analysis_id, session["user_id"])
    if record is None:
        abort(404)
    return render_template("detail.html", record=record)


@app.route("/download/<int:analysis_id>")
@login_required
def download(analysis_id):
    record = db.get_analysis(analysis_id, session["user_id"])
    if record is None or not os.path.isfile(record["file_path"]):
        abort(404)
    return send_file(
        record["file_path"], as_attachment=True, download_name=record["filename"]
    )


# -------------------- 错误处理 --------------------

@app.errorhandler(413)
def too_large(_error):
    if request.path.startswith("/api/"):
        return jsonify(ok=False, error="上传内容超过 5MB 限制。"), 413
    flash("上传内容超过 5MB 限制。", "error")
    return redirect(url_for("index"))


@app.errorhandler(404)
def not_found(_error):
    return render_template("error.html", message="页面不存在，或你没有权限查看这条记录。"), 404


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "5000")), debug=False)
