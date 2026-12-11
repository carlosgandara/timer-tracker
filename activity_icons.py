RABBIT_ICONS = {
    "drive": "Rabbit driving", "rest": "Rabbit resting", "sleep": "Rabbit sleeping",
    "exercise": "Rabbit exercising", "work": "Rabbit working", "music": "Rabbit listening to music",
    "vacation": "Rabbit on vacation", "business": "Business rabbit", "cooking": "Rabbit cooking",
    "laundry": "Rabbit doing laundry", "shopping": "Rabbit shopping", "dancing": "Rabbit dancing",
    "studying": "Rabbit studying", "cleaning": "Rabbit cleaning", "photography": "Rabbit taking photos",
    "family": "Rabbit family time", "yoga": "Rabbit doing yoga", "surfing": "Rabbit surfing",
    "spa": "Rabbit at the spa", "volunteering": "Rabbit volunteering",
    "reiki": "Rabbit giving Reiki", "social-media": "Rabbit scrolling social media",
    "doing-nothing": "Rabbit doing nothing", "praying": "Rabbit praying",
}

EMOJI_ICONS = {
    "🚗": "Car", "☕": "Coffee", "🌙": "Moon", "🏃": "Running", "💻": "Laptop",
    "🎵": "Music", "📚": "Books", "🎨": "Art", "🍽️": "Meal", "💬": "Chat", "🌱": "Plant",
}


def valid_activity_icon(value):
    return value is None or isinstance(value, str) and (value in RABBIT_ICONS or value in EMOJI_ICONS)
