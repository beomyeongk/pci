from flask import Blueprint, render_template
from config import MAX_IMAGES

frontend_bp = Blueprint('frontend', __name__)

@frontend_bp.route('/')
def home():
    return render_template('index.html', max_images=MAX_IMAGES)
