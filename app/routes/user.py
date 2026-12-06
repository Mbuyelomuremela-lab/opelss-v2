from flask import Blueprint, render_template


user_bp = Blueprint("user", __name__, url_prefix="/users", template_folder="templates")

@user_bp.route("/students")
def students_dashboard():
    return render_template("student/home.html")


@user_bp.route("/staff")
def staff_dashboard():
    return render_template("staff/dashboard.html")