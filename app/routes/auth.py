from flask import Blueprint, request, render_template, redirect, url_for


from .user import user_bp


auth_bp = Blueprint("auth", __name__, url_prefix="/auth", template_folder="templates")


@auth_bp.route("/login", methods=["GET","POST"])
def login():
    if request.method == "GET":
        return render_template("staff/login.html")
    if request.method == "POST":
        return redirect(url_for("user.staff_dashboard"))


@auth_bp.route("/logout")
def logout():
    return redirect(url_for("main.home"))