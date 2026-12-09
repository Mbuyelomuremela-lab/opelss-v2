from app import create_app

# module-level app: used by Vercel and WSGI servers (gunicorn run:app); `python run.py` for local development
app = create_app()

if __name__ == "__main__":
    app.run(port=app.config["PORT"], debug=True)
