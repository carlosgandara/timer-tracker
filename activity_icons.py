RABBIT_ICONS = {
    "drive": "Rabbit driving", "rest": "Rabbit resting", "sleep": "Rabbit sleeping",
    "exercise": "Rabbit exercising", "work": "Rabbit working", "music": "Rabbit listening to music",
}

EMOJI_ICONS = {
    "🚗": "Car", "☕": "Coffee", "🌙": "Moon", "🏃": "Running", "💻": "Laptop",
    "🎵": "Music", "📚": "Books", "🎨": "Art", "🍽️": "Meal", "💬": "Chat", "🌱": "Plant",
}


def valid_activity_icon(value):
    return value is None or isinstance(value, str) and (value in RABBIT_ICONS or value in EMOJI_ICONS)
