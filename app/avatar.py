
"""Beyond Presence avatar availability."""

from dataclasses import dataclass

from app.config import (
    BEYOND_PRESENCE_API_KEY,
    GROQ_API_KEY,
    LIVEKIT_URL,
    LIVEKIT_API_KEY,
    LIVEKIT_API_SECRET,
)


@dataclass(frozen=True)
class AvatarAvailability:
    available: bool
    message: str


def get_avatar_availability() -> AvatarAvailability:
    required_settings = {
        "Beyond Presence": BEYOND_PRESENCE_API_KEY,
        "Groq": GROQ_API_KEY,
        "LiveKit URL": LIVEKIT_URL,
        "LiveKit API key": LIVEKIT_API_KEY,
        "LiveKit API secret": LIVEKIT_API_SECRET,
    }

    missing = [
        name
        for name, value in required_settings.items()
        if not value or value.startswith("replace")
    ]

    if missing:
        return AvatarAvailability(
            available=False,
            message="Missing configuration: " + ", ".join(missing),
        )

    return AvatarAvailability(
        available=True,
        message="Video interview credentials are configured.",
    )
