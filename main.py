from flask import Flask
from frontend import frontend_bp
from api import api_bp
from config import PORT, MAX_VIDEOS, MAX_VIDEO_MB

app = Flask(__name__)
app.config['MAX_CONTENT_LENGTH'] = max(50, int(MAX_VIDEO_MB * MAX_VIDEOS * 1.5) + 10) * 1024 * 1024

app.register_blueprint(frontend_bp)
app.register_blueprint(api_bp)

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=PORT)
