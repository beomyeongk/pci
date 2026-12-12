from flask import Blueprint, render_template
from config import MAX_IMAGES, MAX_VIDEOS, MAX_VIDEO_MB

frontend_bp = Blueprint('frontend', __name__)

@frontend_bp.route('/')
def home():
    return render_template(
        'index.html',
        max_images=MAX_IMAGES,
        max_videos=MAX_VIDEOS,
        max_video_mb=MAX_VIDEO_MB,
    )
